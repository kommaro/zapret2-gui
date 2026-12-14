"""История панели: находки, проверки сайтов и снимок закреплений.

Данные обычного пользователя, без root: небольшие JSON-файлы в
~/.config/zapret2-gui (или в каталоге из ZAPRET2_GUI_STATE - удобно для тестов
и переносимой установки).

Запись атомарная: сначала временный файл в том же каталоге, потом os.replace,
поэтому оборванная запись не портит историю.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

LIMIT_FINDS = 200
LIMIT_CHECKS = 500


def base_dir():
    env = os.environ.get("ZAPRET2_GUI_STATE")
    if env:
        return env
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")
    return os.path.join(xdg, "zapret2-gui")


def path(name):
    return os.path.join(base_dir(), name + ".json")


def load(name, default):
    """Прочитать JSON-файл. Любая проблема - вернуть default."""
    try:
        with open(path(name), encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, ValueError):
        return default
    if isinstance(default, list) and not isinstance(obj, list):
        return default
    if isinstance(default, dict) and not isinstance(obj, dict):
        return default
    return obj


def save(name, obj):
    """Атомарно сохранить JSON (права 0600: история - личные данные)."""
    d = base_dir()
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix="." + name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path(name))
    except (OSError, ValueError):
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path(name)


def now():
    return int(time.time())


def _append(name, rec, limit):
    items = load(name, [])
    rec = dict(rec)
    rec.setdefault("ts", now())
    items.append(rec)
    items = items[-limit:]
    try:
        save(name, items)
    except OSError:
        pass
    return items


# ---------- история подбора обхода ----------
def finds():
    return load("finds", [])


def add_find(host, ok, strategy=None, fn=None, tested=None, elapsed=None,
             error=None):
    return _append("finds", {"host": host, "ok": bool(ok), "strategy": strategy,
                             "fn": fn, "tested": tested, "elapsed": elapsed,
                             "error": error}, LIMIT_FINDS)


def clear_finds():
    try:
        save("finds", [])
    except OSError:
        pass


# ---------- история проверок сайтов ----------
def checks(host=None):
    items = load("checks", [])
    if host:
        return [x for x in items if x.get("host") == host]
    return items


def add_check(host, code, works, ms=None, source="probe", note=None):
    return _append("checks", {"host": host, "code": str(code),
                              "works": bool(works), "ms": ms,
                              "source": source, "note": note}, LIMIT_CHECKS)


def clear_checks():
    try:
        save("checks", [])
    except OSError:
        pass


def checks_summary(hours=24):
    """Сколько проверок и провалов за последние часы."""
    edge = now() - int(hours * 3600)
    items = [x for x in load("checks", []) if int(x.get("ts") or 0) >= edge]
    bad = [x for x in items if not x.get("works")]
    hosts = []
    for x in bad:
        if x.get("host") not in hosts:
            hosts.append(x.get("host"))
    return {"total": len(items), "bad": len(bad), "bad_hosts": hosts[:10],
            "hours": hours}


# ---------- снимок закреплений ----------
def pins_snapshot():
    snap = load("pins-snapshot", {})
    return snap.get("pins") or []


def set_pins_snapshot(pins):
    """Запомнить текущий список закреплений и время снимка."""
    snap = {"ts": now(), "pins": [{"host": p.get("host"), "n": p.get("n"),
                                   "fn": p.get("fn"), "raw": p.get("raw")}
                                  for p in pins or []]}
    try:
        save("pins-snapshot", snap)
    except OSError:
        pass
    return snap


# ---------- автозапуск при входе (без root) ----------
AUTOSTART_NAME = "zapret2-gui.desktop"
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def autostart_path():
    """Путь к .desktop-файлу автозапуска в каталоге пользователя."""
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")
    return os.path.join(xdg, "autostart", AUTOSTART_NAME)


def _desktop_quote(arg):
    bad = " \t\"'\\$" + chr(96)
    if not arg or any(ch in bad for ch in arg):
        q = arg.replace("\\", "\\\\").replace('"', '\\"')
        return '"' + q + '"'
    return arg


def autostart_command():
    """Команда запуска панели сразу в лотке."""
    py = sys.executable or "/usr/bin/python3"
    main_py = os.path.join(PROJECT_DIR, "main.py")
    return " ".join(_desktop_quote(x) for x in (py, main_py, "--tray"))


NIRI_BEGIN = "// >>> zapret2-gui autostart (управляется панелью)"
NIRI_END = "// <<< zapret2-gui autostart"


def _config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")


def niri_dir():
    return os.path.join(_config_home(), "niri")


def niri_config_path():
    return os.path.join(niri_dir(), "config.kdl")


def niri_autostart_file():
    """Файл конфига niri, в который можно дописать spawn-at-startup.

    niri не реализует XDG autostart, зато читает spawn-at-startup. Если
    основной конфиг подключает отдельный файл автозапуска (include), пишем
    туда, иначе - в сам config.kdl. None означает «niri не настроен».
    """
    main = niri_config_path()
    if not os.path.isfile(main):
        return None
    try:
        with open(main, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("include "):
            continue
        arg = s[len("include "):].strip().strip('"').strip("'")
        if not arg.endswith(".kdl"):
            continue
        inc = arg if os.path.isabs(arg) else os.path.normpath(
            os.path.join(niri_dir(), arg))
        if "autostart" in os.path.basename(inc).lower() and os.path.isfile(inc):
            return inc
    return main


def _kdl_quote(arg):
    return json.dumps(arg, ensure_ascii=False)


def niri_spawn_line():
    """Строка niri для запуска панели в лотке."""
    py = sys.executable or "/usr/bin/python3"
    main_py = os.path.join(PROJECT_DIR, "main.py")
    return "spawn-at-startup " + " ".join(
        _kdl_quote(a) for a in (py, main_py, "--tray"))


def _strip_niri_block(text):
    out = []
    inside = False
    for line in text.splitlines(True):
        s = line.strip()
        if s == NIRI_BEGIN:
            inside = True
            continue
        if s == NIRI_END:
            inside = False
            continue
        if not inside:
            out.append(line)
    return "".join(out)


def niri_autostart_enabled():
    path = niri_autostart_file()
    if not path:
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return False
    return any(line.strip() == NIRI_BEGIN for line in text.splitlines())


def _niri_validate(path):
    """Проверить конфиг через niri validate. (ok, сообщение об ошибке)."""
    exe = shutil.which("niri")
    if not exe:
        return True, ""
    try:
        r = subprocess.run([exe, "validate", "-c", path],
                           capture_output=True, text=True, timeout=25)
    except (OSError, subprocess.SubprocessError):
        return True, ""
    if r.returncode == 0:
        return True, ""
    msg = (r.stderr or r.stdout or "").strip()
    return False, msg[:600]


def set_niri_autostart(on):
    """Вписать/убрать блок автозапуска в конфиге niri. Возвращает bool."""
    path = niri_autostart_file()
    if not path:
        raise OSError("конфиг niri не найден: %s" % niri_config_path())
    with open(path, encoding="utf-8", errors="replace") as fh:
        old = fh.read()
    # Хвостовые переводы строк не трогаем: при выключении файл должен
    # восстановиться байт в байт, даже если он кончался пустой строкой.
    new = _strip_niri_block(old)
    if on:
        block = NIRI_BEGIN + "\n" + niri_spawn_line() + "\n" + NIRI_END + "\n"
        if not new.strip():
            new = block
        else:
            if not new.endswith("\n"):
                new += "\n"
            new = new + block
    if new == old:
        return bool(on)
    folder = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".zapret2-niri-", suffix=".kdl", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(new)
        ok, msg = _niri_validate(tmp)
        if not ok:
            raise OSError("niri не принял изменённый конфиг:\n%s" % msg)
        if old:
            backup = path + ".bak-zapret2-" + time.strftime("%Y%m%d-%H%M%S")
            with open(backup, "w", encoding="utf-8") as fh:
                fh.write(old)
            os.chmod(backup, 0o644)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return bool(on)


def autostart_location():
    """Где сейчас записан автозапуск (для сообщения в панели)."""
    if niri_autostart_enabled():
        return niri_autostart_file()
    return autostart_path()


def autostart_enabled():
    """Включён ли автозапуск: блок в конфиге niri или .desktop."""
    return niri_autostart_enabled() or os.path.isfile(autostart_path())


def _desktop_remove():
    try:
        os.unlink(autostart_path())
    except FileNotFoundError:
        pass


def _set_desktop_autostart(on):
    target = autostart_path()
    if not on:
        _desktop_remove()
        return False
    text = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Zapret2 Control\n"
        "Comment=Панель Zapret2 в лотке\n"
        "Exec=%s\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n" % autostart_command())
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".zapret2-autostart-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True


def set_autostart(on):
    """Включить/выключить автозапуск при входе.

    niri не читает XDG autostart: в сессии niri пишем spawn-at-startup в его
    конфиг (с бэкапом и проверкой niri validate). В остальных окружениях
    остаётся обычный .desktop.
    """
    if niri_autostart_file():
        if on:
            _desktop_remove()
            return set_niri_autostart(True)
        set_niri_autostart(False)
        _desktop_remove()
        return False
    return _set_desktop_autostart(on)


def pins_diff(pins):
    """Сравнить текущие закрепления со снимком: что появилось и что исчезло."""
    old = {p.get("host"): p for p in pins_snapshot()}
    cur = {p.get("host"): p for p in pins or []}
    added = [cur[h] for h in cur if h not in old]
    removed = [old[h] for h in old if h not in cur]
    changed = [cur[h] for h in cur if h in old and (
        old[h].get("raw") != cur[h].get("raw") or old[h].get("n") != cur[h].get("n"))]
    return {"added": added, "removed": removed, "changed": changed}
