"""Вкладка «Автоподбор»: ротация стратегий и подбор обхода для одного сайта."""
import contextlib
import json
import os
import re
import subprocess

from PySide6 import QtCore, QtWidgets

from . import netdiag, priv, store
from .common import Page, fit_table

PROGRESS = "/run/zapret2-gui-autotune.json"
STOP_FILE = "/tmp/zapret2-gui-stop"


class AutotunePage(Page):
    def __init__(self, win):
        super().__init__(win)
        warn = QtWidgets.QLabel(
            "Автоподбор включает в профиль youtube.txt функцию <code>circular</code>: "
            "если стратегия перестала работать, nfqws2 сам переключается на следующую из "
            "списка. Это лечит постепенную деградацию DPI, но не помогает, если провайдер "
            "режет трафик полностью.<br>"
            "<b>Включать только по одному разу</b>: скрипт делает снимок конфига "
            "(config.noautotune), поэтому выключение всегда возвращает исходное состояние.")
        warn.setWordWrap(True)
        self.vbox.addWidget(warn)

        # установленный хелпер может быть старее панели: тогда подбор недоступен
        self._stale = priv.needs_update()
        self._pins_seen = False
        if self._stale:
            note = QtWidgets.QLabel(
                "Установленный хелпер — старой версии, он не умеет подбирать обход. "
                "Закрой панель и один раз выполни в терминале "
                "<code>sudo bash install-root.sh</code> в папке проекта.<br>"
                "До этого «Проверить сайт», «Подобрать обход» и список закреплённых "
                "сайтов работать не будут (остальные вкладки — как обычно).")
            note.setWordWrap(True)
            self.vbox.addWidget(note)

        # --- состояние автоподбора ---
        box = self.box("Состояние")
        self.state = QtWidgets.QLabel("…")
        self.state.setWordWrap(True)
        box.layout().addWidget(self.state)
        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.b_refresh = QtWidgets.QPushButton("Обновить")
        self.b_on = QtWidgets.QPushButton("Включить автоподбор")
        self.b_off = QtWidgets.QPushButton("Выключить и вернуть как было")
        h.addWidget(self.b_refresh)
        h.addWidget(self.b_on)
        h.addWidget(self.b_off)
        h.addStretch(1)
        box.layout().addWidget(row)

        # --- подбор обхода для одного сайта ---
        site = self.box("Подбор обхода для сайта")
        tip = QtWidgets.QLabel(
            "Введи адрес сайта, который не открывается (например <code>rutracker.org</code> "
            "или <code>https://lk.rt.ru/</code>). Панель по очереди примерит стратегии из "
            "списка ниже и <b>закрепит подходящую только для этого сайта</b>: остальные "
            "сайты продолжат работать как раньше. Занимает 2–5 минут, интернет при этом "
            "может подтормаживать. Конфиг сначала копируется в бэкап, при неудаче "
            "возвращается байт в байт.")
        tip.setWordWrap(True)
        site.layout().addWidget(tip)

        srow = QtWidgets.QWidget()
        sh = QtWidgets.QHBoxLayout(srow)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.addWidget(QtWidgets.QLabel("Адрес сайта:"))
        self.ed_site = QtWidgets.QLineEdit()
        self.ed_site.setPlaceholderText("например, rutracker.org")
        self.ed_site.returnPressed.connect(self.find)
        sh.addWidget(self.ed_site, 1)
        self.b_probe = QtWidgets.QPushButton("Проверить сайт")
        self.b_find = QtWidgets.QPushButton("Подобрать обход")
        self.b_stop = QtWidgets.QPushButton("Остановить подбор")
        self.b_stop.setEnabled(False)
        self.b_stop.setToolTip(
            "Просит панель прекратить перебор после текущей стратегии. "
            "Конфиг при этом возвращается как был.")
        sh.addWidget(self.b_probe)
        sh.addWidget(self.b_find)
        sh.addWidget(self.b_stop)
        site.layout().addWidget(srow)

        self.progress = QtWidgets.QLabel("")
        self.progress.setWordWrap(True)
        site.layout().addWidget(self.progress)

        self.res_table = fit_table(
            QtWidgets.QTableWidget(), ["№", "Стратегия", "Ответы", "Итог"])
        self.res_table.setMinimumHeight(140)
        site.layout().addWidget(self.res_table, 1)

        # --- закреплённые сайты ---
        pinbox = self.box("Закреплённые сайты")
        pintip = QtWidgets.QLabel(
            "Сайты, для которых стратегия подобрана и запомнена в конфиге. "
            "«Убрать» возвращает сайту общий обход — тоже с бэкапом и проверкой.")
        pintip.setWordWrap(True)
        pinbox.layout().addWidget(pintip)
        self.pin_table = fit_table(
            QtWidgets.QTableWidget(), ["Сайт", "Стратегия", "Параметры"])
        self.pin_table.setMinimumHeight(110)
        pinbox.layout().addWidget(self.pin_table, 1)
        prow = QtWidgets.QWidget()
        ph = QtWidgets.QHBoxLayout(prow)
        ph.setContentsMargins(0, 0, 0, 0)
        self.b_pins_refresh = QtWidgets.QPushButton("Обновить список")
        self.b_unpin = QtWidgets.QPushButton("Убрать выбранный")
        self.b_pins_check = QtWidgets.QPushButton("Проверить все закреплённые")
        self.b_why = QtWidgets.QPushButton("Почему не открывается?")
        self.b_why.setToolTip(
            "Разбор без прав root: DNS, соединение, TLS и HTTP по шагам. "
            "Показывает, на каком шаге ломается и что это обычно значит.")
        ph.addWidget(self.b_pins_refresh)
        ph.addWidget(self.b_unpin)
        ph.addWidget(self.b_pins_check)
        ph.addWidget(self.b_why)
        ph.addStretch(1)
        pinbox.layout().addWidget(prow)
        self.pin_check = fit_table(
            QtWidgets.QTableWidget(), ["Сайт", "Код", "Мс", "Итог"])
        self.pin_check.setMinimumHeight(90)
        pinbox.layout().addWidget(self.pin_check, 1)

        # --- история подборов ---
        hist = self.box("История подборов")
        histip = QtWidgets.QLabel(
            "Что панель уже пробовала: когда, для какого сайта, чем закончилось. "
            "Файл истории лежит в ~/.config/zapret2-gui, его можно стереть кнопкой.")
        histip.setWordWrap(True)
        hist.layout().addWidget(histip)
        self.hist_table = fit_table(
            QtWidgets.QTableWidget(), ["Когда", "Сайт", "Итог", "Стратегия", "Секунд"])
        self.hist_table.setMinimumHeight(110)
        hist.layout().addWidget(self.hist_table, 1)
        hrow = QtWidgets.QWidget()
        hh = QtWidgets.QHBoxLayout(hrow)
        hh.setContentsMargins(0, 0, 0, 0)
        self.b_hist_refresh = QtWidgets.QPushButton("Обновить историю")
        self.b_hist_use = QtWidgets.QPushButton("Подставить сайт")
        self.b_hist_clear = QtWidgets.QPushButton("Очистить историю")
        hh.addWidget(self.b_hist_refresh)
        hh.addWidget(self.b_hist_use)
        hh.addWidget(self.b_hist_clear)
        hh.addStretch(1)
        hist.layout().addWidget(hrow)

        # --- список стратегий ---
        lad = self.box("Список стратегий (LADDER_AUTO)")
        self.table = fit_table(
            QtWidgets.QTableWidget(), ["№", "Функция", "Параметры", "Участвует"])
        lad.layout().addWidget(self.table, 1)

        # --- журнал ---
        jbox = self.box("Что говорит журнал про circular")
        self.journal = self.textview(jbox, 110)

        self.b_refresh.clicked.connect(self.refresh)
        self.b_on.clicked.connect(lambda: self.toggle(True))
        self.b_off.clicked.connect(lambda: self.toggle(False))
        self.b_probe.clicked.connect(self.probe)
        self.b_find.clicked.connect(self.find)
        self.b_pins_refresh.clicked.connect(self.refresh_pins)
        self.b_unpin.clicked.connect(self.unpin)
        self.b_pins_check.clicked.connect(self.check_pins)
        self.b_why.clicked.connect(self.why)
        self.b_stop.clicked.connect(self.stop_find)
        self.b_hist_refresh.clicked.connect(self.refresh_history)
        self.b_hist_use.clicked.connect(self.use_history)
        self.b_hist_clear.clicked.connect(self.clear_history)

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self._poll)

        if self._stale:
            for b in (self.b_probe, self.b_find, self.b_pins_refresh,
                      self.b_unpin, self.b_pins_check, self.b_stop):
                b.setEnabled(False)

        self.refresh()
        self.refresh_pins()
        self.refresh_history()

    # ---------- состояние автоподбора ----------
    def refresh(self):
        def work():
            return priv.call("autotune-state", timeout=60)

        def done(res):
            enabled = res.get("enabled")
            self.state.setText(
                "Автоподбор: <b>%s</b>%s<br>circular в профиле youtube: <b>%s</b>" % (
                    "ВКЛЮЧЁН" if enabled else "выключен",
                    (" (снимок: %s)" % res["snapshot"]) if res.get("snapshot") else "",
                    "да" if res.get("circular_in_config") else "нет"))
            ladder = res.get("ladder") or []
            self.table.setRowCount(len(ladder))
            for i, it in enumerate(ladder):
                self.table.setItem(i, 0, QtWidgets.QTableWidgetItem(str(it["n"])))
                self.table.setItem(i, 1, QtWidgets.QTableWidgetItem(it["fn"]))
                self.table.setItem(i, 2, QtWidgets.QTableWidgetItem(it["raw"]))
                active, note = self._ladder_state(it)
                cell = QtWidgets.QTableWidgetItem("да" if active else "не выполняется")
                cell.setToolTip(note)
                if not active:
                    cell.setForeground(QtCore.Qt.GlobalColor.darkYellow)
                self.table.setItem(i, 3, cell)
            self.table.resizeColumnsToContents()
            self.journal.setPlainText(self.tail_journal())

        self.bg(work, done, "читаю состояние автоподбора…")

    def _ladder_state(self, it):
        """nfqws2 исполняет в circular только куски с тегом strategy=N.

        Строка без тега (или с чужим номером) в переборе не участвует - её нужно
        либо пометить тегом, либо убрать. Панель просто честно показывает это.
        """
        raw = str(it.get("raw") or "")
        n = str(it.get("n"))
        m = re.search(r"strategy=(\d+)", raw)
        if not m:
            return False, ("В строке нет тега strategy=N, поэтому circular её не запускает: "
                           "она остаётся в конфиге, но в переборе не участвует.")
        if m.group(1) != n:
            return False, ("Тег strategy=%s не совпадает с номером строки %s - "
                           "circular запустит её только вместе со стратегией %s."
                           % (m.group(1), n, m.group(1)))
        return True, "Строка участвует в переборе (тег strategy=%s)." % n

    def tail_journal(self):
        try:
            out = subprocess.run(
                ["journalctl", "-u", "zapret2", "-n", "400", "--no-pager", "-q"],
                capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        lines = [x for x in out.splitlines() if "circular" in x.lower()]
        lines.extend(self._tail_debug_log())
        return "\n".join(lines[-40:]) or "упоминаний circular в последних 400 строках нет"

    def _tail_debug_log(self):
        """Если включён отладочный лог nfqws2, победители circular видны только там."""
        path = "/var/log/zapret2-debug.log"
        try:
            with open(path, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - 65536))
                data = fh.read().decode("utf-8", "replace")
        except OSError:
            return []
        return [x for x in data.splitlines() if "circular" in x.lower()][-40:]

    def toggle(self, on):
        if on:
            ok = QtWidgets.QMessageBox.question(
                self, "Включить автоподбор?",
                "Скрипт: сделает снимок конфига, заменит стратегию для youtube.txt на "
                "circular+LADDER_AUTO, перезапустит zapret2 и проверит доступ.\n"
                "Занимает до 2 минут, интернет может моргнуть.\n\nПродолжить?")
        else:
            ok = QtWidgets.QMessageBox.question(
                self, "Выключить автоподбор?",
                "Вернуть конфиг из снимка config.noautotune и перезапустить zapret2?")
        if ok != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        def work():
            return self.win.root_call("autotune", "on" if on else "off", timeout=420)

        def done(res):
            if res.get("ok"):
                self.journal.setPlainText(str(res.get("output"))[-2000:])
                self.win.set_status("автоподбор: %s" % ("включён" if on else "выключен"))
            else:
                self.journal.setPlainText(str(res.get("output") or res.get("error")))
                self.win.fail(res.get("error") or res)
            self.refresh()

        self.bg(work, done, "переключаю автоподбор…")

    # ---------- подбор обхода ----------
    def _spec(self):
        spec = self.ed_site.text().strip()
        if not spec:
            self.win.fail("сначала введи адрес сайта")
            return ""
        return spec

    def _fill_results(self, results):
        self.res_table.setRowCount(len(results))
        for i, r in enumerate(results):
            codes = " ".join(str(c) for c in (r.get("codes") or [])) or "-"
            cells = [str(r.get("n")), str(r.get("fn")), codes, str(r.get("verdict"))]
            for j, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                if r.get("raw"):
                    item.setToolTip(str(r["raw"]))
                self.res_table.setItem(i, j, item)
        self.res_table.resizeColumnsToContents()

    def probe(self):
        if self._stale:
            return
        spec = self._spec()
        if not spec:
            return

        def work():
            return priv.call("probe", spec, timeout=90)

        def done(res):
            if res.get("ok"):
                line = "%s → код %s (%s мс): %s" % (
                    res.get("host"), res.get("code"), res.get("ms"),
                    "открывается" if res.get("works") else "НЕ открывается")
                self.progress.setText(line)
                self.win.set_status(line)
                store.add_check(res.get("host"), res.get("code"),
                                bool(res.get("works")), res.get("ms"), source="probe")
                if not res.get("works"):
                    self.progress.setText(
                        line + ". Нажми «Почему не открывается?» — панель разберёт "
                        "по шагам, где именно рвётся.")
            else:
                self.progress.setText("")
                self.win.fail(res.get("error") or res)

        self.bg(work, done, "проверяю сайт…")

    def find(self):
        if self._stale:
            return
        spec = self._spec()
        if not spec:
            return
        if QtWidgets.QMessageBox.question(
                self, "Подобрать обход?",
                "Панель по очереди примерит стратегии из списка к сайту «%s» и закрепит "
                "первую подошедшую.\n\n"
                "• занимает 2–5 минут;\n"
                "• zapret2 будет перезапускаться, интернет может подтормаживать;\n"
                "• конфиг сначала сохраняется, при неудаче возвращается как был.\n\n"
                "Начать?" % spec
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self.res_table.setRowCount(0)
        self.progress.setText("начинаю: проверяю доступ к %s…" % spec)
        with contextlib.suppress(OSError):
            os.unlink(STOP_FILE)
        self.b_find.setEnabled(False)
        self.b_stop.setEnabled(True)
        self.timer.start()

        def work():
            return self.win.root_call("find", spec, timeout=420)

        def done(res):
            self.timer.stop()
            self.b_stop.setEnabled(False)
            self.b_find.setEnabled(True)
            self._fill_results(res.get("results") or [])
            w = res.get("winner") or {}
            store.add_find(res.get("host") or spec, bool(res.get("ok")),
                           strategy=w.get("n"), fn=w.get("fn"),
                           tested=res.get("tested"), elapsed=res.get("elapsed"),
                           error=None if res.get("ok") else res.get("error"))
            self.refresh_history()
            if res.get("ok"):
                w = res.get("winner") or {}
                self.progress.setText(
                    "Готово: для %s закреплена стратегия %s (%s), ответ %s, %s с." % (
                        res.get("host"), w.get("n"), w.get("fn"),
                        res.get("check"), res.get("elapsed")))
                self.win.set_status("обход для %s подобрал и закрепил" % res.get("host"))
                self.win.info(str(res.get("report") or ""))
            else:
                self.progress.setText("Не получилось: %s" % (res.get("error") or ""))
                self.win.fail(res.get("error") or res)
            self.refresh_pins()
            self.refresh()

        self.bg(work, done, "подбираю обход для %s…" % spec)

    def _poll(self):
        try:
            with open(PROGRESS, encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(st, dict):
            return
        if st.get("active"):
            self.progress.setText(
                "%s — стратегия %s из %s (№%s)" % (
                    st.get("stage") or "идёт подбор", st.get("i"),
                    st.get("total"), st.get("strategy")))
        else:
            if self.b_stop.isEnabled():
                # подбор закончился сам (успех, отказ или падение хелпера):
                # возвращаем кнопки и подчищаем просьбу об остановке
                self.timer.stop()
                self.b_stop.setEnabled(False)
                self.b_find.setEnabled(True)
                with contextlib.suppress(OSError):
                    os.unlink(STOP_FILE)
            if st.get("error"):
                self.progress.setText("подбор остановлен: %s" % st["error"])

    # ---------- закреплённые сайты ----------
    def refresh_pins(self):
        if self._stale:
            return

        def work():
            return priv.call("pins", timeout=60)

        def done(res):
            pins = res.get("pins") or []
            self.pin_table.setRowCount(len(pins))
            for i, p in enumerate(pins):
                self.pin_table.setItem(i, 0, QtWidgets.QTableWidgetItem(str(p.get("host"))))
                fn = QtWidgets.QTableWidgetItem("%s (№%s)%s" % (
                    p.get("fn") or "?", p.get("n") or "?",
                    " +QUIC" if p.get("quic") else ""))
                if p.get("quic"):
                    fn.setToolTip("сайт закрыт и по TCP (TLS), и по UDP (QUIC)")
                self.pin_table.setItem(i, 1, fn)
                item = QtWidgets.QTableWidgetItem(str(p.get("raw") or ""))
                item.setToolTip(str(p.get("raw") or ""))
                self.pin_table.setItem(i, 2, item)
            self.pin_table.resizeColumnsToContents()
            self.b_unpin.setEnabled(bool(pins))
            self._note_pins_changed(pins)

        self.bg(work, done, "читаю закреплённые сайты…")

    def _note_pins_changed(self, pins):
        """Сравнить закрепления с прошлым запуском и сказать, если что-то поменялось."""
        first = not self._pins_seen
        self._pins_seen = True
        diff = store.pins_diff(pins)
        store.set_pins_snapshot(pins)
        if first:
            return
        parts = []
        for key, word in (("added", "появились"), ("removed", "исчезли"),
                          ("changed", "изменились")):
            items = diff.get(key) or []
            if items:
                parts.append(word + ": " + ", ".join(
                    str(i.get("host")) for i in items))
        if parts:
            self.win.set_status("закрепления поменялись с прошлого запуска — " +
                                "; ".join(parts))

    def unpin(self):
        if self._stale:
            return
        row = self.pin_table.currentRow()
        if row < 0:
            self.win.fail("выбери строку в таблице закреплённых сайтов")
            return
        item = self.pin_table.item(row, 0)
        host = item.text() if item else ""
        if not host:
            return
        if QtWidgets.QMessageBox.question(
                self, "Убрать закрепление?",
                "Сайт %s снова будет обслуживаться общим обходом. "
                "Панель проверит конфиг, перезапустит zapret2 и при неудаче вернёт как было."
                "\n\nПродолжить?" % host
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        def work():
            return self.win.root_call("unpin", host, timeout=180)

        def done(res):
            if res.get("ok"):
                self.win.set_status("закрепление для %s снято" % res.get("host"))
            else:
                self.win.fail(res.get("error") or res)
            self.refresh_pins()
            self.refresh()

        self.bg(work, done, "снимаю закрепление…")

    # ---------- проверки и разбор ----------
    def check_pins(self):
        """Пройтись по всем закреплённым сайтам и показать, что из них живо."""
        hosts = []
        for i in range(self.pin_table.rowCount()):
            item = self.pin_table.item(i, 0)
            if item and item.text():
                hosts.append(item.text())
        if not hosts:
            self.win.fail("закреплённых сайтов нет - сначала подбери обход для сайта")
            return

        def work():
            out = []
            for host in hosts:
                try:
                    out.append((host, priv.call("probe", host, timeout=90)))
                except priv.HelperError as e:
                    out.append((host, {"ok": False, "error": str(e)}))
            return out

        def done(res):
            self.pin_check.setRowCount(len(res))
            bad = []
            for i, (host, r) in enumerate(res):
                r = r or {}
                err = r.get("error") or ""
                code = r.get("code") or "-"
                if err:
                    works = False
                else:
                    works = bool(r.get("ok")) and (code[:1] in "23" or code == "403")
                if err:
                    store.add_check(host, "", False, None, source="pins", note=err[:200])
                else:
                    store.add_check(host, code, works, r.get("ms"), source="pins")
                verdict = "открывается" if works else ("ошибка: %s" % err if err
                                                       else "НЕ открывается")
                cells = [host, code, str(r.get("ms") or "-"), verdict]
                for j, text in enumerate(cells):
                    item = QtWidgets.QTableWidgetItem(text)
                    if not works:
                        item.setToolTip(verdict)
                    self.pin_check.setItem(i, j, item)
                if not works:
                    bad.append(host)
            self.pin_check.resizeColumnsToContents()
            if bad:
                self.progress.setText(
                    "не открываются: %s. Выбери строку в таблице закреплённых и нажми "
                    "«Почему не открывается?»." % ", ".join(bad))
                self.win.set_status("проблемы с закреплёнными: %s" % ", ".join(bad))
            else:
                self.progress.setText("все закреплённые сайты открываются (%d шт.)" % len(res))
                self.win.set_status("закреплённые сайты в порядке")

        self.bg(work, done, "проверяю закреплённые сайты…")

    def why(self):
        """Пошаговый разбор без прав root: DNS, TCP, TLS, HTTP."""
        spec = self.ed_site.text().strip()
        if not spec:
            row = self.pin_table.currentRow()
            if row >= 0:
                item = self.pin_table.item(row, 0)
                spec = item.text() if item else ""
        if not spec:
            self.win.fail("введи адрес сайта сверху или выбери строку в таблице "
                          "закреплённых сайтов")
            return
        host = re.sub(r"^[a-zA-Z]+://", "", spec).split("/")[0].split(":")[0].strip()
        if not host:
            self.win.fail("не понял адрес: %s" % spec)
            return

        def work():
            return netdiag.diagnose(host)

        def done(res):
            res = res or {}
            self.progress.setText("%s: %s" % (host, res.get("reason") or "разбор готов"))
            store.add_check(host, res.get("code") or "", bool(res.get("ok")), None,
                            source="diag", note=res.get("stage"))
            self.win.info(netdiag.report_text(res))

        self.bg(work, done, "разбираюсь, почему %s не открывается…" % host)

    def stop_find(self):
        """Мягкая остановка: хелпер дочитает текущую стратегию и вернёт конфиг."""
        try:
            with open(STOP_FILE, "w", encoding="utf-8") as fh:
                fh.write("stop")
        except OSError as e:
            self.win.fail("не смог создать файл остановки (%s). Подбор сам "
                          "закончится или прервётся по таймауту." % e)
            return
        self.b_stop.setEnabled(False)
        self.progress.setText(
            "останавливаю: подбор прекратится после текущей стратегии, конфиг "
            "вернётся как был.")

    # ---------- история подборов ----------
    def refresh_history(self):
        recs = store.finds()
        recs = list(reversed(recs[-60:]))
        self.hist_table.setRowCount(len(recs))
        for i, rec in enumerate(recs):
            strategy = rec.get("strategy")
            cells = [
                str(rec.get("ts") or ""),
                str(rec.get("host") or ""),
                "подошло" if rec.get("ok") else "не подошло",
                str(strategy) if strategy else "-",
                str(rec.get("elapsed") or "-"),
            ]
            for j, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                err = rec.get("error")
                if err:
                    item.setToolTip(str(err))
                self.hist_table.setItem(i, j, item)
        self.hist_table.resizeColumnsToContents()
        if not recs:
            self.hist_table.setRowCount(1)
            item = QtWidgets.QTableWidgetItem("пока пусто")
            self.hist_table.setItem(0, 0, item)

    def use_history(self):
        row = self.hist_table.currentRow()
        if row < 0:
            self.win.fail("выбери строку в истории")
            return
        item = self.hist_table.item(row, 1)
        host = item.text() if item else ""
        if not host or host == "пока пусто":
            return
        self.ed_site.setText(host)
        self.win.set_status("в поле адреса подставлен %s" % host)

    def clear_history(self):
        if QtWidgets.QMessageBox.question(
                self, "Очистить историю?",
                "Удалить список прошлых подборов? На конфиг и закрепления это "
                "не влияет - только на памятку в этой вкладке."
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        store.clear_finds()
        self.refresh_history()
        self.win.set_status("история подборов очищена")
