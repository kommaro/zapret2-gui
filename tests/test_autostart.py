"""Автозапуск при входе и фоновая проверка закреплённых (без root и сети)."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from zapretgui import priv, store  # noqa: E402

PINS = [
    {"host": "rutracker.org", "n": 3, "fn": "multidisorder",
     "raw": "multidisorder:pos=1"},
    {"host": "blocked.example", "n": 4, "fn": "fake",
     "raw": "fake:pos=1"},
]


def fake_call(cmd, *args, **kwargs):
    if cmd == "pins":
        return {"ok": True, "pins": list(PINS), "count": len(PINS),
                "has_block": True, "profiles": 7}
    if cmd == "probe":
        host = args[0] if args else ""
        if host == "blocked.example":
            return {"ok": False, "host": host, "code": "000", "works": False}
        return {"ok": True, "host": host, "code": "200", "ms": 12,
                "works": True}
    return {"ok": True}


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    yield application


def pump(app, pred, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return pred()


@pytest.fixture
def win(app, monkeypatch, tmp_path):
    monkeypatch.setenv("ZAPRET2_GUI_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(priv, "call", fake_call)
    monkeypatch.setattr(priv, "needs_update", lambda: False)
    from zapretgui.app import MainWindow
    w = MainWindow()
    w.set_status = lambda *a, **k: None
    w.info = lambda t: None
    w.fail = lambda e: None
    yield w
    w.close()


# ---------- store: файл автозапуска ----------
def test_autostart_path_honours_xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    assert store.autostart_path() == str(
        tmp_path / "cfg" / "autostart" / "zapret2-gui.desktop")


def test_set_autostart_writes_and_removes(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    assert store.autostart_enabled() is False
    assert store.set_autostart(True) is True
    path = store.autostart_path()
    assert store.autostart_enabled() is True
    text = open(path, encoding="utf-8").read()
    assert "[Desktop Entry]" in text
    assert "Type=Application" in text
    assert "--tray" in text
    assert "main.py" in text
    assert oct(os.stat(path).st_mode & 0o777) == "0o644"
    assert store.set_autostart(False) is False
    assert not os.path.exists(path)
    # повторное выключение не падает
    assert store.set_autostart(False) is False


def test_autostart_command_quotes_spaces(tmp_path, monkeypatch):
    folder = tmp_path / "Мои документы" / "zapret2-gui"
    monkeypatch.setattr(store, "PROJECT_DIR", str(folder))
    cmd = store.autostart_command()
    assert cmd.endswith("--tray")
    assert '"%s"' % os.path.join(str(folder), "main.py") in cmd


# ---------- окно: меню, таймер, уведомление ----------
def test_menu_autostart_and_timer_off(win):
    assert win.act_autostart.isCheckable()
    assert win.act_autostart.isChecked() is False
    assert win.check_timer.isActive() is False
    assert set(win._period_actions) == {0, 30, 60, 180, 360}


def test_toggle_autostart_from_menu(win):
    win.act_autostart.setChecked(True)
    assert os.path.isfile(store.autostart_path())
    assert win.act_autostart.isChecked() is True
    win.act_autostart.setChecked(False)
    assert not os.path.isfile(store.autostart_path())


def test_toggle_autostart_reports_both_states(win, app):
    win.act_autostart.setChecked(True)
    assert "включён" in win.statusBar().currentMessage()
    win.act_autostart.setChecked(False)
    assert "выключен" in win.statusBar().currentMessage()


def test_check_period_starts_and_stops_timer(win):
    win.set_check_period(30)
    assert win.check_timer.isActive()
    assert win.check_timer.interval() == 30 * 60 * 1000
    assert win._period_actions[30].isChecked()
    assert win.settings.value("check/period_minutes") in (30, "30")
    win.set_check_period(0)
    assert win.check_timer.isActive() is False
    assert win._period_actions[0].isChecked()


def test_periodic_check_records_and_notifies(win, app):
    shown = []

    class Tray:
        def showMessage(self, *args):
            shown.append(args)

    win.tray = Tray()
    win.hide()
    win.periodic_check()
    assert pump(app, lambda: len(store.checks()) == 2)
    items = {c["host"]: c for c in store.checks()}
    assert items["rutracker.org"]["works"] is True
    assert items["blocked.example"]["works"] is False
    assert items["blocked.example"]["source"] == "periodic"
    assert shown and "blocked.example" in shown[0][1]
    assert win._periodic_running is False
    assert win.check_timer  # объект жив


def test_periodic_check_silent_when_all_ok(win, app, monkeypatch):
    monkeypatch.setattr(priv, "call", lambda cmd, *a, **k: (
        {"ok": True, "pins": list(PINS[:1])} if cmd == "pins" else
        {"ok": True, "code": "200", "ms": 5}))
    shown = []

    class Tray:
        def showMessage(self, *args):
            shown.append(args)

    win.tray = Tray()
    win.hide()
    win.periodic_check()
    assert pump(app, lambda: len(store.checks()) == 1)
    assert shown == []


# ---------- ключи командной строки ----------
def test_main_tray_starts_hidden(app, monkeypatch):
    from zapretgui import app as app_mod
    events = []

    class FakeWin:
        def __init__(self):
            self.tray = object()
            self._to_tray = False
            self._tray_tip_shown = False

        def show(self):
            events.append("show")

        def hide(self):
            events.append("hide")

    monkeypatch.setattr(QtWidgets.QApplication, "exec", lambda self: 0)
    monkeypatch.setattr(app_mod.QtWidgets, "QApplication", lambda argv: app)
    monkeypatch.setattr(app_mod, "MainWindow", FakeWin)
    assert app_mod.main(["prog", "--multi", "--tray"]) == 0
    assert events == ["hide"]


def test_main_tray_falls_back_to_window_without_tray(app, monkeypatch):
    from zapretgui import app as app_mod
    events = []

    class FakeWin:
        def __init__(self):
            self.tray = None
            self._to_tray = False
            self._tray_tip_shown = False

        def show(self):
            events.append("show")

        def hide(self):
            events.append("hide")

    monkeypatch.setattr(QtWidgets.QApplication, "exec", lambda self: 0)
    monkeypatch.setattr(app_mod.QtWidgets, "QApplication", lambda argv: app)
    monkeypatch.setattr(app_mod, "MainWindow", FakeWin)
    assert app_mod.main(["prog", "--multi", "--tray"]) == 0
    assert events == ["show"]

# ---------- автозапуск в niri: spawn-at-startup ----------
NIRI_MAIN = 'include "./cfg/autostart.kdl"\ninclude "./cfg/misc.kdl"\n'
NIRI_AUTO = ('// ── Startup Applications ──\n'
             'spawn-at-startup "noctalia"\n'
             'spawn-at-startup "discord"\n')


def make_niri(tmp_path, monkeypatch):
    """Имитация ~/.config с include-конфигом niri, как на живой системе."""
    cfg = tmp_path / "config"
    niri = cfg / "niri"
    (niri / "cfg").mkdir(parents=True)
    (niri / "config.kdl").write_text(NIRI_MAIN, encoding="utf-8")
    target = niri / "cfg" / "autostart.kdl"
    target.write_text(NIRI_AUTO, encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    monkeypatch.setattr(store, "_niri_validate", lambda path: (True, "ok"))
    return target


def test_niri_target_is_the_autostart_include(tmp_path, monkeypatch):
    target = make_niri(tmp_path, monkeypatch)
    assert store.niri_autostart_file() == str(target)
    assert store.niri_config_path() == str(tmp_path / "config" / "niri" / "config.kdl")


def test_niri_enable_writes_spawn_block(tmp_path, monkeypatch):
    target = make_niri(tmp_path, monkeypatch)
    assert store.autostart_enabled() is False
    assert store.set_autostart(True) is True
    text = target.read_text(encoding="utf-8")
    # чужие строки не тронуты
    assert 'spawn-at-startup "noctalia"' in text
    assert 'spawn-at-startup "discord"' in text
    # наша строка одна и с --tray
    assert text.count("main.py") == 1
    assert "--tray" in text
    assert text.count(store.NIRI_BEGIN) == 1
    assert text.count(store.NIRI_END) == 1
    assert store.autostart_enabled() is True
    assert store.autostart_location() == str(target)
    assert oct(os.stat(str(target)).st_mode & 0o777) == "0o644"
    assert list(target.parent.glob("autostart.kdl.bak-zapret2-*"))


def test_niri_disable_restores_file(tmp_path, monkeypatch):
    target = make_niri(tmp_path, monkeypatch)
    store.set_autostart(True)
    assert store.set_autostart(False) is False
    assert target.read_text(encoding="utf-8") == NIRI_AUTO
    assert store.autostart_enabled() is False
    assert not os.path.exists(store.autostart_path())


def test_niri_restores_file_ending_with_blank_line(tmp_path, monkeypatch):
    """На живой системе autostart.kdl кончается пустой строкой."""
    target = make_niri(tmp_path, monkeypatch)
    target.write_text(NIRI_AUTO + "\n", encoding="utf-8")
    before = target.read_text(encoding="utf-8")
    store.set_autostart(True)
    assert store.autostart_enabled() is True
    store.set_autostart(False)
    assert target.read_text(encoding="utf-8") == before


def test_niri_enable_twice_is_idempotent(tmp_path, monkeypatch):
    target = make_niri(tmp_path, monkeypatch)
    store.set_autostart(True)
    store.set_autostart(True)
    text = target.read_text(encoding="utf-8")
    assert text.count("main.py") == 1
    assert text.count(store.NIRI_BEGIN) == 1


def test_niri_enable_drops_stale_desktop_file(tmp_path, monkeypatch):
    target = make_niri(tmp_path, monkeypatch)
    desktop = store.autostart_path()
    os.makedirs(os.path.dirname(desktop), exist_ok=True)
    open(desktop, "w", encoding="utf-8").write("[Desktop Entry]\n")
    store.set_autostart(True)
    assert not os.path.exists(desktop)
    assert "main.py" in target.read_text(encoding="utf-8")


def test_niri_broken_config_is_not_written(tmp_path, monkeypatch):
    target = make_niri(tmp_path, monkeypatch)
    monkeypatch.setattr(store, "_niri_validate",
                        lambda path: (False, "unexpected token"))
    with pytest.raises(OSError) as err:
        store.set_autostart(True)
    assert "niri" in str(err.value)
    assert target.read_text(encoding="utf-8") == NIRI_AUTO
    assert not list(target.parent.glob(".zapret2-niri-*"))
    assert store.autostart_enabled() is False


def test_without_niri_falls_back_to_desktop_file(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "empty"))
    assert store.niri_autostart_file() is None
    assert store.set_autostart(True) is True
    assert os.path.exists(store.autostart_path())
    assert store.autostart_location() == store.autostart_path()
