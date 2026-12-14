"""Тесты чистых функций подбора обхода в zapretctl (без root)."""
import importlib.util
import os
import re
import sys
import tempfile

import pytest

HELPER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "zapretctl")
LIVE_CONFIG = "/opt/zapret2/config"

FIXTURE = '''FWTYPE=nftables
DESYNC_MARK=0x40000000
LADDER_AUTO="--lua-desync=fake:blob=fake_default_tls:tcp_md5:tcp_seq=-10000 \\
--lua-desync=multidisorder:pos=1,midsld:strategy=4 \\
--lua-desync=multisplit:pos=midsld:seqovl=1:strategy=1"
NFQWS2_OPT="--filter-tcp=443 --filter-l7=tls --hostlist=/opt/zapret2/hostlists/youtube.txt --lua-desync=circular:fails=3:time=90 $LADDER_AUTO
--new --filter-tcp=443 --filter-l7=tls --hostlist=/opt/zapret2/hostlists/discord.txt --lua-desync=fake"
GETLIST=get_antizapret_domains.sh
'''


def load_helper():
    spec = importlib.util.spec_from_loader(
        "zapretctl", importlib.machinery.SourceFileLoader("zapretctl", HELPER))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


Z = load_helper()


@pytest.mark.parametrize("spec,host", [
    ("https://Example.COM/a?b=c", "example.com"),
    ("http://user:pw@sub.example.org:8443/x", "sub.example.org"),
    ("youtube.com", "youtube.com"),
    ("  WWW.Rutracker.ORG/forum  ", "www.rutracker.org"),
])
def test_host_from_ok(spec, host):
    assert Z.host_from(spec) == host


@pytest.mark.parametrize("spec", ["", "   ", "localhost", "не домен", "http://", "1.2.3.4"])
def test_host_from_bad(spec):
    with pytest.raises(SystemExit):
        Z.host_from(spec)


def test_url_from():
    assert Z.url_from("example.com") == "https://example.com/"
    assert Z.url_from("https://a.b/x") == "https://a.b/x"


def test_ladder_candidates_skips_untagged():
    cands = Z.ladder_candidates(FIXTURE)
    assert [c["n"] for c in cands] == [1, 4]
    assert cands[0]["fn"] == "multisplit"
    assert cands[1]["fn"] == "multidisorder"
    assert "fake" not in cands[1]["raw"]


def test_ladder_candidates_composite():
    text = FIXTURE.replace(
        "--lua-desync=multisplit:pos=midsld:seqovl=1:strategy=1",
        "--lua-desync=fake:blob=fake_default_tls:tcp_ts=-1000:repeats=1:strategy=1 "
        "--lua-desync=multisplit:pos=midsld:seqovl=1:strategy=1")
    cands = Z.ladder_candidates(text)
    assert len(cands) == 2
    assert cands[0]["n"] == 1
    assert cands[0]["fn"] == "fake"
    assert cands[0]["raw"].count("--lua-desync=") == 1
    assert cands[0]["raw"].count("strategy=1") == 2


def test_insert_pins_shape():
    pins = [{"host": "rutracker.org", "raw": "multidisorder:pos=1,midsld:strategy=4"}]
    out = Z.insert_pins(FIXTURE, pins)
    assert out.count(Z.PINS_BEGIN) == 1
    assert out.count(Z.PINS_END) == 1
    assert out.count(Z.PINS_REF) == 1
    lines = out.splitlines()
    idx_begin = lines.index(Z.PINS_BEGIN)
    idx_opt = [i for i, ln in enumerate(lines) if ln.startswith('NFQWS2_OPT="')][0]
    assert idx_begin < idx_opt
    assert lines[idx_opt + 1] == Z.PINS_REF
    assert "--hostlist-domains=rutracker.org" in out
    assert "--filter-tcp=443 --filter-l7=tls" in out
    assert out.endswith("\n")


def test_round_trip_and_idempotent():
    pins = [{"host": "a.example.com", "raw": "multisplit:pos=midsld:strategy=1"},
            {"host": "b.example.com", "raw": "multidisorder:pos=1,midsld:strategy=4"}]
    once = Z.insert_pins(FIXTURE, pins)
    twice = Z.insert_pins(once, pins)
    assert twice == once
    assert Z.strip_pins(once) == FIXTURE
    assert Z.insert_pins(FIXTURE, []) == FIXTURE
    assert Z.strip_pins(FIXTURE) == FIXTURE


