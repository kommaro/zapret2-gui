"""Вкладка «Логи»: журнал systemd по службам zapret2."""
import subprocess

from PySide6 import QtCore, QtWidgets

from .common import Page


class LogsPage(Page):
    def __init__(self, win):
        super().__init__(win)
        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QtWidgets.QLabel("Служба:"))
        self.unit = QtWidgets.QComboBox()
        self.unit.addItems(["zapret2", "zapret-autopilot", "zapret-autopilot.timer"])
        h.addWidget(self.unit)
        h.addWidget(QtWidgets.QLabel("Строк:"))
        self.count = QtWidgets.QComboBox()
        self.count.addItems(["200", "500", "2000"])
        h.addWidget(self.count)
        h.addWidget(QtWidgets.QLabel("Фильтр:"))
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText("подстрока, например error или circular")
        h.addWidget(self.filter)
        self.b_refresh = QtWidgets.QPushButton("Обновить")
        h.addWidget(self.b_refresh)
        self.auto = QtWidgets.QCheckBox("автообновление")
        h.addWidget(self.auto)
        h.addStretch(1)
        self.vbox.addWidget(row)

        self.view = self.textview(self.box("Журнал"), 360)

        self.b_refresh.clicked.connect(self.refresh)
        self.unit.currentTextChanged.connect(self.refresh)
        self.count.currentTextChanged.connect(self.refresh)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.refresh)
        self.auto.toggled.connect(self.on_auto)
        self.refresh()

    def on_auto(self, on):
        if on:
            self.timer.start()
        else:
            self.timer.stop()

    def refresh(self):
        unit = self.unit.currentText()
        n = self.count.currentText()
        try:
            p = subprocess.run(["journalctl", "-u", unit, "-n", n, "--no-pager", "-q",
                                "-o", "short-iso"], capture_output=True, text=True, timeout=40)
            out = (p.stdout or "") + (p.stderr or "")
        except (OSError, subprocess.SubprocessError) as e:
            out = "журнал недоступен: %s" % e
        pat = self.filter.text().strip().lower()
        if pat:
            out = "\n".join(x for x in out.splitlines() if pat in x.lower()) or "нет строк с «%s»" % pat
        self.view.setPlainText(out or "пусто")
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum())
