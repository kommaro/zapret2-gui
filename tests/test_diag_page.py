"""Вкладка «Диагностика»: выбор сайтов, Steam, свои сайты, запоминание выбора."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from zapretgui import page_diag as pd  # noqa: E402
from zapretgui import presets  # noqa: E402

CONFIG_TARGETS = [{"name": "youtube", "host": "www.youtube.com", "port": "443",
                   "klass": "required"}]
CODES = {"www.youtube.com": "200", "store.steampowered.com": "000", "steamcommunity.com": "301"}


def pump(app, pred, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return pred()


def fake_curl(host, port, timeout=10):
    return CODES.get(host, "200")


class FakeWin(QtWidgets.QWidget):
    def __init__(self, ini):
        super().__init__()
        self.settings = QtCore.QSettings(str(ini), QtCore.QSettings.Format.IniFormat)
        self.messages = []

    def set_status(self, text, ms=8000):
        self.messages.append(text)

    def busy(self, text):
        self.messages.append("занято: " + text)

    def unbusy(self):
        pass

    def fail(self, err):
        self.messages.append("fail:%s" % err)


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    yield application


@pytest.fixture
def win(app, monkeypatch, tmp_path):
    monkeypatch.setattr(pd.config_model, "read_targets", lambda path=None: list(CONFIG_TARGETS))
    monkeypatch.setattr(pd, "curl_code", fake_curl)
    w = FakeWin(tmp_path / "settings.ini")
    w.show()
    yield w
    w.deleteLater()


def make_page(app, win):
    page = pd.DiagPage(win)
    page.show()
    return page


def test_default_selection_is_config_targets(app, win):
    page = make_page(app, win)
    assert pump(app, lambda: page.table.rowCount() == 1)
    items = [page.listw.item(i).text() for i in range(page.listw.count())]
    assert any("youtube" in x for x in items)
    assert any("steampowered" in x for x in items)
    checked = [page.listw.item(i) for i in range(page.listw.count())
               if page.listw.item(i).checkState() == QtCore.Qt.CheckState.Checked]
    assert len(checked) == 1
    assert "ок" in page.table.item(0, 4).text()
    assert page.kernel.toPlainText().strip() != ""
    page.deleteLater()


def test_steam_preset_can_be_added(app, win):
    page = make_page(app, win)
    assert pump(app, lambda: page.table.rowCount() == 1)
    page.check_steam()
    assert len(page.selected_targets()) == 1 + len(presets.STEAM_TARGETS)
    page.run()
    assert pump(app, lambda: page.table.rowCount() == 1 + len(presets.STEAM_TARGETS))
    page.deleteLater()


def test_selection_survives_restart(app, win):
    page = make_page(app, win)
    assert pump(app, lambda: page.table.rowCount() == 1)
    page.check_none()
    assert page.selected_targets() == []
    page2 = make_page(app, win)
    assert page2.selected_targets() == []
    assert any("не выбрано" in m for m in win.messages)
    page.deleteLater()
    page2.deleteLater()


def test_instagram_can_be_unchecked(app, monkeypatch, tmp_path):
    targets = list(CONFIG_TARGETS) + [{"name": "instagram", "host": "www.instagram.com",
                                       "port": "443", "klass": "info"}]
    monkeypatch.setattr(pd.config_model, "read_targets", lambda path=None: list(targets))
    monkeypatch.setattr(pd, "curl_code", fake_curl)
    w = FakeWin(tmp_path / "two.ini")
    w.show()
    page = make_page(app, w)
    assert pump(app, lambda: page.table.rowCount() == 2)
    for i in range(page.listw.count()):
        item = page.listw.item(i)
        if "instagram" in item.text():
            item.setCheckState(QtCore.Qt.CheckState.Unchecked)
    assert [t["name"] for t in page.selected_targets()] == ["youtube"]
    w.deleteLater()
    page.deleteLater()


def test_add_and_delete_custom_site(app, win):
    page = make_page(app, win)
    assert pump(app, lambda: page.table.rowCount() == 1)
    page.new_host.setText("https://example.com:8443/some/path?q=1")
    page.add_custom()
    assert page.new_host.text() == ""
    assert any(t["host"] == "example.com" and t["port"] == "8443" for t in page.selected_targets())
    page.delete_custom()
    assert not any(t["origin"] == "user" for t in page._targets)
    assert any("удалено" in m for m in win.messages)
    page.deleteLater()


def test_bad_custom_site_is_rejected(app, win):
    page = make_page(app, win)
    page.new_host.setText("не сайт")
    page.add_custom()
    assert any("введите адрес" in m for m in win.messages)
    page.deleteLater()


def test_split_host_port():
    assert pd.split_host_port("store.steampowered.com") == ("store.steampowered.com", "443")
    assert pd.split_host_port("https://Example.COM/x") == ("example.com", "443")
    assert pd.split_host_port("example.com:8443") == ("example.com", "8443")
    assert pd.split_host_port("1.1.1.1") == ("1.1.1.1", "443")
    assert pd.split_host_port("example.com:0") is None
    assert pd.split_host_port("не сайт") is None
    assert pd.split_host_port("") is None


def test_verdict_rules():
    assert pd.verdict_ok({"klass": "required"}, "200") is True
    assert pd.verdict_ok({"klass": "required"}, "301") is True
    assert pd.verdict_ok({"klass": "required"}, "404") is False
    assert pd.verdict_ok({"klass": "info"}, "404") is True
    assert pd.verdict_ok({"klass": "info"}, "000") is False
    assert pd.verdict_ok({"klass": "baseline"}, "503") is True


# --- проверка видео -------------------------------------------------------

GOOGLEVIDEO = "https://rr2---sn-385ou-8v1l.googlevideo.com/videoplayback?expire=1"
CUT = 2097136                      # столько отдаёт сервер видео, дальше обрыв


def fake_video_url(video_id=pd.VIDEO_ID, timeout=45):
    return GOOGLEVIDEO


def fake_probe(url, want=pd.VIDEO_WANT, timeout=45):
    if "googlevideo" in url:
        return {"bytes": CUT, "code": "206", "seconds": 9.05, "speed": 231783.0,
                "rc": 56, "err": "curl: (56) OpenSSL SSL_read: error:0A000126"}
    return {"bytes": 5000000, "code": "200", "seconds": 0.5,
            "speed": 10000000.0, "rc": 0, "err": ""}


def test_video_verdict_rules():
    ok = {"want": pd.VIDEO_WANT, "probe": {"bytes": pd.VIDEO_WANT}}
    cut = {"want": pd.VIDEO_WANT, "probe": {"bytes": CUT}}
    silent = {"want": pd.VIDEO_WANT, "probe": {"bytes": 0}}
    broken = {"want": pd.VIDEO_WANT, "error": "нет yt-dlp", "probe": None}
    assert pd.video_level(ok) == "ok"
    assert pd.video_level(cut) == "bad"
    assert pd.video_level(silent) == "fail"
    assert pd.video_level(broken) == "none"


def test_human_size_and_url_host():
    assert pd.human_size(900) == "900 байт"
    assert pd.human_size(2097136) == "2.0 МБ"
    assert pd.human_size(pd.VIDEO_WANT) == "3.0 МБ"
    assert pd.url_host(GOOGLEVIDEO) == "rr2---sn-385ou-8v1l.googlevideo.com"
    assert pd.url_host("") == ""


def test_range_probe_asks_for_range(monkeypatch):
    seen = {}

    class Done:
        returncode = 0
        stdout = "206 2097136 9.05 231783\n"
        stderr = ""

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return Done()

    monkeypatch.setattr(pd.subprocess, "run", fake_run)
    out = pd.range_probe("https://example.com/v", want=pd.VIDEO_WANT)
    assert "Range: bytes=0-%d" % (pd.VIDEO_WANT - 1) in seen["cmd"]
    assert out["code"] == "206"
    assert out["bytes"] == 2097136
    assert out["seconds"] == 9.05
    assert out["rc"] == 0


def test_video_report_without_ytdlp(monkeypatch):
    monkeypatch.setattr(pd, "find_ytdlp", lambda: None)
    monkeypatch.setattr(pd, "range_probe", fake_probe)
    res = pd.video_report()
    assert res["probe"] is None
    assert "yt-dlp" in res["error"]
    assert pd.video_level(res) == "none"
    text = "\n".join(pd.format_video_report(res))
    assert "pacman -S --needed yt-dlp" in text
    assert "линия в порядке" in text


def test_video_report_matches_throttling(monkeypatch):
    monkeypatch.setattr(pd, "video_url", fake_video_url)
    monkeypatch.setattr(pd, "range_probe", fake_probe)
    res = pd.video_report()
    text = "\n".join(pd.format_video_report(res))
    assert "rr2---sn-385ou-8v1l.googlevideo.com" in text
    assert "2.0 МБ из 3.0 МБ" in text
    assert "Вердикт: обрыв на 2.0 МБ" in text
    assert "провайдер" in text
    assert "3 с видео" in text


def test_check_video_button_reports_verdict(app, win, monkeypatch):
    monkeypatch.setattr(pd, "video_url", fake_video_url)
    monkeypatch.setattr(pd, "range_probe", fake_probe)
    page = make_page(app, win)
    page.check_video()
    assert pump(app, lambda: "Вердикт" in page.video.toPlainText())
    assert any(m.startswith("Вердикт: обрыв на 2.0 МБ") for m in win.messages)
    assert "## Проверка видео" in page.report_text()
    page.deleteLater()
