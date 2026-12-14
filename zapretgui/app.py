"""Главное окно Zapret2 Control."""
import getpass
import os
import sys
import threading
import time
import traceback

from PySide6 import QtCore, QtGui, QtWidgets

from . import __version__, priv, store, theme
from .page_autopilot import AutopilotPage
from .page_autotune import AutotunePage
from .page_config import ConfigPage
from .page_diag import DiagPage
from .page_hostlists import HostlistsPage
from .page_logs import LogsPage
from .page_profiles import ProfilesPage
from .page_service import ServicePage

TAB_TIPS = {
    "service": "Состояние службы zapret2: запуск, остановка, перезапуск",
    "config": "Параметры /opt/zapret2/config: профили, флаги, порты",
    "profiles": "Профили обхода: какой фильтр и какие стратегии включены",
    "hostlists": "Списки доменов и IP: что пускать в обход, а что исключать",
    "autopilot": "Автопилот: подобрать и применить рабочий набор стратегий",
    "autotune": "Ручной подбор и закрепления по сайтам (YouTube, Discord)",
    "diag": "Диагностика сети, службы и ядра: быстрый снимок состояния",
    "logs": "Журнал службы и журнал самой панели",
}

TABS = [
    ("service", "Сервис", ServicePage),
    ("config", "Конфиг", ConfigPage),
    ("profiles", "Профили", ProfilesPage),
    ("hostlists", "Списки", HostlistsPage),
    ("autopilot", "Автопилот", AutopilotPage),
    ("autotune", "Автоподбор", AutotunePage),
    ("diag", "Диагностика", DiagPage),
    ("logs", "Логи", LogsPage),
]


SETTINGS_ORG = "zapret2-gui"
SETTINGS_APP = "Zapret2Control"


def _dot_icon(color):
    """Цветной кружок - значок в трее без внешних картинок."""
    pix = QtGui.QPixmap(32, 32)
    pix.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    p.setBrush(QtGui.QColor(color))
    p.setPen(QtGui.QPen(QtGui.QColor("#333333"), 2))
    p.drawEllipse(4, 4, 24, 24)
    p.end()
    return QtGui.QIcon(pix)


def _as_bool(value, default=True):
    """QSettings хранит bool строкой - читаем терпимо."""
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


class Cancelled(Exception):
    pass


