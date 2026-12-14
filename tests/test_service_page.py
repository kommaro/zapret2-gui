"""Вкладка «Сервис»: результат кнопок — по-русски, без служебных словарей."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from zapretgui import page_service as ps  # noqa: E402
from zapretgui import priv  # noqa: E402

STATUS = {"ok": True, "active": "active", "enabled": "enabled", "since": "сегодня 10:00",
          "pid": 123, "nft": True, "profiles": 6, "ports_tcp": "80,443", "ports_udp": "443",
          "mode_filter": "hostlist", "fwtype": "nfqws2", "config_size": 1000}
RES = {}
CALLS = []


def pump(app, pred, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return pred()


class FakeWin(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.messages = []

    def set_status(self, text, ms=8000):
        self.messages.append(text)

    def busy(self, text):
        self.messages.append("занято: " + text)

    def unbusy(self):
        pass

    def fail(self, err):
        self.messages.append("fail:%s" % err)

    def root_call(self, cmd, *args, **kw):
        CALLS.append((cmd,) + args)
        return dict(RES)


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    yield application


@pytest.fixture
def page(app, monkeypatch):
    monkeypatch.setattr(priv, "call", lambda cmd, **kw: dict(STATUS))
    CALLS.clear()
    win = FakeWin()
    widget = ps.ServicePage(win)
    assert pump(app, lambda: "Служба" in widget.lbl.text())
    yield widget, win
    widget.deleteLater()


@pytest.fixture
def yes(monkeypatch):
    """Подтверждение в диалоге: без этого модальное окно висит в offscreen."""
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        lambda *a, **kw: QtWidgets.QMessageBox.StandardButton.Yes)


def test_state_is_shown(page):
    widget, _win = page
    assert "active" in widget.lbl.text()
    assert "Профилей desync" in widget.lbl.text()
    assert "nfqws2" in widget.lbl.text()


def test_restart_prints_russian_success(page, app, yes):
    widget, win = page
    RES.clear()
    RES.update({"ok": True, "action": "restart", "active": "active", "error": ""})
    widget.log.clear()
    widget.action("restart")
    assert pump(app, lambda: widget.log.toPlainText() != "")
    text = widget.log.toPlainText()
    assert "Служба zapret2 перезапущена." in text
    assert "{" not in text and "systemctl" not in text
    assert any("перезапущена" in m for m in win.messages)
    assert CALLS[-1] == ("svc", "restart")


def test_stop_failure_is_explained(page, app, yes):
    widget, _win = page
    RES.clear()
    RES.update({"ok": False, "action": "stop", "error": "Unit zapret2.service not found."})
    widget.log.clear()
    widget.action("stop")
    assert pump(app, lambda: widget.log.toPlainText() != "")
    text = widget.log.toPlainText()
    assert "Не удалось остановить службу: Unit zapret2.service not found." in text
    assert "{" not in text


def test_confirm_dialog_uses_russian_verb(page, monkeypatch):
    widget, _win = page
    seen = {}

    def fake_question(parent, title, text, *a, **kw):
        seen["text"] = text
        return QtWidgets.QMessageBox.StandardButton.No

    monkeypatch.setattr(QtWidgets.QMessageBox, "question", fake_question)
    widget.action("restart")
    assert "перезапустить" in seen["text"]
    assert "restart" not in seen["text"]


def test_unknown_action_is_reported(page):
    widget, win = page
    CALLS.clear()
    widget.action("magic")
    assert CALLS == []
    assert any("неизвестное действие" in m for m in win.messages)
