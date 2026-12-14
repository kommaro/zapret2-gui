"""Вкладка «Автопилот»: сторож, который сам перезапускает zapret2."""
import os

from PySide6 import QtWidgets

from .common import Page

STATUS_TXT = "/var/lib/zapret-autopilot/status.txt"
COUNTERS = "/var/lib/zapret-autopilot/counters"
RESTARTS = "/var/lib/zapret-autopilot/restarts"
TARGETS = "/opt/zapret2/autopilot/targets.conf"


def read_file(path, limit=200000):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()[:limit]
    except OSError as e:
        return "не читается: %s" % e


class AutopilotPage(Page):
    def __init__(self, win):
        super().__init__(win)
        box = self.box("Сторож zapret2 (systemd-таймер)")
        self.info = QtWidgets.QLabel("…")
        self.info.setWordWrap(True)
        box.layout().addWidget(self.info)
        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.b_refresh = QtWidgets.QPushButton("Обновить")
        self.b_check = QtWidgets.QPushButton("Проверить сейчас")
        self.b_targets = QtWidgets.QPushButton("Изменить список целей")
        for b in (self.b_refresh, self.b_check, self.b_targets):
            h.addWidget(b)
        h.addStretch(1)
        box.layout().addWidget(row)

        self.status = self.textview(box)
        self.b_refresh.clicked.connect(self.refresh)
        self.b_check.clicked.connect(self.check_now)
        self.b_targets.clicked.connect(self.edit_targets)
        self.refresh()

    def refresh(self):
        self.info.setText(
            "<b>Последний отчёт</b> (%s):<br><pre>%s</pre>"
            "<b>Счётчик перезапусков:</b> %s<br>"
            "<b>Цели</b> (%s): см. ниже" % (
                STATUS_TXT, read_file(STATUS_TXT).strip() or "нет данных",
                (read_file(RESTARTS).strip() or "0"), TARGETS))
        self.status.setPlainText(read_file(COUNTERS).strip() or "нет данных")

    def check_now(self):
        def work():
            return self.win.root_call("autopilot-check", timeout=240)

        def done(res):
            self.status.setPlainText(str(res.get("output") or res.get("error")))
            self.refresh()

        self.bg(work, done, "запускаю проверку целей…")

    def edit_targets(self):
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Цели автопилота (имя|хост|порт|класс)")
        dlg.resize(700, 480)
        lay = QtWidgets.QVBoxLayout(dlg)
        hint = QtWidgets.QLabel(
            "Формат: имя|хост|порт|класс, где класс — baseline, required или info.\n"
            "required — сайт обязан открываться, иначе сторож перезапустит zapret2.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        ed = QtWidgets.QPlainTextEdit(dlg)
        ed.setPlainText(read_file(TARGETS))
        lay.addWidget(ed, 1)
        row = QtWidgets.QHBoxLayout()
        b_save = QtWidgets.QPushButton("Сохранить", dlg)
        b_cancel = QtWidgets.QPushButton("Отмена", dlg)
        row.addStretch(1)
        row.addWidget(b_save)
        row.addWidget(b_cancel)
        lay.addLayout(row)
        b_cancel.clicked.connect(dlg.reject)

        def save():
            text = ed.toPlainText()
            dlg.accept()

            def work():
                return self.win.root_call("targets-set", stdin_text=text)

            def done(res):
                if res.get("ok"):
                    self.status.appendPlainText("цели сохранены, бэкап: %s" % res.get("backup"))
                else:
                    self.win.fail(res.get("error"))
                self.refresh()

            self.bg(work, done, "сохраняю цели…")

        b_save.clicked.connect(save)
        dlg.exec()
