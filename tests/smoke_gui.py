"""Дымовой тест интерфейса без дисплея: строит окно и выходит через 4 с."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6 import QtCore, QtWidgets  # noqa: E402

from zapretgui.app import MainWindow  # noqa: E402

errors = []


def main():
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow()
    win.fail = lambda e: errors.append("FAIL: %s" % str(e)[:300])
    win.info = lambda t: errors.append("INFO: %s" % str(t)[:200])
    win.show()
    print("tabs:", win.tabs.count())
    for i in range(win.tabs.count()):
        print("  %d %s -> %s" % (i, win.tabs.tabText(i),
                                 win.tabs.widget(i).__class__.__name__))

    def finish():
        win.close()
        app.quit()

    QtCore.QTimer.singleShot(4000, finish)
    app.exec()
    for e in errors:
        print(e)
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
