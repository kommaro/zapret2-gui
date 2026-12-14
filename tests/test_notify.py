"""Уведомления: одно событие - один тост, без повторов и пачек."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from zapretgui import priv, store  # noqa: E402

BAD_PIN = [{"host": "blocked.example", "n": 1, "fn": "fake", "raw": "fake:pos=1"}]
GOOD_PIN = [{"host": "ok.example", "n": 1, "fn": "fake", "raw": "fake:pos=1"}]


class Recorder:
    """Подмена значка трея: запоминает все showMessage."""

    def __init__(self):
        self.shown = []
        self.icon = None
        self.tip = ""
        self.hidden = False

    def showMessage(self, *args):
        self.shown.append(args)

    def setIcon(self, icon):
        self.icon = icon

    def setToolTip(self, tip):
        self.tip = tip

    def hide(self):
        self.hidden = True


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    yield application


@pytest.fixture
def win(app, monkeypatch, tmp_path):
    monkeypatch.setenv("ZAPRET2_GUI_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(priv, "needs_update", lambda: False)
    monkeypatch.setattr(priv, "call", make_call(BAD_PIN))
    from zapretgui.app import MainWindow
    w = MainWindow()
    w.set_status = lambda *a, **k: None
    w.info = lambda t: None
    w.fail = lambda e: None
    w.hide()
    yield w
    w.close()


def make_call(pins, failing=("blocked.example",), quick_failing=("discord.com",)):
    def call(cmd, *args, **kwargs):
        if cmd == "pins":
            return {"ok": True, "pins": list(pins), "count": len(pins),
                    "has_block": bool(pins), "profiles": 7}
        if cmd == "probe":
            host = args[0] if args else ""
            bad = host in failing or host in quick_failing
            return {"ok": not bad, "host": host,
                    "code": "000" if bad else "200",
                    "ms": None if bad else 11, "works": not bad}
        return {"ok": True}
    return call


def pump(app, pred, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return pred()


# ---------- сам шлюз уведомлений ----------
def test_notify_dedupes_same_text(win):
    tray = Recorder()
    win.tray = tray
    assert win._notify("Заголовок", "текст", key="k") is True
    assert win._notify("Заголовок", "текст", key="k") is False
    assert len(tray.shown) == 1
    assert win._notify("Заголовок", "другой текст", key="k2") is True
    assert len(tray.shown) == 2


def test_notify_without_tray_is_noop(win):
    win.tray = None
    assert win._notify("Заголовок", "текст") is False


def test_notify_cooldown_expires(win, monkeypatch):
    tray = Recorder()
    win.tray = tray
    win._notify("Заголовок", "текст", key="k", cooldown=0.05)
    assert win._notify("Заголовок", "текст", key="k", cooldown=0.05) is False
    time.sleep(0.08)
    assert win._notify("Заголовок", "текст", key="k", cooldown=0.05) is True
    assert len(tray.shown) == 2


# ---------- быстрая проверка ----------
def test_quick_check_ignores_second_click(win, app, monkeypatch):
    calls = []

    def call(cmd, *args, **kwargs):
        if cmd == "probe":
            calls.append(args[0] if args else "")
        return make_call(BAD_PIN)(cmd, *args, **kwargs)

    monkeypatch.setattr(priv, "call", call)
    tray = Recorder()
    win.tray = tray
    win.quick_check()
    win.quick_check()          # второе нажатие не должно плодить проверки
    assert pump(app, lambda: win._quick_running is False)
    assert sorted(calls) == ["discord.com", "www.youtube.com"]
    assert len(tray.shown) == 1


def test_quick_check_repeats_quietly(win, app, monkeypatch):
    monkeypatch.setattr(priv, "call", make_call(BAD_PIN))
    tray = Recorder()
    win.tray = tray
    win.quick_check()
    assert pump(app, lambda: win._quick_running is False)
    win.quick_check()
    assert pump(app, lambda: win._quick_running is False)
    assert len(tray.shown) == 1


# ---------- фоновая проверка закреплённых ----------
def test_periodic_check_notifies_once_per_problem(win, app, monkeypatch):
    monkeypatch.setattr(priv, "call", make_call(BAD_PIN))
    tray = Recorder()
    win.tray = tray
    win.periodic_check()
    assert pump(app, lambda: len(store.checks()) == 1)
    assert len(tray.shown) == 1
    win.periodic_check()
    assert pump(app, lambda: len(store.checks()) == 2)
    # состав проблем тот же - второй раз в трей не пишем
    assert len(tray.shown) == 1
    assert win._periodic_running is False


def test_periodic_check_notifies_again_after_change(win, app, monkeypatch):
    tray = Recorder()
    win.tray = tray
    monkeypatch.setattr(priv, "call", make_call(BAD_PIN))
    win.periodic_check()
    assert pump(app, lambda: len(store.checks()) == 1)
    assert len(tray.shown) == 1
    monkeypatch.setattr(priv, "call", make_call(GOOD_PIN, failing=(), quick_failing=()))
    win.periodic_check()
    assert pump(app, lambda: len(store.checks()) == 2)
    assert len(tray.shown) == 1
    monkeypatch.setattr(priv, "call", make_call(BAD_PIN))
    win.periodic_check()
    assert pump(app, lambda: len(store.checks()) == 3)
    assert len(tray.shown) == 2


# ---------- выход из трея ----------
def test_ctrl_q_action_quits(win):
    """«Файл → Выход» (Ctrl+Q) действительно закрывает программу."""
    tray = Recorder()
    win.tray = tray
    menu = win.menuBar().actions()[0].menu()
    act = [a for a in menu.actions() if a.text() == "Выход"][0]
    assert act.shortcut().toString() == "Ctrl+Q"
    act.trigger()
    assert win._really_quit is True
    assert tray.hidden is True



def test_tray_quit_really_stops_the_app(win, app):
    """«Выход» в меню значка завершает программу, даже если окно скрыто."""
    from PySide6 import QtCore

    tray = Recorder()
    win.tray = tray
    win.hide()
    app.processEvents()
    state = {"fallback": False}

    def fallback():
        state["fallback"] = True
        app.quit()

    # в полном прогоне рядом живут окна других тестов: их закрытие не должно
    # завершать цикл событий раньше нашего quit_app
    was = app.quitOnLastWindowClosed()
    app.setQuitOnLastWindowClosed(False)
    QtCore.QTimer.singleShot(100, win.quit_app)
    QtCore.QTimer.singleShot(2500, fallback)
    try:
        rc = app.exec()
    finally:
        app.setQuitOnLastWindowClosed(was)
    assert state["fallback"] is False, "выход из трея не остановил приложение"
    assert rc == 0
    assert tray.hidden is True
    assert win._really_quit is True
