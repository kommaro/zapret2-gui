"""Почему сайт не открывается: разбор по шагам DNS -> TCP -> TLS -> HTTP.

Модуль ничего не меняет: только читает и пробует соединиться. Нужен, чтобы
вместо «не работает» панель говорила, на каком шаге всё ломается и поможет ли
подбор обхода.

Все проверки можно подменить параметрами - так они тестируются без сети.
"""
import socket
import ssl
import subprocess
import time

STAGE_OK = "ok"
STAGE_DNS = "dns"
STAGE_TCP = "tcp"
STAGE_TLS = "tls"
STAGE_HTTP = "http"

ADVICE = {
    STAGE_DNS: (
        "Имя не превращается в IP-адрес. Обход DPI тут не поможет: проверь "
        "написание сайта, DNS-сервер в системе или VPN. Если сайт заблокирован "
        "через подмену DNS, спасает DNS-over-HTTPS в браузере или в системе."),
    STAGE_TCP: (
        "TCP-соединение не устанавливается вообще. Похоже на блокировку по "
        "IP-адресу или порту. Подбор обхода (он работает с содержимым пакетов, "
        "а не с адресами) обычно бессилен - нужен другой маршрут или VPN."),
    STAGE_TLS: (
        "Соединение устанавливается, но рукопожатие TLS рвётся или подменяется. "
        "Это классический признак DPI, и именно это лечится подбором обхода: "
        "нажми «Подобрать обход» - панель примерит стратегии и закрепит первую "
        "подошедшую."),
    STAGE_HTTP: (
        "Шифрованное соединение проходит, значит DPI сайт не режет. Странный "
        "ответ, скорее всего, отдаёт сам сайт (или его заглушка). Подбор обхода "
        "не нужен."),
    STAGE_OK: "Сайт открывается, вмешиваться не нужно.",
}


def default_resolve(host, port, timeout):
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addrs = []
    for info in infos:
        ip = info[4][0]
        if ip not in addrs:
            addrs.append(ip)
    return addrs


def default_connect(host, port, timeout):
    s = socket.create_connection((host, port), timeout=timeout)
    try:
        s.settimeout(timeout)
        return s
    except OSError:
        s.close()
        raise


def default_tls(host, port, timeout):
    ctx = ssl.create_default_context()
    s = socket.create_connection((host, port), timeout=timeout)
    try:
        s.settimeout(timeout)
        t = ctx.wrap_socket(s, server_hostname=host)
        try:
            return t.version() or "TLS"
        finally:
            t.close()
    finally:
        try:
            s.close()
        except OSError:
            pass


def _err_text(exc):
    txt = str(exc).strip() or exc.__class__.__name__
    return txt[:300]


def tls_verdict(exc):
    """По тексту ошибки TLS сказать, что это похоже на DPI."""
    low = _err_text(exc).lower()
    if "wrong version number" in low or "record layer" in low:
        return ("ответ не похож на TLS: похоже, провайдер подменяет начало "
                "соединения (типичный DPI)")
    if "unexpected_eof" in low or "eof occurred" in low or "connection reset" in low:
        return "соединение оборвали посреди рукопожатия TLS (типичный DPI)"
    if "certificate" in low or "self-signed" in low or "self signed" in low:
        return "сертификат сайта не проходит проверку: возможно, его подменяют"
    if "timed out" in low or "timeout" in low:
        return "сервер молчит на рукопожатии TLS (обрыв или блокировка)"
    if "handshake failure" in low or "sslv3 alert" in low:
        return "сервер/посредник отклонил рукопожатие TLS"
    return "рукопожатие TLS не удалось: %s" % _err_text(exc)


def default_quic(host, timeout=8):
    """Проверить QUIC (HTTP/3) через curl; 'нет' - если curl не умеет."""
    try:
        v = subprocess.run(["curl", "-V"], capture_output=True, text=True, timeout=10)
        if "HTTP3" not in (v.stdout or "").upper():
            return "не поддерживается"
    except (OSError, subprocess.SubprocessError):
        return "не поддерживается"
    url = "https://%s/" % host
    try:
        p = subprocess.run(["curl", "-4", "-sS", "-o", "/dev/null",
                            "-w", "%{http_code}", "--http3-only",
                            "--max-time", str(timeout), url],
                           capture_output=True, text=True, timeout=timeout + 8)
    except (OSError, subprocess.SubprocessError):
        return "не проверить"
    code = (p.stdout or "").strip() or "000"
    if code[0] in "23":
        return "работает (код %s)" % code
    return "не работает (код %s)" % code


