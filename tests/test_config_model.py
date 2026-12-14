"""Тесты модели конфига. Запуск: python3 -m unittest discover -s tests -v"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

PROJECT_CFG = os.path.join(ROOT, "..", "zapret-autopilot", "tb", "config")
if os.path.isfile(PROJECT_CFG):
    os.environ.setdefault("ZAPRET_GUI_CONFIG", PROJECT_CFG)

from zapretgui import config_model  # noqa: E402

SAMPLE = '''
# test config
FWTYPE=nftables
NFQWS2_PORTS_TCP=80,443
LADDER_AUTO="--lua-desync=fake:blob=fake_default_tls:strategy=1"
NFQWS2_OPT="--filter-tcp=80 --filter-l7=http \
--lua-desync=http_host:pos=0 --new \
--filter-tcp=443 --filter-l7=tls --hostlist=/opt/zapret2/hostlists/youtube.txt --payload=tls_client_hello --lua-desync=multisplit:pos=midsld --new \
--filter-udp=443 --filter-l7=quic --lua-desync=fake:blob=fake_default_quic --new \
--filter-tcp=2083,2087 --lua-desync=fake:blob=fake_default_tls"
'''


class OptValueTests(unittest.TestCase):
    def test_multiline_value(self):
        val = config_model.opt_value(SAMPLE, "NFQWS2_OPT")
        self.assertIn("--filter-tcp=80", val)
        self.assertIn("--filter-tcp=2083,2087", val)

    def test_missing_name(self):
        self.assertEqual(config_model.opt_value(SAMPLE, "NOPE"), "")

    def test_simple_value(self):
        self.assertEqual(config_model.opt_value(SAMPLE, "FWTYPE"), "nftables")


class ProfileTests(unittest.TestCase):
    def test_count(self):
        profiles = config_model.parse_profiles(SAMPLE)
        self.assertEqual(len(profiles), 4)

    def test_first_profile(self):
        first = config_model.parse_profiles(SAMPLE)[0]
        self.assertEqual(first["n"], 1)
        self.assertEqual(first["filters"], ["--filter-tcp=80", "--filter-l7=http"])
        self.assertTrue(first["desyncs"][0].startswith("http_host"))

    def test_second_profile_is_youtube(self):
        second = config_model.parse_profiles(SAMPLE)[1]
        self.assertEqual(second["hostlists"],
                         ["--hostlist=/opt/zapret2/hostlists/youtube.txt"])
        self.assertEqual(second["payloads"], ["--payload=tls_client_hello"])
        self.assertTrue(any(d.startswith("multisplit") for d in second["desyncs"]))

    def test_describe_mentions_hostlist_and_desync(self):
        text = config_model.describe(config_model.parse_profiles(SAMPLE)[1])
        self.assertIn("youtube.txt", text)
        self.assertIn("multisplit", text)

    def test_describe_without_hostlist(self):
        text = config_model.describe(config_model.parse_profiles(SAMPLE)[2])
        self.assertIn("весь трафик", text)

    def test_live_config_if_present(self):
        path = os.environ.get("ZAPRET_GUI_CONFIG")
        if not path or not os.path.isfile(path):
            self.skipTest("нет образца конфига")
        text = config_model.read_text(path)
        profiles = config_model.parse_profiles(text)
        self.assertGreaterEqual(len(profiles), 3)
        for p in profiles:
            self.assertTrue(p["tokens"], "профиль %d пуст" % p["n"])


class RoundtripTests(unittest.TestCase):
    def test_roundtrip_ok(self):
        path = os.environ.get("ZAPRET_GUI_CONFIG")
        if not path or not os.path.isfile(path):
            self.skipTest("нет образца конфига")
        ok, size = config_model.roundtrip_ok(path)
        self.assertTrue(ok)
        self.assertGreater(size, 1000)

    def test_roundtrip_does_not_touch_source(self):
        path = os.environ.get("ZAPRET_GUI_CONFIG")
        if not path or not os.path.isfile(path):
            self.skipTest("нет образца конфига")
        before = open(path, "rb").read()
        config_model.roundtrip_ok(path)
        self.assertEqual(before, open(path, "rb").read())


class DiffTests(unittest.TestCase):
    def test_diff_shows_change(self):
        d = config_model.diff_text("a=1\n", "a=2\n")
        self.assertIn("-a=1", d)
        self.assertIn("+a=2", d)

    def test_diff_empty_when_equal(self):
        self.assertEqual(config_model.diff_text("x=1\n", "x=1\n").strip(), "")


class TargetsTests(unittest.TestCase):
    def test_parse_targets(self):
        with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False) as f:
            f.write("youtube|www.youtube.com|443|required\n")
            f.write("# comment\n")
            f.write("bad line\n")
            name = f.name
        try:
            items = config_model.read_targets(name)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["host"], "www.youtube.com")
            self.assertEqual(items[0]["port"], "443")
        finally:
            os.unlink(name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
