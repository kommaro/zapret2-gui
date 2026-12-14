"""Тесты вкладки «Автоподбор» без дисплея: подбор обхода, закрепления, прогресс."""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from zapretgui import page_autotune as pa  # noqa: E402
from zapretgui import priv  # noqa: E402

CALLS = []
PINS = [{"host": "rutracker.org", "n": 3, "fn": "multidisorder", "raw": "multidisorder:pos=1"}]


def fake_call(cmd, *args, **kwargs):
    CALLS.append((cmd,) + args)
    if cmd == "autotune-state":
        return {"ok": True, "enabled": False, "circular_in_config": True,
                "ladder": [{"n": 1, "fn": "multisplit", "raw": "multisplit:pos=midsld"}]}
    if cmd == "pins":
        return {"ok": True, "pins": list(PINS), "count": len(PINS), "has_block": bool(PINS)}
    if cmd == "probe":
        return {"ok": True, "host": "rutracker.org", "url": "https://rutracker.org/",
                "code": "200", "ms": 12, "works": True}
    return {"ok": True}


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    yield application


@pytest.fixture
def win(app, monkeypatch, tmp_path):
    # история и настройки окна не должны трогать настоящий профиль пользователя
    monkeypatch.setenv("ZAPRET2_GUI_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(pa, "STOP_FILE", str(tmp_path / "stop"))
    monkeypatch.setattr(priv, "call", fake_call)
    monkeypatch.setattr(priv, "needs_update", lambda: False)
    from zapretgui.app import MainWindow
    w = MainWindow()
    w.fail = lambda e: CALLS.append(("fail", str(e)[:200]))
    w.info = lambda t: CALLS.append(("info", str(t)[:200]))
    w.set_status = lambda *a, **k: CALLS.append(("status", " ".join(str(x) for x in a)))
    pump(app, lambda: w.tabs.count() == 8)
    yield w
    w.close()


def pump(app, pred, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return pred()


def page(win):
    for i in range(win.tabs.count()):
        if isinstance(win.tabs.widget(i), pa.AutotunePage):
            return win.tabs.widget(i)
    raise AssertionError("вкладка автоподбора не найдена")


def test_widgets_present(win):
    p = page(win)
    pump(win.app if hasattr(win, "app") else QtWidgets.QApplication.instance(),
         lambda: p.pin_table.rowCount() == 1)
    assert p.ed_site.isEnabled()
    assert p.b_find.text() == "Подобрать обход"
    assert p.b_probe.text() == "Проверить сайт"
    assert p.res_table.columnCount() == 4
    assert p.pin_table.columnCount() == 3
    assert p.pin_table.rowCount() == 1
    assert p.pin_table.item(0, 0).text() == "rutracker.org"
    assert "№3" in p.pin_table.item(0, 1).text()
    assert p.b_unpin.isEnabled()


def test_fill_results(win):
    p = page(win)
    p._fill_results([
        {"n": 1, "fn": "fake", "codes": ["200", "204"], "verdict": "подошло",
         "raw": "fake:blob=x"},
        {"n": 2, "fn": "tcpseg", "codes": [], "verdict": "не подошло"},
    ])
    assert p.res_table.rowCount() == 2
    assert p.res_table.item(0, 2).text() == "200 204"
    assert p.res_table.item(1, 2).text() == "-"
    assert p.res_table.item(0, 3).text() == "подошло"
    assert p.res_table.item(0, 0).toolTip() == "fake:blob=x"
    assert p.res_table.item(1, 0).toolTip() == ""


def test_poll_progress(win, tmp_path, monkeypatch):
    p = page(win)
    path = tmp_path / "progress.json"
    monkeypatch.setattr(pa, "PROGRESS", str(path))
    path.write_text(json.dumps({"active": True, "stage": "проверяю", "i": 2,
                                "total": 5, "strategy": 7}), encoding="utf-8")
    p._poll()
    assert "2 из 5" in p.progress.text()
    assert "№7" in p.progress.text()
    path.write_text(json.dumps({"active": False, "error": "сервис не поднялся"}),
                    encoding="utf-8")
    p._poll()
    assert "остановлен" in p.progress.text()
    assert "сервис не поднялся" in p.progress.text()


def test_poll_tolerates_missing_file(win, tmp_path, monkeypatch):
    p = page(win)
    monkeypatch.setattr(pa, "PROGRESS", str(tmp_path / "нет.json"))
    p._poll()  # не должен падать
    monkeypatch.setattr(pa, "PROGRESS", str(tmp_path / "bad.json"))
    (tmp_path / "bad.json").write_text("{не json", encoding="utf-8")
    p._poll()


def test_probe_shows_code(win, app):
    p = page(win)
    p.ed_site.setText("rutracker.org")
    p.probe()
    assert pump(app, lambda: "код 200" in p.progress.text()), p.progress.text()
    assert ("probe", "rutracker.org") in CALLS


def test_probe_rejects_empty(win, app):
    p = page(win)
    p.ed_site.setText("  ")
    finished = []
    p.bg = lambda fn, done, text="": finished.append((fn, done))
    p.probe()
    assert not finished, "пустой адрес не должен запускать проверку"
    assert any(c[0] == "fail" for c in CALLS)


def test_find_success(win, app, monkeypatch):
    p = page(win)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes))
    win.root_call = lambda cmd, *a, **k: {
        "ok": True, "host": "rutracker.org", "check": "200", "elapsed": 95,
        "winner": {"n": 4, "fn": "fake+multidisorder"},
        "results": [{"n": 4, "fn": "fake+multidisorder", "codes": ["200", "200"],
                     "verdict": "подошло", "raw": "r"}],
        "report": "отчёт"}
    p.ed_site.setText("rutracker.org")
    p.find()
    assert pump(app, lambda: p.res_table.rowCount() == 1), p.progress.text()
    assert "Готово" in p.progress.text()
    assert "стратегия 4" in p.progress.text()
    assert not p.timer.isActive()
    assert any(c[0] == "info" and "отчёт" in c[1] for c in CALLS)


