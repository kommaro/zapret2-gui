"""Готовый набор Steam и команда hostlist-set: данные и запись файла."""
import importlib.machinery
import importlib.util
import io
import json
import os
import re

import pytest

from zapretgui import presets

HELPER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "zapretctl")
DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9.*_-]*\.[a-z0-9._-]+$")


def load_helper():
    spec = importlib.util.spec_from_loader(
        "zapretctl_hs", importlib.machinery.SourceFileLoader("zapretctl_hs", HELPER))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_steam_hosts_are_plain_domains():
    assert len(presets.STEAM_HOSTS) >= 8
    for host in presets.STEAM_HOSTS:
        assert host == host.lower()
        assert not host.startswith("#")
        assert DOMAIN_RE.match(host), host
    assert len(set(presets.STEAM_HOSTS)) == len(presets.STEAM_HOSTS)


def test_all_ready_lists_are_valid_domains():
    """Каждый готовый список годится для hostlist-set: строчные домены без дублей."""
    assert set(presets.HOSTLISTS) == {"steam.txt", "discord.txt", "youtube.txt",
                                      "dawn-of-war.txt"}
    for fname, (title, hosts) in presets.HOSTLISTS.items():
        assert fname.endswith(".txt") and "/" not in fname
        assert title and len(hosts) >= 8, fname
        for host in hosts:
            assert host == host.lower(), host
            assert DOMAIN_RE.match(host), (fname, host)
        assert len(set(hosts)) == len(hosts), fname


def test_preset_lists_cover_their_sites():
    assert "discord.com" in presets.DISCORD_HOSTS
    assert "gateway.discord.gg" in presets.DISCORD_HOSTS
    assert "youtube.com" in presets.YOUTUBE_HOSTS
    assert "googlevideo.com" in presets.YOUTUBE_HOSTS
    assert "dawnofwar.com" in presets.DAWN_OF_WAR_HOSTS
    assert "store.steampowered.com" in presets.DAWN_OF_WAR_HOSTS


def test_steam_targets_match_known_hosts():
    assert len(presets.STEAM_TARGETS) >= 4
    names = set()
    for t in presets.STEAM_TARGETS:
        assert set(t) >= {"name", "host", "port", "klass"}
        assert t["host"] in presets.STEAM_HOSTS
        assert t["port"] == "443"
        assert t["klass"] in ("info", "required", "baseline")
        assert t["name"] not in names
        names.add(t["name"])


@pytest.fixture
def helper(monkeypatch, tmp_path):
    z = load_helper()
    monkeypatch.setattr(z, "BASE", str(tmp_path))
    monkeypatch.setattr(z, "need_root", lambda: None)
    return z, tmp_path


def run_set(z, text, capsys, name="steam.txt"):
    z.sys.stdin = io.StringIO(text)
    try:
        z.cmd_hostlist_set(name)
        code = 0
    except SystemExit as e:
        code = e.code
    out = capsys.readouterr().out.strip().splitlines()[-1]
    return json.loads(out), code


def test_set_creates_file_dedupes_and_lowercases(helper, capsys):
    z, tmp_path = helper
    res, code = run_set(z, "Example.COM\n\n# комментарий\ncdn.example.com\nexample.com\n", capsys)
    assert code == 0 and res["ok"] is True
    assert res["name"] == "steam.txt"
    assert res["count"] == 2 and res["before"] == 0
    path = tmp_path / "hostlists" / "steam.txt"
    assert path.read_text(encoding="utf-8") == "example.com\ncdn.example.com\n"


def test_set_backs_up_existing_file(helper, capsys):
    z, tmp_path = helper
    path = tmp_path / "hostlists" / "steam.txt"
    path.parent.mkdir(parents=True)
    path.write_text("old.example.com\n", encoding="utf-8")
    res, code = run_set(z, "new.example.com\n", capsys)
    assert code == 0 and res["before"] == 1 and res["count"] == 1
    assert path.read_text(encoding="utf-8") == "new.example.com\n"
    backups = list(path.parent.glob("steam.txt.gui-*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "old.example.com\n"


def test_set_rejects_not_a_domain(helper, capsys):
    z, _ = helper
    res, code = run_set(z, "https://example.com/\n", capsys)
    assert code == 1 and res["ok"] is False
    assert "не домен" in res["error"]


def test_set_rejects_empty_list(helper, capsys):
    z, _ = helper
    res, code = run_set(z, "  \n\n", capsys)
    assert code == 1 and res["ok"] is False
    assert "нет ни одного домена" in res["error"]
