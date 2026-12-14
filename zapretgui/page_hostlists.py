"""Вкладка «Списки»: hostlist-файлы и авто-список доменов."""
from PySide6 import QtWidgets

from . import presets, priv
from .common import Page


class HostlistsPage(Page):
    def __init__(self, win):
        super().__init__(win)
        self._data = {}

        top = QtWidgets.QGroupBox("Файлы списков доменов")
        top.setLayout(QtWidgets.QVBoxLayout())
        self.vbox.addWidget(top)

        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QtWidgets.QLabel("Список:"))
        self.combo = QtWidgets.QComboBox()
        self.combo.setMinimumWidth(240)
        self.combo.setEditable(True)  # можно набрать имя нового списка
        self.combo.lineEdit().setPlaceholderText("выберите список или введите новое имя")
        h.addWidget(self.combo)
        h.addWidget(QtWidgets.QLabel("Домен:"))
        self.edit = QtWidgets.QLineEdit()
        self.edit.setPlaceholderText("например example.com")
        h.addWidget(self.edit)
        self.b_add = QtWidgets.QPushButton("Добавить")
        self.b_del = QtWidgets.QPushButton("Удалить выбранное")
        self.b_reload = QtWidgets.QPushButton("Обновить")
        for b in (self.b_add, self.b_del, self.b_reload):
            h.addWidget(b)
        h.addStretch(1)
        top.layout().addWidget(row)

        self.listw = QtWidgets.QListWidget()
        self.listw.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        top.layout().addWidget(self.listw, 1)

        preset = QtWidgets.QGroupBox("Готовые списки")
        preset.setLayout(QtWidgets.QVBoxLayout())
        self.vbox.addWidget(preset)
        self.preset_info = QtWidgets.QLabel("…")
        self.preset_info.setWordWrap(True)
        preset.layout().addWidget(self.preset_info)
        prow = QtWidgets.QWidget()
        ph = QtWidgets.QHBoxLayout(prow)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.addWidget(QtWidgets.QLabel("Создать список:"))
        self.preset_buttons = {}
        for fname, (title, hosts) in presets.HOSTLISTS.items():
            b = QtWidgets.QPushButton(title)
            b.setToolTip("записать в %s набор из %d доменов (старый файл — в бэкап)"
                         % (fname, len(hosts)))
            b.clicked.connect(lambda checked=False, f=fname: self.create_preset(f))
            ph.addWidget(b)
            self.preset_buttons[fname] = b
        # кнопка Steam осталась отдельным именем: её ищут тесты и старые сборки
        self.b_steam = self.preset_buttons["steam.txt"]
        ph.addStretch(1)
        preset.layout().addWidget(prow)

        auto = QtWidgets.QGroupBox("Авто-список (autohostlist: домены, которые zapret2 сам признал заблокированными)")
        auto.setLayout(QtWidgets.QVBoxLayout())
        self.vbox.addWidget(auto)
        self.auto_info = QtWidgets.QLabel("…")
        auto.layout().addWidget(self.auto_info)
        self.auto_list = QtWidgets.QPlainTextEdit()
        self.auto_list.setReadOnly(True)
        self.auto_list.setMaximumHeight(150)
        auto.layout().addWidget(self.auto_list)

        self.b_reload.clicked.connect(self.refresh)
        self.b_add.clicked.connect(self.add)
        self.b_del.clicked.connect(self.delete)
        self.combo.currentTextChanged.connect(self.fill_list)
        self.refresh()

    def refresh(self):
        def work():
            return priv.call("hostlists", timeout=60)

        def done(res):
            if not res or not res.get("ok"):
                self.auto_info.setText("ошибка: %s" % (res or {}).get("error"))
                return
            self._data = {it["name"]: it for it in res.get("items", [])}
            cur = self.combo.currentText()
            self.combo.blockSignals(True)
            self.combo.clear()
            self.combo.addItems(sorted(self._data))
            if cur in self._data:
                self.combo.setCurrentText(cur)
            self.combo.blockSignals(False)
            self.fill_list(self.combo.currentText())
            self.auto_info.setText(
                "доменов в авто-списке: <b>%d</b> (файл %s). Добавлять их туда руками не нужно — "
                "это делает сам zapret2." % (res.get("auto_count", 0),
                                              "/opt/zapret2/ipset/zapret-hosts-auto.txt"))
            self.auto_list.setPlainText("\n".join(res.get("auto", [])))
            self._update_preset()

        self.bg(work, done, "читаю списки…")

    def fill_list(self, name):
        it = self._data.get(name)
        self.listw.clear()
        if not it:
            return
        self.listw.addItems(it["domains"])
        self.win.set_status("%s: %d доменов" % (name, it["count"]))

    def _update_preset(self):
        lines = ["Кнопки перезаписывают файл готовым набором доменов; старый файл "
                 "остаётся в копии <b>*.gui-&lt;дата&gt;</b>."]
        for fname, (title, hosts) in presets.HOSTLISTS.items():
            have = self._data.get(fname)
            if have:
                lines.append("• <b>%s</b> (%s) — уже есть, %d доменов; кнопка заменит их "
                             "набором из %d." % (fname, title, have.get("count", 0), len(hosts)))
            else:
                lines.append("• <b>%s</b> (%s) — пока нет; кнопка создаст его с %d доменами."
                             % (fname, title, len(hosts)))
        lines.append("Сам список ничего не блокирует: профилю в конфиге нужна строка "
                     "<b>--hostlist=/opt/zapret2/hostlists/&lt;файл&gt;</b> — это видно "
                     "во вкладке «Конфиг».")
        self.preset_info.setText("<br>".join(lines))

    def create_preset(self, fname):
        title, hosts = presets.HOSTLISTS.get(fname, (fname, []))
        if not hosts:
            self.win.set_status("неизвестный готовый список: %s" % fname)
            return
        # hostlist-set появился в хелпере версии 6: со старым хелпером кнопка
        # молча ничего не сделает, поэтому сразу говорим, что переустановить
        try:
            stale = priv.needs_update()
        except Exception:  # noqa: BLE001
            stale = False
        if stale:
            self.win.set_status("хелпер старой версии: список %s создаст только новый. "
                                "Один раз выполните в папке программы: sudo bash install-root.sh"
                                % fname)
            return
        text = "\n".join(hosts) + "\n"

        def work():
            return self.win.root_call("hostlist-set", fname, stdin_text=text, timeout=120)

        def done(res):
            res = res or {}
            if res.get("ok"):
                cnt = res.get("count", len(hosts))
                self.win.set_status("список %s готов: %s доменов — не забудьте строку "
                                    "--hostlist=/opt/zapret2/hostlists/%s в конфиге"
                                    % (fname, cnt, fname))
                self.refresh()
            else:
                self.win.fail("не удалось создать список %s: %s"
                              % (fname, res.get("error") or "нет ответа хелпера"))

        self.bg(work, done, "создаю список %s…" % fname)

    def create_steam(self):
        self.create_preset("steam.txt")

    def add(self):
        name = self.combo.currentText()
        domain = self.edit.text().strip()
        if not name or not domain:
            return

        def work():
            return self.win.root_call("hostlist-add", name, domain)

        def done(res):
            if res.get("ok"):
                self.edit.clear()
                self.refresh()
            else:
                self.win.fail(res.get("error") or res)

        self.bg(work, done, "добавляю домен…")

    def delete(self):
        name = self.combo.currentText()
        selected = [i.text() for i in self.listw.selectedItems()]
        if not selected:
            return
        if QtWidgets.QMessageBox.question(
                self, "Удалить",
                "Удалить из %s: %s?" % (name, ", ".join(selected[:8]))
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        def work():
            bad = []
            for dom in selected:
                res = self.win.root_call("hostlist-del", name, dom)
                if not res.get("ok"):
                    bad.append(dom)
            return bad

        def done(bad):
            if bad:
                self.win.fail("не удалось удалить: %s" % ", ".join(bad))
            self.refresh()

        self.bg(work, done, "удаляю…")
