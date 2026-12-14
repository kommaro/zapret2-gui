"""Вызов привилегированного хелпера. Пароль sudo спрашивает сам GUI."""
import json
import os
import subprocess
import sys

INSTALLED = "/usr/local/libexec/zapret2-gui/zapretctl"
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class HelperError(RuntimeError):
    pass


class NeedSudoPassword(RuntimeError):
    pass


class AccountLocked(RuntimeError):
    """Вход временно заблокирован (pam_faillock): пароль сейчас не примут."""


# порядок важен: сначала проверяем блокировку, потом неверный пароль
LOCK_PATTERNS = (
    "account locked",
    "temporarily locked",
    "is locked",
    "заблокирован",
    "maximum number of attempts",
)
BADPW_PATTERNS = (
    "incorrect password",
    "sorry, try again",
    "no password was provided",
    "authentication failure",
    "неверный пароль",
    "не подошёл",
)


def classify(text):
    """Разобрать ответ sudo: 'locked', 'badpw' или ''."""
    low = (text or "").lower()
    for pat in LOCK_PATTERNS:
        if pat in low:
            return "locked"
    for pat in BADPW_PATTERNS:
        if pat in low:
            return "badpw"
    return ""


READONLY = frozenset((
    "status", "env", "version", "dryrun", "list-backups", "hostlists",
    "targets-get", "autotune-state", "pins", "probe",
))

# версия хелпера, которую ждёт эта панель (zapretctl VERSION)
REQUIRED_VERSION = 6


def installed_version():
    """Версия установленного хелпера или None, если он не отвечает на version."""
    hp = INSTALLED
    if not os.path.isfile(hp):
        return None
    argv = [hp] if os.access(hp, os.X_OK) else [sys.executable, hp]
    try:
        p = subprocess.run(argv + ["version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        obj = json.loads((p.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    v = obj.get("version")
    return v if isinstance(v, int) else None


def needs_update():
    """True, если установленный хелпер старее панели (или не умеет version)."""
    if not os.path.isfile(INSTALLED):
        return False  # ещё не ставили: панель работает с копией из проекта
    v = installed_version()
    return v is None or v < REQUIRED_VERSION


def helper_path():
    if os.path.isfile(INSTALLED):
        return INSTALLED
    local = os.path.join(PROJECT, "zapretctl")
    if os.path.isfile(local):
        return local
    raise HelperError("хелпер не найден. Запусти один раз: sudo ./install-root.sh")


def helper_argv(cmd, args):
    hp = helper_path()
    base = [hp] if os.access(hp, os.X_OK) else [sys.executable, hp]
    if os.geteuid() == 0:
        return base + [cmd] + list(args)
    return ["sudo", "-n", "--"] + base + [cmd] + list(args)


def _exec(argv, stdin_text, timeout):
    try:
        return subprocess.run(argv, capture_output=True, text=True,
                              input=stdin_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise HelperError("операция не уложилась в %s с" % timeout)
    except FileNotFoundError:
        raise HelperError("не найдена команда sudo")


def _parse(p):
    out = (p.stdout or "").strip()
    err = (p.stderr or "").strip()
    if not out:
        raise HelperError((err or "хелпер ничего не вернул")[:800])
    try:
        return json.loads(out.splitlines()[-1])
    except ValueError:
        raise HelperError("неожиданный ответ хелпера: %s" % out[:600])


def call(cmd, *args, stdin_text=None, timeout=300, password=None):
    """Возвращает распарсенный JSON хелпера. Бросает NeedSudoPassword/HelperError."""
    hp = helper_path()
    base = [hp] if os.access(hp, os.X_OK) else [sys.executable, hp]
    if os.geteuid() == 0:
        return _parse(_exec(base + [cmd] + list(args), stdin_text, timeout))
    # Только чтение: пробуем без sudo, чтобы не спрашивать пароль зря.
    if cmd in READONLY and password is None:
        try:
            return _parse(_exec(base + [cmd] + list(args), stdin_text, timeout))
        except HelperError as e:
            if "права root" not in str(e):
                raise
    if password is None:
        argv = ["sudo", "-n", "--"] + base + [cmd] + list(args)
    else:
        argv = ["sudo", "-S", "-p", "", "--"] + base + [cmd] + list(args)

    data = stdin_text
    if password is not None:
        data = password + "\n" + (stdin_text or "")

    p = _exec(argv, data, timeout)
    err = (p.stderr or "").strip()
    kind = classify(err) if p.returncode != 0 else ""
    if kind == "locked":
        raise AccountLocked(err[:400] or "вход временно заблокирован")
    if kind == "badpw":
        if password is None:
            raise NeedSudoPassword(err)
        # "неверный пароль" - чтобы app.py понял, что попытка уже потрачена
        raise NeedSudoPassword("неверный пароль")
    if password is None and p.returncode != 0 and (
            "password is required" in err.lower() or "пароль" in err.lower()
            or "no tty present" in err.lower() or "a terminal is required" in err.lower()):
        raise NeedSudoPassword(err)

    out = (p.stdout or "").strip()
    if not out:
        raise HelperError((err or "хелпер ничего не вернул")[:800])
    line = out.splitlines()[-1]
    try:
        return json.loads(line)
    except ValueError:
        raise HelperError("неожиданный ответ хелпера: %s" % out[:600])