def test_find_failure_keeps_revert(win, app, monkeypatch):
    p = page(win)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes))
    win.root_call = lambda cmd, *a, **k: {
        "ok": False, "error": "ни одна из 10 стратегий не подошла к x.test. Конфиг возвращён как был.",
        "results": [{"n": 1, "fn": "fake", "codes": ["000"], "verdict": "не подошло"}]}
    p.ed_site.setText("x.test")
    p.find()
    assert pump(app, lambda: p.res_table.rowCount() == 1), p.progress.text()
    assert "Не получилось" in p.progress.text()
    assert "возвращён" in p.progress.text()
    assert not p.timer.isActive()


def test_find_needs_confirmation(win, app, monkeypatch):
    p = page(win)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.No))
    p.ed_site.setText("rutracker.org")
    p.find()
    app.processEvents()
    assert p.res_table.rowCount() == 0
    assert not p.timer.isActive()


def test_unpin_removes_row(win, app, monkeypatch):
    p = page(win)
    pump(app, lambda: p.pin_table.rowCount() == 1)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes))
    seen = []
    win.root_call = lambda cmd, *a, **k: seen.append((cmd,) + a) or {"ok": True}
    p.pin_table.selectRow(0)
    saved = list(PINS)
    PINS.clear()
    try:
        p.unpin()
        assert pump(app, lambda: p.pin_table.rowCount() == 0)
        assert ("unpin", "rutracker.org") in seen
        assert not p.b_unpin.isEnabled()
    finally:
        PINS[:] = saved

def test_stale_helper_disables_find(app, monkeypatch):
    """Старый установленный хелпер: кнопки подбора выключены, список пуст, подсказка есть."""
    monkeypatch.setattr(priv, "call", fake_call)
    monkeypatch.setattr(priv, "needs_update", lambda: True)
    CALLS.clear()
    from zapretgui.app import MainWindow
    w = MainWindow()
    w.fail = lambda e: CALLS.append(("fail", str(e)[:200]))
    w.set_status = lambda *a, **k: CALLS.append(("status", " ".join(str(x) for x in a)))
    pump(app, lambda: w.tabs.count() == 8)
    p = page(w)
    assert not p.b_find.isEnabled()
    assert not p.b_probe.isEnabled()
    assert not p.b_unpin.isEnabled()
    assert not p.b_pins_refresh.isEnabled()
    assert not p.b_pins_check.isEnabled()
    assert not p.b_stop.isEnabled()
    assert p.b_why.isEnabled()
    assert p.pin_table.rowCount() == 0

    assert ("pins",) not in CALLS  # к старому хелперу даже не обращаемся
    p.find()  # не должно ни упасть, ни спросить пароль
    w.close()


def test_ladder_marks_untagged_rows(win, app, monkeypatch):
    p = page(win)
    assert p.table.columnCount() == 4
    assert pump(app, lambda: p.table.rowCount() == 1)
    assert p.table.item(0, 3).text() == "не выполняется"
    assert "strategy" in p.table.item(0, 3).toolTip()

    def tagged(cmd, *args, **kwargs):
        if cmd == "autotune-state":
            return {"ok": True, "enabled": True, "circular_in_config": True,
                    "ladder": [{"n": 2, "fn": "fake",
                                "raw": "--lua-desync=fake:strategy=2"}]}
        return fake_call(cmd, *args, **kwargs)

    monkeypatch.setattr(priv, "call", tagged)
    p.refresh()
    assert pump(app, lambda: p.table.item(0, 3) is not None
                and p.table.item(0, 3).text() == "да")