def test_parse_pins_round_trip():
    pins = [{"host": "a.example.com", "raw": "multisplit:pos=midsld:strategy=1"},
            {"host": "b.example.com", "raw": "fake:x:strategy=10 --lua-desync=multisplit:y:strategy=10"}]
    got = Z.parse_pins(Z.insert_pins(FIXTURE, pins))
    assert [p["host"] for p in got] == ["a.example.com", "b.example.com"]
    assert got[1]["n"] == 10
    assert got[1]["fn"] == "fake"


def test_parse_pins_sees_two_desyncs_on_composite_line():
    out = Z.insert_pins(FIXTURE, [{"host": "u.example.com",
                                   "raw": "fake:a:strategy=10 --lua-desync=multisplit:b:strategy=10"}])
    line = [ln for ln in out.splitlines() if "u.example.com" in ln][0]
    assert line.count("--lua-desync=") == 2
    assert line.rstrip().endswith('--new"')


def test_count_profiles_grows_with_pin():
    base = Z.count_profiles(FIXTURE)
    out = Z.insert_pins(FIXTURE, [{"host": "a.example.com", "raw": "multisplit:p:strategy=1"}])
    assert Z.count_profiles(out) == base + 1


def test_strip_pins_refuses_unclosed():
    broken = FIXTURE.replace('NFQWS2_OPT="', Z.PINS_BEGIN + '\nPINS_OPT="--x --new"\nNFQWS2_OPT="', 1)
    with pytest.raises(SystemExit):
        Z.strip_pins(broken)


def test_strip_pins_refuses_foreign_end():
    broken = FIXTURE.replace('NFQWS2_OPT="', Z.PINS_END + '\nNFQWS2_OPT="', 1)
    with pytest.raises(SystemExit):
        Z.strip_pins(broken)


@pytest.mark.skipif(not os.access(LIVE_CONFIG, os.R_OK), reason="нет доступа к живому config")
def test_live_config_round_trip():
    with open(LIVE_CONFIG, encoding="utf-8") as f:
        text = f.read()
    pins = [{"host": "rutracker.org", "raw": "multidisorder:pos=1,midsld:strategy=4"}]
    out = Z.insert_pins(text, pins)
    assert Z.strip_pins(out) == text
    assert Z.insert_pins(out, pins) == out
    assert Z.parse_pins(out)[0]["host"] == "rutracker.org"


@pytest.mark.skipif(not os.access(LIVE_CONFIG, os.R_OK), reason="нет доступа к живому config")
def test_live_ladder_has_ten_candidates():
    with open(LIVE_CONFIG, encoding="utf-8") as f:
        text = f.read()
    cands = Z.ladder_candidates(text)
    if not cands:
        pytest.skip("в конфиге нет LADDER_AUTO")
    assert [c["n"] for c in cands] == list(range(1, len(cands) + 1))
    assert len(cands) >= 6
    for c in cands:
        assert c["fn"] and "strategy=" in c["raw"]


# ---------- cmd_find на подставном окружении (без root и без systemctl) ----------

class Emitted(Exception):
    def __init__(self, obj):
        self.obj = obj


