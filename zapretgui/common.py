"""Общие кирпичики вкладок."""
import threading

from PySide6 import QtCore, QtGui, QtWidgets

MONO = QtGui.QFont("DejaVu Sans Mono", 9)


class Page(QtWidgets.QScrollArea):
    """Базовая вкладка: прокручиваемое тело, помощники вёрстки, фоновые задачи.

    Прокрутка нужна из-за «Автоподбора»: его содержимое выше любого экрана,
    и без неё всё окно не могло стать ниже ~1300 px.
    """

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        body = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(body)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        self.setWidget(body)
        self.body = body
        self.vbox = lay

    def box(self, title):
        b = QtWidgets.QGroupBox(title)
        inner = QtWidgets.QVBoxLayout()
        inner.setContentsMargins(10, 8, 10, 8)
        inner.setSpacing(8)
        b.setLayout(inner)
        self.vbox.addWidget(b)
        return b

    def hrow(self, parent, *items):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        for it in items:
            if it is None:
                h.addStretch(1)
            elif isinstance(it, str):
                h.addWidget(QtWidgets.QLabel(it))
            else:
                h.addWidget(it)
        parent.layout().addWidget(w)
        return w

    def textview(self, parent, height=None):
        t = QtWidgets.QPlainTextEdit()
        t.setReadOnly(True)
        t.setFont(MONO)
        t.setMaximumBlockCount(4000)
        if height:
            t.setMinimumHeight(height)
        parent.layout().addWidget(t)
        return t

    def button(self, parent, text, slot, tip=""):
        b = QtWidgets.QPushButton(text)
        if tip:
            b.setToolTip(tip)
        b.clicked.connect(slot)
        if parent is None:
            return b
        parent.layout().addWidget(b)
        return b

    def bg(self, fn, done, busy_text="выполняется…"):
        """Выполнить fn в потоке, результат отдать в done (в GUI-потоке)."""
        self.win.busy(busy_text)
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
            self.win.unbusy()
            if "e" in box:
                self.win.fail(box["e"])
            else:
                done(box.get("v"))

        QtCore.QTimer.singleShot(120, poll)


def fit_table(table, headers):
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(24)
    table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    table.setCornerButtonEnabled(False)
    table.setHorizontalScrollMode(
        QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
    head = table.horizontalHeader()
    head.setStretchLastSection(True)
    head.setDefaultAlignment(
        QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter)
    return table
