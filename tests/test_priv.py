"""Сверка версий панели и установленного хелпера (без root)."""
import importlib.machinery
import importlib.util
import json
import os
import types

from zapretgui import priv

HELPER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "zapretctl")


def load_helper():
    spec = importlib.util.spec_from_loader(
        "zapretctl_v", importlib.machinery.SourceFileLoader("zapretctl_v", HELPER))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


Z = load_helper()


def test_panel_and_helper_versions_match():
    assert isinstance(Z.VERSION, int) and Z.VERSION >= 5
    assert priv.REQUIRED_VERSION == Z.VERSION


def test_helper_answers_version_without_root():
    seen = {}

    def fake_emit(obj):
        seen.update(obj)

    old = Z.emit
    Z.emit = fake_emit
    try:
        Z.cmd_version()
    finally:
        Z.emit = old
    assert seen["ok"] is True
    assert seen["version"] == Z.VERSION
    assert seen["path"].endswith("zapretctl")


def test_installed_version_parses_last_line(monkeypatch, tmp_path):
    hp = tmp_path / "zapretctl"
    hp.write_text("#!/bin/sh\n", encoding="utf-8")
    hp.chmod(0o755)
    monkeypatch.setattr(priv, "INSTALLED", str(hp))
    answered = types.SimpleNamespace(
        stdout='шум\n{"ok": true, "version": %d}\n' % priv.REQUIRED_VERSION,
        returncode=0)

    def fake_run(argv, **kw):
        assert argv[-1] == "version"
        assert "sudo" not in argv
        return answered

    monkeypatch.setattr(priv.subprocess, "run", fake_run)
    assert priv.installed_version() == priv.REQUIRED_VERSION


def test_needs_update_for_old_helper(monkeypatch, tmp_path):
    hp = tmp_path / "zapretctl"
    hp.write_text("#!/bin/sh\n", encoding="utf-8")
    hp.chmod(0o755)
    monkeypatch.setattr(priv, "INSTALLED", str(hp))
    monkeypatch.setattr(priv, "installed_version", lambda: priv.REQUIRED_VERSION - 1)
    assert priv.needs_update() is True
    monkeypatch.setattr(priv, "installed_version", lambda: priv.REQUIRED_VERSION)
    assert priv.needs_update() is False
    monkeypatch.setattr(priv, "installed_version", lambda: None)
    assert priv.needs_update() is True


def test_needs_update_false_when_not_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(priv, "INSTALLED", str(tmp_path / "нет-такого"))
    assert priv.needs_update() is False
