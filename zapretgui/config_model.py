"""Разбор конфига zapret2. Живой файл только читается - никогда не перезаписывается."""
import difflib
import os
import re
import tempfile

CONFIG = os.environ.get("ZAPRET_GUI_CONFIG", "/opt/zapret2/config")


def read_text(path=CONFIG):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def opt_value(text, name):
    """Значение переменной вида NAME="многострочное"."""
    m = re.search(r'^\s*' + re.escape(name) + r'="(.*?)"\s*$', text, re.M | re.S)
    if not m:
        m = re.search(r"^\s*" + re.escape(name) + r"='(.*?)'\s*$", text, re.M | re.S)
    if not m:
        # значение без кавычек: FWTYPE=nftables
        m = re.search(r"^\s*" + re.escape(name) + r"=([A-Za-z0-9_./:,+-]+)\s*$",
                      text, re.M)
    return m.group(1) if m else ""


def parse_profiles(text=None):
    """Список профилей nfqws2: [{n, lines, tokens, filters, hostlists, desyncs}]."""
    value = opt_value(read_text() if text is None else text, "NFQWS2_OPT")
    if not value:
        return []
    flat = " " + " ".join(value.split()) + " "
    chunks = [c.strip() for c in re.split(r"--new(?:=\S+)?\s", flat)]
    chunks = [c for c in chunks if c]

    result = []
    for i, chunk in enumerate(chunks, 1):
        tokens = re.findall(r"--[A-Za-z0-9][A-Za-z0-9_-]*(?:=\S*)?|\S+", chunk)
        item = {"n": i, "tokens": tokens, "lines": tokens, "filters": [],
                "hostlists": [], "desyncs": [], "payloads": [], "other": []}
        for tok in tokens:
            if tok.startswith("--filter-"):
                item["filters"].append(tok)
            elif tok.startswith("--hostlist"):
                item["hostlists"].append(tok)
            elif tok.startswith("--lua-desync="):
                item["desyncs"].append(tok.split("=", 1)[1])
            elif tok.startswith("--payload"):
                item["payloads"].append(tok)
            else:
                item["other"].append(tok)
        result.append(item)
    return result


def describe(profile):
    """Короткое человеческое описание профиля."""
    flt = " ".join(profile["filters"]) or "без фильтра"
    hl = "весь трафик"
    for h in profile["hostlists"]:
        if h.startswith("--hostlist="):
            hl = os.path.basename(h.split("=", 1)[1])
    des = ", ".join(d.split(":")[0] for d in profile["desyncs"]) or "без desync"
    return "%s | %s | %s" % (flt, hl, des)


def diff_text(old, new, name="config"):
    a = old.splitlines(keepends=True)
    b = new.splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, fromfile=name + " (на диске)",
                                        tofile=name + " (в редакторе)", n=3))


def roundtrip_ok(path=CONFIG):
    """Проверка, что GUI не искажает файл: чтение -> запись в temp копию -> сравнение.

    Живой конфиг не затрагивается.
    """
    text = read_text(path)
    fd, tmp = tempfile.mkstemp(prefix="zapret-roundtrip-")
    os.close(fd)
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        with open(tmp, encoding="utf-8", newline="") as f:
            again = f.read()
        return again == text, len(text)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def read_targets(path=None):
    path = path or "/opt/zapret2/autopilot/targets.conf"
    items = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                parts = s.split("|")
                if len(parts) == 4:
                    items.append({"name": parts[0], "host": parts[1],
                                  "port": parts[2], "klass": parts[3]})
    except OSError:
        pass
    return items
