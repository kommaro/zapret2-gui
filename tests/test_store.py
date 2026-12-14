"""Тесты истории панели (обычные файлы в каталоге состояния)."""
import json
import os

import pytest

from zapretgui import store


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("ZAPRET2_GUI_STATE", str(tmp_path))
    return tmp_path


def test_base_dir_env(tmp_path):
    assert store.base_dir() == str(tmp_path)
    assert store.path("finds") == str(tmp_path / "finds.json")


def test_save_load_roundtrip(tmp_path):
    store.save("probe", {"a": 1})
    assert store.load("probe", {}) == {"a": 1}
    p = tmp_path / "probe.json"
    assert p.is_file()
    assert oct(p.stat().st_mode & 0o777) == "0o600"


def test_broken_json_gives_default(tmp_path):
    (tmp_path / "finds.json").write_text("{не json", encoding="utf-8")
    assert store.load("finds", []) == []
    assert store.finds() == []


def test_wrong_type_gives_default(tmp_path):
    (tmp_path / "finds.json").write_text('{"a": 1}', encoding="utf-8")
    assert store.load("finds", []) == []


def test_add_find_and_cap():
    for i in range(store.LIMIT_FINDS + 5):
        store.add_find("host%d.example" % i, True, strategy=i)
    items = store.finds()
    assert len(items) == store.LIMIT_FINDS
    assert items[0]["host"] == "host5.example"
    assert items[-1]["host"] == "host%d.example" % (store.LIMIT_FINDS + 4)
    assert items[-1]["strategy"] == store.LIMIT_FINDS + 4
    assert isinstance(items[-1]["ts"], int)


def test_add_find_failure_fields():
    store.add_find("bad.example", False, error="нет подходящей стратегии")
    rec = store.finds()[-1]
    assert rec["ok"] is False
    assert rec["error"] == "нет подходящей стратегии"


def test_clear_finds():
    store.add_find("x.example", True)
    store.clear_finds()
    assert store.finds() == []


def test_checks_filter_and_summary():
    store.add_check("a.example", "200", True, ms=100)
    store.add_check("b.example", "000", False, ms=0, source="check-all")
    store.add_check("b.example", "302", True, ms=50)
    assert len(store.checks()) == 3
    assert len(store.checks("b.example")) == 2
    s = store.checks_summary(24)
    assert s["total"] == 3
    assert s["bad"] == 1
    assert s["bad_hosts"] == ["b.example"]


def test_checks_summary_skips_old(monkeypatch):
    store.add_check("old.example", "000", False)
    items = store.load("checks", [])
    for x in items:
        x["ts"] -= 48 * 3600
    store.save("checks", items)
    s = store.checks_summary(24)
    assert s["total"] == 0


def test_pins_snapshot_and_diff():
    store.set_pins_snapshot([{"host": "a.example", "n": 5, "fn": "multisplit",
                              "raw": "multisplit:pos=midsld:strategy=5"}])
    diff = store.pins_diff([{"host": "a.example", "n": 5, "fn": "multisplit",
                             "raw": "multisplit:pos=midsld:strategy=5"}])
    assert diff == {"added": [], "removed": [], "changed": []}
    diff = store.pins_diff([
        {"host": "a.example", "n": 6, "fn": "fake", "raw": "fake:strategy=6"},
        {"host": "b.example", "n": 7, "fn": "tcpseg", "raw": "tcpseg:strategy=7"}])
    assert [p["host"] for p in diff["added"]] == ["b.example"]
    assert [p["host"] for p in diff["changed"]] == ["a.example"]
    assert store.pins_snapshot()[0]["host"] == "a.example"


def test_pins_diff_removed():
    store.set_pins_snapshot([{"host": "gone.example", "n": 1, "raw": "x"}])
    diff = store.pins_diff([])
    assert [p["host"] for p in diff["removed"]] == ["gone.example"]


def test_save_is_atomic_no_tmp_left(tmp_path):
    store.save("x", [1, 2, 3])
    leftovers = [n for n in os.listdir(tmp_path) if n.endswith(".tmp")]
    assert leftovers == []
    assert json.loads((tmp_path / "x.json").read_text(encoding="utf-8")) == [1, 2, 3]