class MainWindow(QtWidgets.QMainWindow):
    # доставка вызовов из рабочих потоков в GUI-поток
    _invoke_req = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Zapret2 Control %s" % __version__)
        self.setMinimumSize(900, 600)
        self.settings = QtCore.QSettings(SETTINGS_ORG, SETTINGS_APP)
        geo = self.settings.value("window/geometry")
        if not geo or not self.restoreGeometry(geo):
            self.resize(1120, 780)
        self._pw = None
        self._pw_fails = 0
        self._busy = 0
        self._invoke_queue = []
        self._invoke_lock = threading.Lock()
        self._invoke_req.connect(self._run_invoke_queue)
        self._really_quit = False
        self._to_tray = _as_bool(self.settings.value("window/to_tray"), True)
        self._tray_tip_shown = False
        self.tray = None
        # анти-спам: недавно показанные уведомления и состояние закреплённых
        self._notify_seen = {}
        self._notify_bad = None
        self._quick_running = False

        icon = os.path.join(store.PROJECT_DIR, "zapret2-gui.svg")
        if os.path.isfile(icon):
            self.setWindowIcon(QtGui.QIcon(icon))

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setElideMode(QtCore.Qt.TextElideMode.ElideRight)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setExpanding(False)
        self.pages = {}
        for key, title, cls in TABS:
            page = cls(self)
            self.pages[key] = page
            idx = self.tabs.addTab(page, title)
            self.tabs.setTabToolTip(idx, TAB_TIPS.get(key, title))
        central = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._make_header())
        lay.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        self._make_menu()
        self._make_tray()
        self._restore_tab()
        self.check_timer = QtCore.QTimer(self)
        self.check_timer.timeout.connect(self.periodic_check)
        self._periodic_running = False
        self._apply_check_period(self._saved_check_period())
        self.tabs.currentChanged.connect(self._on_tab_changed)
        try:
            helper = priv.helper_path()
        except priv.HelperError as e:
            helper = "не найден (%s)" % e
        self.sb_info = QtWidgets.QLabel("хелпер: %s" % helper)
        self.sb_info.setToolTip("Вспомогательная программа zapretctl")
        self.statusBar().addPermanentWidget(self.sb_info)
        self.statusBar().showMessage("F5 - обновить вкладку, Ctrl+Q - выход", 8000)
        self._setup_helper_pill()

    def _make_header(self):
        """Шапка окна: название, состояние хелпера, быстрые действия."""
        head = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(head)
        h.setContentsMargins(12, 8, 12, 6)
        h.setSpacing(10)
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(0)
        t = QtWidgets.QLabel("Zapret2 Control")
        t.setObjectName("title")
        sub = QtWidgets.QLabel("обход блокировок · nfqws2 + nftables")
        sub.setObjectName("subtitle")
        titles.addWidget(t)
        titles.addWidget(sub)
        h.addLayout(titles)
        self.pill = QtWidgets.QLabel("хелпер…")
        self.pill.setObjectName("pill")
        self.pill.setToolTip("Состояние вспомогательной программы zapretctl")
        h.addWidget(self.pill)
        h.addStretch(1)
        self.btn_check = QtWidgets.QPushButton("Проверить сайты")
        self.btn_check.setToolTip(
            "Быстрая проверка YouTube и Discord - без пароля")
        self.btn_check.clicked.connect(self.quick_check)
        self.btn_refresh = QtWidgets.QPushButton("Обновить вкладку")
        self.btn_refresh.setToolTip("Перечитать данные текущей вкладки (F5)")
        self.btn_refresh.clicked.connect(self.refresh_current)
        for b in (self.btn_check, self.btn_refresh):
            b.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            h.addWidget(b)
        return head

    def _set_pill(self, text, color, tip=""):
        self.pill.setText(text)
        self.pill.setStyleSheet(
            "background-color: %s; color: white; border-radius: 9px;"
            " padding: 3px 10px; font-weight: 600;" % color)
        if tip:
            self.pill.setToolTip(tip)

    def _setup_helper_pill(self):
        """Показать версию хелпера: частая причина «ничего не работает»."""
        try:
            installed = priv.installed_version()
            required = getattr(priv, "REQUIRED_VERSION", 0)
        except Exception as e:  # noqa: BLE001 - панель должна открыться
            self._set_pill("хелпер недоступен", "#c0392b", str(e))
            return
        if installed and installed >= required:
            self._set_pill("хелпер v%s" % installed, "#27ae60",
                           "Установленная версия zapretctl совпадает "
                           "с ожидаемой")
        else:
            self._set_pill("хелпер устарел: v%s → v%s"
                           % (installed or "?", required), "#d68910",
                           "Нужно обновить: sudo bash install-root.sh")

    def _autostart_tip(self):
        """Подсказка про автозапуск: куда именно он записывается."""
        tip = ("Запускать панель при входе в систему: окно скрывается, "
               "значок появляется в лотке.")
        if store.niri_autostart_file():
            tip += ("\n\nВ niri автозапуск живёт в конфиге niri "
                    "(spawn-at-startup): XDG-автозапуск niri не читает. "
                    "Бэкап и проверка niri validate - автоматически.")
        if store.autostart_enabled():
            tip += "\n\nСейчас включено: %s" % store.autostart_location()
        return tip

    def _make_menu(self):
        bar = self.menuBar()
        m_file = bar.addMenu("Файл")
        act_refresh = QtGui.QAction("Обновить вкладку", self)
        act_refresh.setShortcut("F5")
        act_refresh.triggered.connect(self.refresh_current)
        act_quit = QtGui.QAction("Выход", self)
        act_quit.setShortcut("Ctrl+Q")
        # не close(): он всего лишь прячет окно в трей
        act_quit.triggered.connect(self.quit_app)
        m_file.addAction(act_refresh)
        m_file.addSeparator()
        m_file.addAction(act_quit)

        m_help = bar.addMenu("Справка")
        act_about = QtGui.QAction("О программе", self)
        act_about.triggered.connect(self.about)
        act_check = QtGui.QAction("Проверить установку", self)
        act_check.triggered.connect(self.check_install)
        act_unlock = QtGui.QAction("Снять блокировку пароля", self)
        act_unlock.triggered.connect(self.unlock_account)
        m_help.addAction(act_about)
        m_help.addAction(act_check)
        m_help.addSeparator()

        # фоновая проверка закреплённых сайтов
        m_period = m_help.addMenu("Проверять закреплённые сайты")
        self._period_actions = {}
        group = QtGui.QActionGroup(self)
        group.setExclusive(True)
        for minutes, label in ((0, "не проверять"), (30, "каждые 30 минут"),
                               (60, "каждый час"), (180, "каждые 3 часа"),
                               (360, "каждые 6 часов")):
            act = QtGui.QAction(label, self)
            act.setCheckable(True)
            act.setData(minutes)
            act.triggered.connect(
                lambda _checked=False, m=minutes: self.set_check_period(m))
            group.addAction(act)
            m_period.addAction(act)
            self._period_actions[minutes] = act

        self.act_autostart = QtGui.QAction("Автозапуск при входе (в лотке)", self)
        self.act_autostart.setCheckable(True)
        self.act_autostart.setChecked(store.autostart_enabled())
        self.act_autostart.setStatusTip("Запускать панель при входе в систему")
        self.act_autostart.setToolTip(self._autostart_tip())
        self.act_autostart.toggled.connect(self.toggle_autostart)
        m_help.addAction(self.act_autostart)
        m_help.addSeparator()
        m_help.addAction(act_unlock)

    # ---------- трей, память окна, один экземпляр ----------

    def _make_tray(self):
        """Значок в трее: состояние и быстрые действия. Нет трея - просто живём без него."""
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QtWidgets.QSystemTrayIcon(_dot_icon("#9aa0a6"), self)
        self.tray.setToolTip("Zapret2 Control")
        menu = QtWidgets.QMenu(self)
        act_open = menu.addAction("Открыть панель")
        act_open.triggered.connect(self._tray_open)
        act_check = menu.addAction("Быстрая проверка: YouTube и Discord")
        act_check.triggered.connect(self.quick_check)
        act_restart = menu.addAction("Перезапустить zapret2")
        act_restart.triggered.connect(self._tray_restart)
        menu.addSeparator()
        self.act_to_tray = menu.addAction("Сворачивать в трей")
        self.act_to_tray.setCheckable(True)
        self.act_to_tray.setChecked(self._to_tray)
        self.act_to_tray.toggled.connect(self._set_to_tray)
        menu.addSeparator()
        act_quit = menu.addAction("Выход")
        act_quit.triggered.connect(self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()
        self._tray_menu = menu

    def _tray_activated(self, reason):
        if reason in (QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
                      QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick):
            self._tray_open()

    def _tray_open(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_restart(self):
        self._tray_open()
        page = self.pages.get("service")
        if page is not None:
            page.action("restart")

    def _set_to_tray(self, on):
        self._to_tray = bool(on)
        self.settings.setValue("window/to_tray", "true" if on else "false")
        self.set_status("сворачивать в трей: %s" % ("да" if on else "нет"))

    def _tray_set(self, color, tip):
        if self.tray is None:
            return
        self.tray.setIcon(_dot_icon(color))
        self.tray.setToolTip(tip[:120])

    NOTIFY_COOLDOWN = 300

    def _notify(self, title, body, key=None, ms=10000, cooldown=None,
                icon=None):
        """Одно уведомление вместо пачки: одинаковые тексты глушим по времени.

        Возвращает True, если сообщение действительно показано.
        """
        if self.tray is None:
            return False
        key = key or (title + "|" + body)
        limit = self.NOTIFY_COOLDOWN if cooldown is None else cooldown
        now = time.monotonic()
        prev = self._notify_seen.get(key)
        if prev is not None and now - prev < limit:
            return False
        if len(self._notify_seen) > 50:
            self._notify_seen.clear()
        self._notify_seen[key] = now
        if icon is None:
            icon = QtWidgets.QSystemTrayIcon.MessageIcon.Warning
        self.tray.showMessage(title, body, icon, ms)
        return True

    def _restore_tab(self):
        try:
            idx = int(self.settings.value("window/tab", 0))
        except (TypeError, ValueError):
            idx = 0
        if 0 <= idx < self.tabs.count():
            self.tabs.setCurrentIndex(idx)

    def _on_tab_changed(self, idx):
        self.settings.setValue("window/tab", int(idx))

    def _save_ui(self):
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.settings.setValue("window/tab", int(self.tabs.currentIndex()))

    def closeEvent(self, event):
        """Крестик прячет окно в трей, выход - только через меню значка или Ctrl+Q."""
        if self.tray is not None and self._to_tray and not self._really_quit:
            event.ignore()
            self.hide()
            if not self._tray_tip_shown:
                self._tray_tip_shown = True
                self._notify(
                    "Zapret2 Control",
                    "Панель свёрнута в трей. Правый клик по значку - меню, "
                    "там же «Выход».", key="to-tray", ms=6000, cooldown=3600,
                    icon=QtWidgets.QSystemTrayIcon.MessageIcon.Information)
            return
        self._save_ui()
        event.accept()

    def quit_app(self):
        """Выход из меню значка.

        Окно часто уже скрыто в трей, а Qt не считает закрытие скрытого
        окна «последним окном» и не останавливает цикл событий: значок
        остаётся висеть, и кнопка «Выход» выглядит нерабочей. Поэтому
        убираем значок и завершаем приложение явно.
        """
        self._really_quit = True
        self._save_ui()
        if self.tray is not None:
            self.tray.hide()
        self.close()
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.quit()

    def bg(self, fn, done, busy_text="выполняется…"):
        """Как Page.bg, но для самого окна (трей и меню «Справка»)."""
        self.busy(busy_text)
        box = {}

        def work():
            try:
                box["v"] = fn()
            except BaseException as e:  # noqa: BLE001
                box["e"] = e

        th = threading.Thread(target=work, daemon=True)
        th.start()

        def poll():
            if th.is_alive():
                QtCore.QTimer.singleShot(120, poll)
                return
            self.unbusy()
            if "e" in box:
                self.fail(box["e"])
            else:
                done(box.get("v"))

        QtCore.QTimer.singleShot(120, poll)

    def quick_check(self):
        """Проверить два главных сайта и покрасить значок в трее."""
        if self._quick_running:
            # второе нажатие не запускает второй круг проверок и второй тост
            return
        self._quick_running = True
        targets = [("youtube", "www.youtube.com"), ("discord", "discord.com")]

        def work():
            out = []
            for name, host in targets:
                try:
                    out.append((name, host, priv.call("probe", host, timeout=90)))
                except priv.HelperError as e:
                    out.append((name, host, {"ok": False, "error": str(e)}))
            return out

        def done(res):
            self._quick_running = False
            parts = []
            bad = 0
            for name, host, r in res:
                r = r or {}
                code = r.get("code") or "000"
                works = bool(r.get("ok")) and (code[:1] in "23" or code == "403")
                store.add_check(host, code, works, r.get("ms"), source="quick")
                parts.append("%s: %s" % (name, code))
                if not works:
                    bad += 1
            text = ", ".join(parts)
            if bad:
                self._tray_set("#c0392b", "Zapret2: проблемы (%s)" % text)
                if not self.isVisible():
                    self._notify("Zapret2 Control", "Проблема: " + text,
                                 key="quick:" + text, ms=6000)
            else:
                self._tray_set("#27ae60", "Zapret2: всё открывается (%s)" % text)
            self.set_status("быстрая проверка: " + text)

        self.bg(work, done, "быстрая проверка сайтов…")

    # ---------- фоновая проверка закреплённых и автозапуск ----------
    def _saved_check_period(self):
        try:
            return max(0, int(self.settings.value("check/period_minutes", 0)))
        except (TypeError, ValueError):
            return 0

    def set_check_period(self, minutes):
        minutes = max(0, int(minutes))
        self.settings.setValue("check/period_minutes", minutes)
        self._apply_check_period(minutes)
        if minutes:
            self.set_status("закреплённые сайты проверяются каждые %d мин" % minutes)
        else:
            self.set_status("фоновая проверка закреплённых выключена")

    def _apply_check_period(self, minutes):
        self.check_timer.stop()
        if minutes > 0:
            self.check_timer.start(minutes * 60 * 1000)
        act = self._period_actions.get(minutes)
        if act is not None and not act.isChecked():
            act.setChecked(True)

    def toggle_autostart(self, on):
        try:
            got = store.set_autostart(bool(on))
        except OSError as e:
            self.act_autostart.blockSignals(True)
            self.act_autostart.setChecked(not on)
            self.act_autostart.blockSignals(False)
            QtWidgets.QMessageBox.warning(
                self, "Автозапуск",
                "Не удалось изменить автозапуск:\n%s" % e)
            return
        self.act_autostart.setToolTip(self._autostart_tip())
        if got:
            text = "автозапуск включён: %s" % store.autostart_location()
        else:
            text = "автозапуск выключен"
        # напрямую в строку состояния: set_status() молчит, пока идёт
        # фоновая операция, и подтверждение терялось
        self.statusBar().showMessage(text, 15000)

    def periodic_check(self):
        """Фоновая проверка закреплённых сайтов (без пароля, без окон)."""
        if self._periodic_running:
            return
        self._periodic_running = True
        box = {}

        def work():
            try:
                pins = priv.call("pins", timeout=60).get("pins") or []
                out = []
                for p in pins[:20]:
                    host = str(p.get("host") or "")
                    if not host:
                        continue
                    r = priv.call("probe", host, timeout=60) or {}
                    code = str(r.get("code") or "000")
                    works = bool(r.get("ok")) and (code[:1] in "23" or code == "403")
                    out.append({"host": host, "code": code, "works": works,
                                "ms": r.get("ms")})
            except BaseException as e:  # noqa: BLE001
                box["e"] = e
                return
            box["v"] = out

        th = threading.Thread(target=work, daemon=True)
        th.start()

        def poll():
            if th.is_alive():
                QtCore.QTimer.singleShot(500, poll)
                return
            self._periodic_running = False
            if "e" in box:
                self.set_status("фоновая проверка не удалась: %s" % box["e"])
                return
            self._periodic_done(box.get("v") or [])

        QtCore.QTimer.singleShot(500, poll)

    def _periodic_done(self, results):
        if not results:
            return
        for r in results:
            store.add_check(r["host"], r["code"], r["works"], r.get("ms"),
                            source="periodic")
        bad = [r for r in results if not r["works"]]
        if not bad:
            self._notify_bad = set()
            self.set_status("закреплённые сайты открываются (%d)" % len(results))
            return
        names = ", ".join(r["host"] for r in bad[:5])
        tip = "не открываются: " + names
        self.set_status("проверка закреплённых: " + tip)
        now_bad = {r["host"] for r in bad}
        changed = self._notify_bad is None or now_bad != self._notify_bad
        self._notify_bad = now_bad
        # ту же самую проблему повторно в трей не пишем: только когда состав
        # неоткрывающихся сайтов изменился, и только если окно скрыто
        if changed and not self.isVisible():
            # changed уже гарантирует, что это новое событие, поэтому
            # дополнительный временной кулдаун здесь не нужен
            self._notify("Zapret2: проверка закреплённых", tip,
                         key="periodic:" + names, cooldown=0)

    # ---------- вспомогательное ----------

    def goto(self, key):
        for i, (k, _t, _c) in enumerate(TABS):
            if k == key:
                self.tabs.setCurrentIndex(i)
                return

    def refresh_current(self):
        page = self.tabs.currentWidget()
        fn = getattr(page, "refresh", None)
        if callable(fn):
            fn()

    def busy(self, text="выполняется…"):
        self._busy += 1
        self.statusBar().showMessage(text)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.BusyCursor)

    def unbusy(self):
        self._busy = max(0, self._busy - 1)
        if self._busy == 0:
            QtWidgets.QApplication.restoreOverrideCursor()

    def set_status(self, text, ms=8000):
        if self._busy == 0:
            self.statusBar().showMessage(text, ms)

    def info(self, text):
        QtWidgets.QMessageBox.information(self, "Готово", str(text))

    def fail(self, err):
        if isinstance(err, Cancelled):
            self.set_status("операция отменена")
            return
        if isinstance(err, priv.AccountLocked):
            QtWidgets.QMessageBox.critical(
                self, "Вход временно заблокирован",
                "%s\n\n"
                "Что делать (любой из способов):\n"
                "1) меню «Справка» → «Снять блокировку пароля»;\n"
                "2) в терминале: sudo faillock --user %s --reset\n"
                "3) ничего не делать и подождать 10 минут." % (err, getpass.getuser()))
            return
        if isinstance(err, priv.NeedSudoPassword):
            QtWidgets.QMessageBox.warning(
                self, "Пароль не подошёл",
                "%s\n\n"
                "Панель больше не повторяет попытки сама: каждая неверная попытка "
                "приближает блокировку входа во всю систему на 10 минут." % err)
            return
        text = str(err)
        if isinstance(err, priv.HelperError):
            QtWidgets.QMessageBox.warning(self, "Ошибка", text)
            return
        QtWidgets.QMessageBox.critical(self, "Непредвиденная ошибка",
                                       text + "\n\n" + traceback.format_exc()[-1200:])

    def ask_password(self, hint=""):
        text, ok = QtWidgets.QInputDialog.getText(
            self, "Пароль администратора",
            f"Операция меняет системные файлы, нужен пароль пользователя {getpass.getuser()}.\n\n"
            "Внимание: три неверных пароля подряд — и система блокирует вход на 10 минут.\n"
            "Если панель ставилась командой sudo bash install-root.sh, пароль не нужен вовсе."
            + ("\n\n" + hint if hint else ""),
            QtWidgets.QLineEdit.EchoMode.Password)
        if not ok or not text:
            raise Cancelled()
        return text

    def gui_invoke(self, fn, *args):
        """Выполнить fn(*args) в GUI-потоке и дождаться ответа.

        Запросы к хелперу идут в рабочих потоках, а окна Qt можно создавать
        только в GUI-потоке, поэтому диалог пароля передаётся туда.
        """
        if (threading.current_thread() is threading.main_thread()
                or QtCore.QThread.currentThread() == self.thread()):
            return fn(*args)
        box = {}
        ready = threading.Event()

        def runner():
            try:
                box["v"] = fn(*args)
            except BaseException as e:  # noqa: BLE001
                box["e"] = e
            finally:
                ready.set()

        with self._invoke_lock:
            self._invoke_queue.append(runner)
        self._invoke_req.emit()
        if not ready.wait(300):
            raise priv.HelperError("диалог пароля не открылся: окно занято")
        if "e" in box:
            raise box["e"]
        return box.get("v")

    def _run_invoke_queue(self):
        while True:
            with self._invoke_lock:
                if not self._invoke_queue:
                    return
                runner = self._invoke_queue.pop(0)
            runner()

    def _lock_text(self):
        left = max(0, 3 - self._pw_fails)
        if left == 0:
            return ("пароль не подошёл, и система заблокировала вход на 10 минут.")
        return ("пароль не подошёл (неудачных попыток подряд: %d).\n"
                "До блокировки входа на 10 минут осталось попыток: %d.\n"
                "Повтори действие внимательнее." % (self._pw_fails, left))

    def _lock_exc(self):
        """Ошибка про пароль; после 3 неудач вход уже реально заблокирован."""
        if self._pw_fails >= 3:
            return priv.AccountLocked(self._lock_text())
        return priv.NeedSudoPassword(self._lock_text())

    def root_call(self, cmd, *args, stdin_text=None, timeout=300):
        """Вызов хелпера. Пароль спрашивается максимум один раз на действие.

        Каждую неверную попытку система считает (pam_faillock), и после третьей
        блокирует вход на 10 минут, поэтому автоматических повторов больше нет.
        """
        try:
            res = priv.call(cmd, *args, stdin_text=stdin_text,
                            timeout=timeout, password=self._pw)
        except priv.NeedSudoPassword as e:
            if self._pw is not None or "неверн" in str(e).lower():
                self._pw = None
                self._pw_fails += 1
                raise self._lock_exc()
            if self._pw_fails >= 3:
                raise self._lock_exc()
            pw = self.gui_invoke(self.ask_password, "")
            try:
                res = priv.call(cmd, *args, stdin_text=stdin_text,
                                timeout=timeout, password=pw)
            except priv.NeedSudoPassword:
                self._pw = None
                self._pw_fails += 1
                raise self._lock_exc()
            self._pw = pw
        self._pw_fails = 0
        return res

    def unlock_account(self):
        """Снять блокировку входа (pam_faillock) для текущего пользователя."""
        user = os.environ.get("USER") or getpass.getuser()

        def work():
            return self.root_call("unlock", user, timeout=60)

        def done(res):
            self._pw_fails = 0
            self.info("Блокировка входа снята.\n\nпользователь: %s\n"
                      "неудачных попыток было: %s" % (res.get("user"), res.get("before")))

        self.bg(work, done, "снимаю блокировку входа…")

    def about(self):
        QtWidgets.QMessageBox.about(
            self, "О программе",
            "<h3>Zapret2 Control %s</h3>"
            "<p>Графическая панель для zapret2 (nfqws2 + nftables) на CachyOS.</p>"
            "<p>Графический интерфейс работает от обычного пользователя и не имеет root-прав. "
            "Все изменения системы выполняет узкий хелпер <code>zapretctl</code> из "
            "<code>/usr/local/libexec/zapret2-gui/</code>.</p>"
            "<p>Каждое применение конфига: проверка синтаксиса → проверка аргументов nfqws2 "
            "→ бэкап → перезапуск → проверка доступа к YouTube и Discord → автооткат при "
            "провале.</p>" % __version__)

    def check_install(self):
        def work():
            return priv.call("env", timeout=60)

        def done(res):
            QtWidgets.QMessageBox.information(
                self, "Установка",
                "euid: %s\nбаза: %s\nконфиг: %s\nnfqws2: %s (есть: %s)\n"
                "автопилот: %s\nхелпер: %s\n\n"
                "faillock: %s, снятие блокировки: %s\nнеудачных входов у вас: %s" % (
                    res.get("euid"), res.get("base"), res.get("config"),
                    res.get("nfqws2"), res.get("nfqws2_exists"),
                    res.get("autopilot"), priv.helper_path(),
                    res.get("faillock"), res.get("unlock_supported"),
                    res.get("faillock_fails")))

        def bg_call():
            self.busy("проверяю установку…")
            box = {}
            import threading

            def w():
                try:
                    box["v"] = work()
                except BaseException as e:  # noqa: BLE001
                    box["e"] = e

            th = threading.Thread(target=w, daemon=True)
            th.start()

            def poll():
                if th.is_alive():
                    QtCore.QTimer.singleShot(120, poll)
                    return
                self.unbusy()
                if "e" in box:
                    self.fail(box["e"])
                else:
                    done(box["v"])

            QtCore.QTimer.singleShot(120, poll)

        bg_call()


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    multi = "--multi" in argv
    start_hidden = "--tray" in argv
    argv = [a for a in argv if a not in ("--multi", "--tray")]
    app = QtWidgets.QApplication(argv)
    app.setApplicationName("Zapret2 Control")
    app.setApplicationVersion(__version__)
    theme.apply(app)

    lock = None
    if not multi:
        # фиксированный путь: TMPDIR у автозапуска и у терминала может
        # отличаться, и тогда два экземпляра молча жили бы одновременно
        lock = QtCore.QLockFile("/tmp/zapret2-gui-%d.lock" % os.getuid())
        lock.setStaleLockTime(30000)
        if not lock.tryLock(300):
            QtWidgets.QMessageBox.information(
                None, "Уже открыто",
                "Панель Zapret2 Control уже запущена.\n\n"
                "Найди её окно или значок в трее. Если очень нужно второе окно - "
                "запусти программу с ключом --multi.")
            return 1

    win = MainWindow()
    if start_hidden and win.tray is not None:
        win._to_tray = True
        win._tray_tip_shown = True
        win.hide()
    else:
        win.show()
        if start_hidden and win.tray is None and hasattr(win, "statusBar"):
            win.statusBar().showMessage(
                "трей недоступен: в системе нет лотка - окно показано", 15000)
    try:
        return app.exec()
    finally:
        if lock is not None:
            try:
                lock.unlock()
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