def sim_find(monkeypatch, answers, restart_ok=True, bad_dry=(), text0=None, host="x.test",
             stop_after_install=None):
    """Прогнать cmd_find с поддельными systemctl/curl/записью конфига.

    answers: {номер стратегии: [коды ответов по порядку]} — чего не хватает, то "000".
    Возвращает (итоговый JSON, фактический текст конфига, список progress-объектов).
    """
    q = {'text': text0 if text0 is not None else FIXTURE, 'prog': [], 'installs': 0,
         'seen': {}}
    stop_path = os.path.join(tempfile.mkdtemp(prefix='zapret-stop-'), 'stop')
    monkeypatch.setattr(Z, 'STOP_FILE', stop_path)

    def fake_read_strict():
        return q['text']

    def fake_install(t):
        q['text'] = t
        q['installs'] += 1
        if stop_after_install and q['installs'] == stop_after_install:
            with open(stop_path, 'w', encoding='utf-8') as fh:
                fh.write('stop')

    def pin_n(t):
        m = re.search(r'--hostlist-domains=' + re.escape(host) + r'[^\n]*?strategy=(\d+)', t)
        return int(m.group(1)) if m else 0

    def fake_dry(t):
        n = pin_n(t)
        return (n not in bad_dry), ('verified' if n not in bad_dry else 'unknown argument')

    def fake_restart(seconds=20):
        if restart_ok:
            return {'ok': True}
        return {'ok': False, 'reason': 'сервис не поднялся за 20 с'}

    def fake_http(url, timeout=12):
        n = pin_n(q['text'])
        seq = answers.get(n) or ['000']
        i = q['seen'].get(n, 0)
        q['seen'][n] = i + 1
        return seq[min(i, len(seq) - 1)]

    def fake_systemctl(*a, **k):
        return 0, 'active\n', ''

    def fake_run(args, timeout=30, stdin_text=None):
        return 0, '1.2.3.4\n', ''

    def fake_emit(obj):
        raise Emitted(obj)

    for name, fn in [('need_root', lambda: None),
                     ('read_config_strict', fake_read_strict),
                     ('install_text', fake_install),
                     ('dry_run_text', fake_dry), ('restart_quick', fake_restart),
                     ('http_code', fake_http), ('systemctl', fake_systemctl),
                     ('run', fake_run), ('emit', fake_emit),
                     ('write_progress', q['prog'].append),
                     ('health', lambda: {'active': True, 'youtube': '200',
                                         'discord': '200', 'ok': True}),
                     ('backup', lambda prefix='x': '/tmp/config.bak-find-test')]:
        monkeypatch.setattr(Z, name, fn)

    try:
        Z.cmd_find(host)
    except Emitted as e:
        return e.obj, q['text'], q['prog'], q['installs']
    raise AssertionError('cmd_find не вызвал emit')


def test_find_first_candidate_wins(monkeypatch):
    res, text, prog, installs = sim_find(monkeypatch, {1: ['200', '204']})
    assert res['ok'] is True
    assert res['winner']['n'] == 1
    assert res['tested'] == 1
    assert res['check'][0] in '23'  # третий запрос — итоговая проверка после закрепления
    assert res['backup'] == 'config.bak-find-test'
    assert Z.parse_pins(text)[0]['host'] == 'x.test'
    assert 'hostlist-domains=x.test' in text
    assert prog[-1] == {'active': False, 'host': 'x.test', 'strategy': 1, 'ok': True}
    assert prog[0]['active'] is True and prog[0]['total'] == len(Z.ladder_candidates(FIXTURE))
    assert installs == 2  # пробный конфиг + итоговый


def test_find_skips_failing_candidate(monkeypatch):
    res, text, prog, _ = sim_find(monkeypatch, {1: ['000'], 4: ['200', '200']})
    assert res['ok'] is True
    assert [r['n'] for r in res['results']] == [1, 4]
    assert [r['verdict'] for r in res['results']] == ['не подошло', 'подошло']
    assert res['winner']['n'] == 4
    assert prog[-1]['strategy'] == 4


def test_find_restores_when_nothing_works(monkeypatch):
    res, text, prog, _ = sim_find(monkeypatch, {})
    assert res['ok'] is False
    assert 'ни одна из 2 стратегий' in res['error']
    assert 'возвращён' in res['error']
    assert len(res['results']) == 2
    assert text == FIXTURE  # байт в байт, блок подбора убран
    assert prog[-1]['active'] is False and 'error' in prog[-1]


def test_find_stops_when_user_asks(monkeypatch):
    res, text, prog, _ = sim_find(monkeypatch, {1: ['000']}, stop_after_install=1)
    assert res['ok'] is False
    assert 'остановлен' in res['error']
    assert res.get('stopped') is True
    assert text == FIXTURE
    assert prog[-1]['active'] is False and 'остановлено' in prog[-1]['error']
    assert not os.path.exists(Z.STOP_FILE)


def test_find_skips_candidate_rejected_by_dry_run(monkeypatch):
    res, text, _, _ = sim_find(monkeypatch, {4: ['200', '200']}, bad_dry={1})
    assert res['ok'] is True
    assert res['results'][0]['verdict'] == 'nfqws2 не принял аргументы'
    assert res['winner']['n'] == 4


