"""Вкладка «Профили»: что именно делает каждый профиль desync."""
from PySide6 import QtWidgets

from . import config_model
from .common import Page


class ProfilesPage(Page):
    def __init__(self, win):
        super().__init__(win)
        info = QtWidgets.QLabel(
            "Профили читаются из NFQWS2_OPT. Порядок важен: nfqws2 применяет первый "
            "подходящий профиль, поэтому профиль для youtube.txt стоит выше общего.<br>"
            "Редактирование — на вкладке «Конфиг» (здесь только просмотр, чтобы случайно "
            "не сломать рабочие правила).")
        info.setWordWrap(True)
        self.vbox.addWidget(info)

        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.b_refresh = QtWidgets.QPushButton("Обновить")
        self.b_edit = QtWidgets.QPushButton("Открыть в «Конфиге»")
        h.addWidget(self.b_refresh)
        h.addWidget(self.b_edit)
        h.addStretch(1)
        self.vbox.addWidget(row)

        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Профиль", "Что делает"])
        self.tree.setColumnWidth(0, 80)
        self.vbox.addWidget(self.tree, 1)

        self.detail = QtWidgets.QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(170)
        self.vbox.addWidget(self.detail)

        self.b_refresh.clicked.connect(self.refresh)
        self.b_edit.clicked.connect(lambda: self.win.goto("config"))
        self.tree.currentItemChanged.connect(self.show_detail)
        self.refresh()

    def refresh(self):
        self.tree.clear()
        try:
            profiles = config_model.parse_profiles()
        except OSError as e:
            self.detail.setPlainText("конфиг не читается: %s" % e)
            return
        for p in profiles:
            node = QtWidgets.QTreeWidgetItem(["#%d" % p["n"], config_model.describe(p)])
            for tok in p["tokens"]:
                QtWidgets.QTreeWidgetItem(node, ["", tok])
            self.tree.addTopLevelItem(node)
        self.tree.expandAll()
        self.win.set_status("профилей: %d" % len(profiles))

    def show_detail(self, item, _prev=None):
        if item is None:
            return
        top = item
        while top.parent() is not None:
            top = top.parent()
        lines = [top.text(1)]
        child = top.child(0)
        while child is not None:
            lines.append("  " + child.text(1))
            child = child.nextSibling()
        self.detail.setPlainText("\n".join(lines))