def diagnose(host, port=443, timeout=8, resolve=None, connect=None,
             tls_handshake=None, quic=None):
    """Разобрать доступ к сайту. Возвращает словарь с шагом и советом."""
    host = (host or "").strip()
    res = {"ok": False, "host": host, "port": port, "stage": STAGE_DNS,
           "reason": "", "advice": ADVICE[STAGE_DNS], "dns": [],
           "tcp_ms": None, "tls": "", "quic": "не проверял", "code": ""}
    if not host or "/" in host or " " in host:
        res["reason"] = "нужен адрес сайта вида example.com"
        res["advice"] = "введи адрес сайта без https:// и без пути"
        return res

    resolve = resolve or default_resolve
    connect = connect or default_connect
    tls_handshake = tls_handshake or default_tls
    quic = quic or default_quic

    try:
        addrs = resolve(host, port, timeout)
    except (socket.gaierror, OSError) as e:
        res["reason"] = "DNS: %s" % _err_text(e)
        return res
    if not addrs:
        res["reason"] = "DNS вернул пустой ответ"
        return res
    res["dns"] = addrs[:4]

    t0 = time.time()
    try:
        sock = connect(host, port, timeout)
    except (socket.timeout, TimeoutError):
        res["stage"] = STAGE_TCP
        res["advice"] = ADVICE[STAGE_TCP]
        res["reason"] = "TCP: таймаут за %s с на порт %s" % (timeout, port)
        return res
    except OSError as e:
        res["stage"] = STAGE_TCP
        res["advice"] = ADVICE[STAGE_TCP]
        res["reason"] = "TCP: %s" % _err_text(e)
        return res
    res["tcp_ms"] = int((time.time() - t0) * 1000)
    try:
        sock.close()
    except OSError:
        pass

    try:
        res["tls"] = tls_handshake(host, port, timeout)
    except ssl.SSLError as e:
        res["stage"] = STAGE_TLS
        res["advice"] = ADVICE[STAGE_TLS]
        res["reason"] = "TLS: %s" % tls_verdict(e)
        return res
    except (socket.timeout, TimeoutError):
        res["stage"] = STAGE_TLS
        res["advice"] = ADVICE[STAGE_TLS]
        res["reason"] = "TLS: таймаут за %s с" % timeout
        return res
    except OSError as e:
        res["stage"] = STAGE_TLS
        res["advice"] = ADVICE[STAGE_TLS]
        res["reason"] = "TLS: %s" % tls_verdict(e)
        return res

    res["stage"] = STAGE_OK
    res["ok"] = True
    res["advice"] = ADVICE[STAGE_OK]
    res["reason"] = "TLS-соединение проходит (%s)" % res["tls"]
    try:
        res["quic"] = quic(host, timeout)
    except Exception:  # noqa: BLE001 - QUIC только для сведения
        res["quic"] = "не проверить"
    return res


def report_text(res):
    """Человеческий отчёт об одной проверке."""
    lines = ["Сайт: %s (порт %s)" % (res.get("host"), res.get("port")),
             "Итог: %s" % ("открывается" if res.get("ok") else "не открывается"),
             "Где ломается: %s" % res.get("stage"),
             "Подробности: %s" % (res.get("reason") or "-"),
             "Адреса: %s" % (", ".join(res.get("dns") or []) or "-"),
             "TCP: %s" % (("%s мс" % res["tcp_ms"]) if res.get("tcp_ms") is not None else "-"),
             "TLS: %s" % (res.get("tls") or "-"),
             "QUIC (UDP/443): %s" % (res.get("quic") or "-"),
             "", "Что делать: %s" % (res.get("advice") or "-")]
    return "\n".join(lines)