def test_find_aborts_when_service_dead(monkeypatch):
    res, text, prog, _ = sim_find(monkeypatch, {1: ['200', '200']}, restart_ok=False)
    assert res['ok'] is False
    assert 'прерван' in res['error']
    assert text == FIXTURE
    assert prog[-1]['active'] is False


def test_find_keeps_other_pins(monkeypatch):
    text0 = Z.insert_pins(FIXTURE, [{'host': 'other.test', 'raw': 'tcpseg:pos=0,1:strategy=2'}])
    res, text, _, _ = sim_find(monkeypatch, {1: ['200', '200']}, text0=text0)
    assert res['ok'] is True
    hosts = sorted(p['host'] for p in Z.parse_pins(text))
    assert hosts == ['other.test', 'x.test']


def test_find_tries_existing_pin_first(monkeypatch):
    text0 = Z.insert_pins(FIXTURE, [{'host': 'x.test', 'raw': 'tcpseg:pos=0,1:strategy=4'}])
    res, text, _, _ = sim_find(monkeypatch, {4: ['200', '200']}, text0=text0)
    assert res['ok'] is True
    assert res['results'][0]['fn'] == 'как сейчас'
    assert res['winner']['n'] == 4
    assert len(Z.parse_pins(text)) == 1


def test_find_refuses_bad_host(monkeypatch):
    with pytest.raises(SystemExit):
        Z.host_from('1.2.3.4')


# ---------- QUIC-профиль для закреплённого сайта ----------

def test_insert_pin_with_quic_adds_udp_profile():
    pins = [{"host": "a.example.com",
             "raw": "multisplit:pos=midsld:seqovl=1:strategy=1", "quic": True}]
    out = Z.insert_pins(FIXTURE, pins)
    assert "--filter-udp=443 --filter-l7=quic" in out
    assert "--payload=quic_initial" in out
    assert "--filter-tcp=443 --filter-l7=tls" in out
    assert Z.count_profiles(out) == Z.count_profiles(FIXTURE) + 2
    mine = [ln for ln in out.splitlines() if "a.example.com" in ln]
    assert len(mine) == 2  # TLS-строка и QUIC-строка
    assert sum(ln.count("--new") for ln in mine) == 2
    assert "--filter-udp=443" in mine[1]  # QUIC идёт вторым


def test_parse_pins_merges_quic_into_same_site():
    pins = [{"host": "a.example.com", "raw": "multisplit:p:strategy=1", "quic": True},
             {"host": "b.example.com", "raw": "multidisorder:q:strategy=4"}]
    out = Z.insert_pins(FIXTURE, pins)
    got = Z.parse_pins(out)
    assert [p["host"] for p in got] == ["a.example.com", "b.example.com"]
    assert got[0]["quic"] is True and got[0]["raw"] == "multisplit:p:strategy=1"
    assert got[1]["quic"] is False
    assert Z.insert_pins(out, got) == out


def test_parse_pins_old_config_without_quic():
    out = Z.insert_pins(FIXTURE, [{"host": "old.test", "raw": "tcpseg:pos=0:strategy=2"}])
    got = Z.parse_pins(out)
    assert len(got) == 1 and got[0]["quic"] is False
    assert Z.insert_pins(out, got) == out


def test_find_adds_quic_variant(monkeypatch):
    res, text, _, _ = sim_find(monkeypatch, {1: ['200', '200']})
    assert res["ok"] is True
    assert res["winner"]["quic"] is True
    assert res["results"][0]["quic"] is True
    assert "--filter-udp=443 --filter-l7=quic" in text
    pins = Z.parse_pins(text)
    assert len(pins) == 1 and pins[0]["quic"] is True
    assert Z.count_profiles(text) == Z.count_profiles(FIXTURE) + 2
    assert "+ QUIC" in res["report"]


def test_find_no_quic_for_tls_blob(monkeypatch):
    blob = FIXTURE.replace(
        "--lua-desync=multidisorder:pos=1,midsld:strategy=4",
        "--lua-desync=fake:blob=fake_default_tls:strategy=4")
    res, text, _, _ = sim_find(monkeypatch, {4: ['200', '200']}, text0=blob)
    assert res["ok"] is True
    assert res["winner"]["quic"] is False
    assert "--filter-udp=443" not in text
    assert Z.count_profiles(text) == Z.count_profiles(blob) + 1

