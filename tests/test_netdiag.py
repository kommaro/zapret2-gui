"""Тесты разбора «почему сайт не открывается» - без сети."""
import socket
import ssl

from zapretgui import netdiag


def boom(exc):
    def f(*a, **k):
        raise exc
    return f


def test_bad_input():
    res = netdiag.diagnose("https://example.com/path")
    assert res["ok"] is False
    assert res["stage"] == netdiag.STAGE_DNS
    assert "адрес сайта" in res["advice"]


def test_dns_failure():
    res = netdiag.diagnose("nope.example", resolve=boom(socket.gaierror(-2, "Name or service not known")))
    assert res["stage"] == netdiag.STAGE_DNS
    assert "DNS" in res["reason"]
    assert "VPN" in res["advice"]


def test_dns_empty():
    res = netdiag.diagnose("empty.example", resolve=lambda *a: [])
    assert res["stage"] == netdiag.STAGE_DNS
    assert "пустой" in res["reason"]


def test_tcp_refused():
    res = netdiag.diagnose("refused.example", resolve=lambda *a: ["127.0.0.1"],
                           connect=boom(ConnectionRefusedError(111, "Connection refused")))
    assert res["stage"] == netdiag.STAGE_TCP
    assert "TCP" in res["reason"]
    assert "VPN" in res["advice"]


def test_tcp_timeout():
    res = netdiag.diagnose("slow.example", resolve=lambda *a: ["10.0.0.1"],
                           connect=boom(socket.timeout("timed out")))
    assert res["stage"] == netdiag.STAGE_TCP
    assert "таймаут" in res["reason"]


class _Sock:
    def close(self):
        pass


def test_tls_dpi_hint():
    res = netdiag.diagnose(
        "blocked.example", resolve=lambda *a: ["1.2.3.4"],
        connect=lambda *a: _Sock(),
        tls_handshake=boom(ssl.SSLError("UNEXPECTED_EOF_WHILE_READING")))
    assert res["stage"] == netdiag.STAGE_TLS
    assert "DPI" in res["reason"]
    assert "Подобрать обход" in res["advice"]


def test_tls_wrong_version_hint():
    res = netdiag.diagnose(
        "blocked.example", resolve=lambda *a: ["1.2.3.4"],
        connect=lambda *a: _Sock(),
        tls_handshake=boom(ssl.SSLError("[SSL: WRONG_VERSION_NUMBER] wrong version number")))
    assert "подменяет" in res["reason"]


def test_tls_plain_socket_error():
    res = netdiag.diagnose(
        "rst.example", resolve=lambda *a: ["1.2.3.4"], connect=lambda *a: _Sock(),
        tls_handshake=boom(ConnectionResetError(104, "Connection reset by peer")))
    assert res["stage"] == netdiag.STAGE_TLS
    assert "оборвали" in res["reason"]


def test_all_good():
    res = netdiag.diagnose("ok.example", resolve=lambda *a: ["1.2.3.4"],
                           connect=lambda *a: _Sock(),
                           tls_handshake=lambda *a: "TLSv1.3",
                           quic=lambda *a: "не работает (код 000)")
    assert res["ok"] is True
    assert res["stage"] == netdiag.STAGE_OK
    assert res["tls"] == "TLSv1.3"
    assert res["quic"].startswith("не работает")
    assert res["tcp_ms"] is not None


def test_quic_error_is_soft():
    def bad_quic(*a):
        raise RuntimeError("curl пропал")
    res = netdiag.diagnose("ok.example", resolve=lambda *a: ["1.2.3.4"],
                           connect=lambda *a: _Sock(),
                           tls_handshake=lambda *a: "TLSv1.2", quic=bad_quic)
    assert res["ok"] is True
    assert res["quic"] == "не проверить"


def test_report_text():
    res = netdiag.diagnose("ok.example", resolve=lambda *a: ["1.2.3.4"],
                           connect=lambda *a: _Sock(),
                           tls_handshake=lambda *a: "TLSv1.3",
                           quic=lambda *a: "работает")
    txt = netdiag.report_text(res)
    assert "ok.example" in txt
    assert "открывается" in txt
    assert "QUIC" in txt
    assert "Что делать" in txt