def test_check_pins_fills_table_and_history(win, app):
    from zapretgui import store
    p = page(win)
    assert pump(app, lambda: p.pin_table.rowCount() == 1)
    p.check_pins()
    assert pump(app, lambda: p.pin_check.rowCount() == 1), p.progress.text()
    assert p.pin_check.item(0, 0).text() == "rutracker.org"
    assert p.pin_check.item(0, 3).text() == "открывается"
    assert any(c.get("host") == "rutracker.org" for c in store.checks())


def test_check_pins_reports_bad_site(win, app, monkeypatch):
    def bad(cmd, *args, **kwargs):
        if cmd == "probe":
            return {"ok": True, "host": "rutracker.org", "code": "000", "ms": 900,
                    "works": False}
        return fake_call(cmd, *args, **kwargs)

    monkeypatch.setattr(priv, "call", bad)
    p = page(win)
    assert pump(app, lambda: p.pin_table.rowCount() == 1)
    p.check_pins()
    assert pump(app, lambda: p.pin_check.rowCount() == 1)
    assert p.pin_check.item(0, 3).text() == "НЕ открывается"
    assert "rutracker.org" in p.progress.text()


def test_check_pins_without_pins_complains(win, app, monkeypatch):
    monkeypatch.setattr(priv, "call", lambda cmd, *a, **k: {
        "ok": True, "pins": [], "count": 0, "has_block": False})
    p = page(win)
    p.refresh_pins()
    assert pump(app, lambda: p.pin_table.rowCount() == 0)
    CALLS.clear()
    p.check_pins()
    assert any(c[0] == "fail" for c in CALLS)


def test_stop_find_creates_stop_file(win, app, tmp_path):
    p = page(win)
    assert not p.b_stop.isEnabled()
    p.b_stop.setEnabled(True)
    p.stop_find()
    assert (tmp_path / "stop").exists()
    assert not p.b_stop.isEnabled()
    assert "останавливаю" in p.progress.text()


def test_history_table_roundtrip(win, app, monkeypatch):
    from zapretgui import store
    store.clear_finds()
    store.add_find("rutracker.org", True, strategy=3, fn="multidisorder", elapsed=42)
    store.add_find("example.org", False, error="ни одна стратегия не подошла")
    p = page(win)
    p.refresh_history()
    assert p.hist_table.rowCount() == 2
    assert p.hist_table.item(0, 1).text() == "example.org"
    assert p.hist_table.item(0, 2).text() == "не подошло"
    assert p.hist_table.item(1, 1).text() == "rutracker.org"
    assert p.hist_table.item(1, 2).text() == "подошло"
    assert p.hist_table.item(1, 3).text() == "3"

    p.hist_table.selectRow(1)
    p.use_history()
    assert p.ed_site.text() == "rutracker.org"

    monkeypatch.setattr(
        QtWidgets.QMessageBox, "question",
        lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes)
    p.clear_history()
    assert p.hist_table.item(0, 0).text() == "пока пусто"
    assert store.finds() == []


def test_why_uses_netdiag(win, app, monkeypatch):
    p = page(win)
    p.ed_site.setText("https://rutracker.org/forum")
    seen = {}

    def diagnose(host, **kwargs):
        seen["host"] = host
        return {"ok": False, "host": host, "stage": "tls", "reason": "TLS оборвали",
                "advice": "похоже на DPI", "code": "000"}

    monkeypatch.setattr(pa.netdiag, "diagnose", diagnose)
    monkeypatch.setattr(pa.netdiag, "report_text", lambda res: "ОТЧЁТ: " + res["reason"])
    CALLS.clear()
    p.why()
    assert pump(app, lambda: any(c[0] == "info" for c in CALLS))
    assert seen["host"] == "rutracker.org"
    assert "ОТЧЁТ" in [c[1] for c in CALLS if c[0] == "info"][0]


def test_pins_change_notice(win, app):
    p = page(win)
    assert pump(app, lambda: p.pin_table.rowCount() == 1)

    saved = list(PINS)
    try:
        PINS.append({"host": "new.example", "n": 7, "fn": "tcpseg",
                     "raw": "--filter-tcp=443 --filter-l7=tls --new"})
        p.refresh_pins()
        assert pump(app, lambda: p.pin_table.rowCount() == 2)
        assert any(c[0] == "status" and "new.example" in c[1]
                   for c in CALLS if len(c) > 1)
    finally:
        PINS[:] = saved
