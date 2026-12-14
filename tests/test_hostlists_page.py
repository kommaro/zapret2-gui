"""Вкладка «Списки»: готовый набор Steam создаёт файл через хелпер."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from zapretgui import page_hostlists as ph  # noqa: E402
from zapretgui import presets, priv  # noqa: E402

CALLS = []
ITEMS = []
RESULT = {"ok": True, "name": "steam.txt", "count": len(presets.STEAM_HOSTS), "before": 0}


def pump(app, pred, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return pred()


def fake_call(cmd, *args, **kw):
    if cmd == "hostlists":
        return {"ok": True, "items": list(ITEMS), "auto_count": 0, "auto": []}
    return {"ok": True}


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
        CALLS.append((cmd, args, kw))
        return dict(RESULT)


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    yield application


@pytest.fixture
def page(app, monkeypatch):
    monkeypatch.setattr(priv, "call", fake_call)
    monkeypatch.setattr(priv, "needs_update", lambda: False)
    CALLS.clear()
    win = FakeWin()
    widget = ph.HostlistsPage(win)
    yield widget, win
    widget.deleteLater()


def test_combo_is_editable(page):
    widget, _win = page
    assert widget.combo.isEditable() is True
    assert widget.b_steam.text() == "Steam"
    assert [b.text() for b in widget.preset_buttons.values()] == [
        "Steam", "Discord", "YouTube", "Dawn of War"]


def test_each_preset_writes_its_own_file(page, app):
    """Кнопки Discord, YouTube и Dawn of War пишут свои файлы своим набором."""
    widget, win = page
    for fname in ("discord.txt", "youtube.txt", "dawn-of-war.txt"):
        widget.create_preset(fname)
        assert pump(app, lambda: any(c[0] == "hostlist-set" and c[1] == (fname,) for c in CALLS))
        _cmd, _args, kw = [c for c in CALLS if c[1] == (fname,)][0]
        assert kw["stdin_text"].strip().splitlines() == presets.HOSTLISTS[fname][1]
        assert pump(app, lambda: any("список %s готов" % fname in m for m in win.messages))


def test_steam_preset_writes_all_hosts(page, app):
    widget, win = page
    widget.create_steam()
    assert pump(app, lambda: CALLS)
    cmd, args, kw = CALLS[0]
    assert cmd == "hostlist-set"
    assert args == ("steam.txt",)
    lines = kw["stdin_text"].strip().splitlines()
    assert lines == presets.STEAM_HOSTS
    assert pump(app, lambda: any("steam.txt готов" in m for m in win.messages))


def test_steam_preset_reports_helper_error(page, app):
    widget, win = page
    RESULT.clear()
    RESULT.update({"ok": False, "error": "нужны права root"})
    try:
        widget.create_steam()
        assert pump(app, lambda: any("не удалось создать список steam.txt" in m
                                     for m in win.messages))
    finally:
        RESULT.clear()
        RESULT.update({"ok": True, "name": "steam.txt", "count": len(presets.STEAM_HOSTS),
                       "before": 0})


def test_preset_hint_mentions_existing_file(app, monkeypatch):
    monkeypatch.setattr(priv, "call", fake_call)
    monkeypatch.setattr(priv, "needs_update", lambda: False)
    ITEMS[:] = [{"name": "steam.txt", "count": 3, "domains": ["a.com", "b.com", "c.com"]}]
    try:
        win = FakeWin()
        widget = ph.HostlistsPage(win)
        assert pump(app, lambda: "steam.txt" in widget.preset_info.text())
        assert "уже есть" in widget.preset_info.text()
        assert "3" in widget.preset_info.text()
        widget.deleteLater()
        win.deleteLater()
    finally:
        ITEMS.clear()


def test_stale_helper_is_explained(app, monkeypatch):
    """Со старым хелпером кнопка не молчит, а просит переустановить."""
    monkeypatch.setattr(priv, "call", fake_call)
    monkeypatch.setattr(priv, "needs_update", lambda: True)
    CALLS.clear()
    win = FakeWin()
    widget = ph.HostlistsPage(win)
    widget.create_steam()
    app.processEvents()
    assert CALLS == []
    assert any("install-root.sh" in m for m in win.messages)
    widget.deleteLater()
    win.deleteLater()
