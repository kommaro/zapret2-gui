"""Вкладка «Диагностика»: выбор целей, проверка, счётчики ядра, проверка видео, отчёт."""
import datetime
import os
import re
import shutil
import subprocess

from PySide6 import QtCore, QtWidgets

from . import config_model, presets
from .common import Page, fit_table

# где запоминается выбор целей (QSettings)
SEL_KEY = "diag/selected"
CUSTOM_KEY = "diag/custom"
OK_CODES = ("200", "301", "302", "403")
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$")
IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")

ORIGIN_TXT = {"config": "из targets.conf", "preset": "готовый набор", "user": "свой"}


def curl_code(host, port, timeout=10):
    url = "https://%s/" % host if str(port) == "443" else "http://%s:%s/" % (host, port)
    try:
        p = subprocess.run(["curl", "-4", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
                            "--max-time", str(timeout), url],
                           capture_output=True, text=True, timeout=timeout + 8)
        return (p.stdout or "000").strip() or "000"
    except (OSError, subprocess.SubprocessError):
        return "000"


def read_sys(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def kernel_counters():
    out = {}
    snmp = read_sys("/proc/net/snmp")
    udp = [x for x in snmp.splitlines() if x.startswith("Udp:")]
    if len(udp) >= 2:
        keys = udp[0].split()[1:]
        vals = udp[1].split()[1:]
        out.update({"udp_" + k.lower(): v for k, v in zip(keys, vals)})
    netstat = read_sys("/proc/net/netstat")
    lines = netstat.splitlines()
    for i in range(0, len(lines) - 1, 2):
        if lines[i].startswith("IpExt:"):
            keys = lines[i].split()[1:]
            vals = lines[i + 1].split()[1:]
            out.update({"ipext_" + k.lower(): v for k, v in zip(keys, vals)})
    out["conntrack_count"] = read_sys("/proc/sys/net/netfilter/nf_conntrack_count")
    out["conntrack_max"] = read_sys("/proc/sys/net/netfilter/nf_conntrack_max")
    return out


def target_key(t):
    return "%s|%s|%s" % (t["name"], t["host"], str(t["port"]))


def split_host_port(text):
    """«https://store.steampowered.com/x?y» и «example.com:8443» -> (host, port)."""
    s = (text or "").strip().lower()
    if "//" in s:
        s = s.split("//", 1)[1]
    s = re.split(r"[/?#]", s, maxsplit=1)[0].strip(".")
    if not s:
        return None
    port = "443"
    if s.count(":") == 1:
        host, maybe_port = s.split(":", 1)
        if not maybe_port.isdigit() or not 0 < int(maybe_port) < 65536:
            return None
        s, port = host, maybe_port
    if not (HOST_RE.match(s) or IP_RE.match(s)):
        return None
    return s, port


def verdict_ok(target, code):
    """200/301/302/403 — точно ок; для info и baseline годится любой непустой ответ."""
    if code in OK_CODES:
        return True
    if not code or code == "000":
        return False
    if target.get("klass") in ("baseline", "info"):
        return True
    return str(code).startswith("2") or str(code).startswith("3")


# --- проверка видео (первые мегабайты потока YouTube) ---------------------

VIDEO_ID = "aqz-KE-bpKQ"          # заведомо длинный открытый ролик (Blender)
VIDEO_WANT = 3 * 1024 * 1024      # сколько байт просим у сервера видео
CONTROL_URL = "https://speed.cloudflare.com/__down?bytes=5000000"
CONTROL_WANT = 5000000            # столько же просим у обычной загрузки
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"

LEVEL_TXT = {
    "ok": "видео отдаётся целиком — ограничения на объём не видно",
    "bad": "обрыв на %s — соединение рвёт провайдер, обход тут не поможет",
    "fail": "сервер видео не ответил — поток не открылся",
    "none": "проверить видео не удалось",
}


class ProbeError(Exception):
    """Проверку видео выполнить нельзя: нет yt-dlp или не вышла ссылка на поток."""

    def __init__(self, msg, hint=""):
        super().__init__(msg)
        self.hint = hint


def human_size(n):
    n = float(n or 0)
    if n < 1024:
        return "%d байт" % n
    if n < 1024 * 1024:
        return "%.1f КБ" % (n / 1024.0)
    if n < 1024 * 1024 * 1024:
        return "%.1f МБ" % (n / 1048576.0)
    return "%.1f ГБ" % (n / 1073741824.0)


def url_host(url):
    m = re.match(r"^[a-z]+://([^/?#]+)", str(url or ""), re.I)
    return m.group(1).lower() if m else ""


def find_ytdlp():
    """Путь к yt-dlp: из PATH или из ~/.local/bin. None, если программы нет."""
    for cand in ("yt-dlp", os.path.expanduser("~/.local/bin/yt-dlp")):
        exe = shutil.which(cand)
        if exe:
            return exe
    return None


def video_url(video_id=VIDEO_ID, timeout=45):
    """Прямая ссылка на видеопоток: подпись к адресу умеет считать только yt-dlp."""
    exe = find_ytdlp()
    if not exe:
        raise ProbeError("не найден yt-dlp: без него не узнать адрес видеопотока",
                         "sudo pacman -S --needed yt-dlp")
    cmd = [exe, "-q", "--no-warnings", "--no-playlist",
           "-f", "bv*[height<=480]/b[height<=480]",
           "--get-url", "https://www.youtube.com/watch?v=%s" % video_id]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        raise ProbeError("yt-dlp не сработал: %s" % e)
    lines = [x.strip() for x in (p.stdout or "").splitlines() if x.strip()]
    if p.returncode != 0 or not lines:
        err = [x.strip() for x in (p.stderr or "").splitlines() if x.strip()]
        raise ProbeError("не удалось получить ссылку на поток: %s"
                         % (err[-1][:160] if err else "пустой ответ"))
    return lines[0]


def range_probe(url, want=VIDEO_WANT, timeout=45):
    """Скачать первые want байт http-ответа и вернуть размер, код и время."""
    out = {"bytes": 0, "code": "000", "seconds": 0.0, "speed": 0.0, "rc": 0, "err": ""}
    cmd = ["curl", "-4", "-sS", "-o", "/dev/null", "-m", str(timeout),
           "-H", "User-Agent: " + UA,
           "-H", "Range: bytes=0-%d" % (int(want) - 1),
           "-w", "%{http_code} %{size_download} %{time_total} %{speed_download}", url]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 15)
    except (OSError, subprocess.SubprocessError) as e:
        out["err"] = str(e)
        return out
    parts = (p.stdout or "").split()
    if len(parts) >= 4:
        out["code"] = parts[0]
        try:
            out["bytes"] = int(float(parts[1]))
            out["seconds"] = float(parts[2])
            out["speed"] = float(parts[3])
        except ValueError:
            pass
    out["rc"] = p.returncode
    err = [x.strip() for x in (p.stderr or "").splitlines() if x.strip()]
    out["err"] = err[-1] if err else ""
    return out


def video_level(res):
    """ok - скачалось сколько просили; bad - оборвалось на середине; fail/none - никак."""
    if res.get("error") and not res.get("probe"):
        return "none"
    got = int((res.get("probe") or {}).get("bytes") or 0)
    if got >= int(res.get("want") or VIDEO_WANT):
        return "ok"
    return "bad" if got > 0 else "fail"


def video_report(video_id=VIDEO_ID):
    """Всё, что нужно для вердикта: ролик + контрольная загрузка. Не падает."""
    res = {"video_id": video_id, "want": VIDEO_WANT, "control_want": CONTROL_WANT,
           "host": "", "error": "", "hint": "", "probe": None, "control": None}
    url = ""
    try:
        url = video_url(video_id)
    except ProbeError as e:
        res["error"] = str(e)
        res["hint"] = getattr(e, "hint", "")
    if url:
        res["host"] = url_host(url)
        res["probe"] = range_probe(url)
    res["control"] = range_probe(CONTROL_URL, CONTROL_WANT, timeout=30)
    return res


def format_video_report(res):
    """Строки отчёта для окошка на вкладке «Диагностика»."""
    want = int(res.get("want") or VIDEO_WANT)
    control_want = int(res.get("control_want") or CONTROL_WANT)
    probe = res.get("probe") or {}
    control = res.get("control") or {}
    lines = ["Проверка видео: первые %s ролика %s"
             % (human_size(want), res.get("video_id") or VIDEO_ID)]
    if res.get("host"):
        lines.append("Сервер: %s" % res["host"])
    if res.get("error"):
        lines.append("Не получилось: %s" % res["error"])
    if probe:
        lines.append("Получено: %s из %s за %.2f с (HTTP %s, %s/с)"
                     % (human_size(probe.get("bytes")), human_size(want),
                        float(probe.get("seconds") or 0.0), probe.get("code") or "000",
                        human_size(int(probe.get("speed") or 0))))
        if probe.get("err"):
            lines.append("Ответ curl: rc=%s, %s" % (probe.get("rc"), probe["err"][:140]))
    if control:
        ok = int(control.get("bytes") or 0) >= control_want * 9 // 10
        lines.append("Контроль (обычная загрузка, просили %s): получено %s за %.2f с — %s"
                     % (human_size(control_want), human_size(control.get("bytes")),
                        float(control.get("seconds") or 0.0),
                        "линия в порядке" if ok
                        else "тоже не скачалось, дело не только в видео"))
    level = video_level(res)
    text = LEVEL_TXT[level]
    if level == "bad":
        got = int(probe.get("bytes") or 0)
        lines.append("Вердикт: %s" % (text % human_size(got)))
        lines.append("Прикидка: %s — это около %d с видео в 1080p, поэтому ролик "
                     "и запинается." % (human_size(got), int(got * 8 / 5000000)))
    else:
        lines.append("Вердикт: %s" % text)
    if res.get("hint"):
        lines.append("Подсказка: %s — и нажмите «Проверить видео» ещё раз." % res["hint"])
    return lines


class DiagPage(Page):
    def __init__(self, win):
        super().__init__(win)
        self._mem = {}
        self._selected = set()
        self._targets = []

        sbox = self.box("Какие сайты проверять")
        hint = QtWidgets.QLabel(
            "Галочками отметьте сайты, которые нужно проверить, — остальные не трогаем. "
            "Выбор запоминается между запусками. «Отметить Steam» добавляет магазин, "
            "сообщество, API и CDN; Instagram можно просто снять с галочки.")
        hint.setWordWrap(True)
        sbox.layout().addWidget(hint)

        self.listw = QtWidgets.QListWidget()
        self.listw.setMinimumHeight(110)
        self.listw.setMaximumHeight(170)
        sbox.layout().addWidget(self.listw)

        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.b_all = QtWidgets.QPushButton("Отметить все")
        self.b_none = QtWidgets.QPushButton("Снять все")
        self.b_steam = QtWidgets.QPushButton("Отметить Steam")
        self.b_reload = QtWidgets.QPushButton("Обновить список")
        for b in (self.b_all, self.b_none, self.b_steam, self.b_reload):
            h.addWidget(b)
        h.addStretch(1)
        self.count_lbl = QtWidgets.QLabel("")
        h.addWidget(self.count_lbl)
        sbox.layout().addWidget(row)

        row2 = QtWidgets.QWidget()
        h2 = QtWidgets.QHBoxLayout(row2)
        h2.setContentsMargins(0, 0, 0, 0)
        h2.addWidget(QtWidgets.QLabel("Свой сайт:"))
        self.new_host = QtWidgets.QLineEdit()
        self.new_host.setPlaceholderText("например store.steampowered.com или example.com:8443")
        self.b_add = QtWidgets.QPushButton("Добавить в список")
        self.b_del = QtWidgets.QPushButton("Удалить из списка")
        h2.addWidget(self.new_host, 1)
        h2.addWidget(self.b_add)
        h2.addWidget(self.b_del)
        sbox.layout().addWidget(row2)

        rbox = self.box("Результат проверки")
        row3 = QtWidgets.QWidget()
        h3 = QtWidgets.QHBoxLayout(row3)
        h3.setContentsMargins(0, 0, 0, 0)
        self.b_run = QtWidgets.QPushButton("Проверить отмеченные")
        self.b_save = QtWidgets.QPushButton("Сохранить отчёт")
        h3.addWidget(self.b_run)
        h3.addWidget(self.b_save)
        h3.addStretch(1)
        rbox.layout().addWidget(row3)
        self.table = fit_table(QtWidgets.QTableWidget(), ["Цель", "Адрес", "Класс", "HTTP", "Вердикт"])
        rbox.layout().addWidget(self.table, 1)

        vbox = self.box("Проверка видео (YouTube)")
        vhint = QtWidgets.QLabel(
            "Скачивает первые 3 МБ видеопотока с сервера YouTube и смотрит, "
            "обрывается ли соединение на середине. Если видео рвётся на 2 МБ, "
            "а обычная загрузка идёт целиком - объём режет провайдер, "
            "и обход zapret тут не поможет. Нужен yt-dlp.")
        vhint.setWordWrap(True)
        vbox.layout().addWidget(vhint)
        self.b_video = QtWidgets.QPushButton("Проверить видео")
        self.b_video.setToolTip("Скачать первые 3 МБ видеопотока и сравнить "
                                "с обычной загрузкой")
        self.hrow(vbox, self.b_video, None)
        self.video = self.textview(vbox, 130)

        kbox = self.box("Счётчики ядра (растут при сбоях UDP/маршрутов)")
        self.kernel = self.textview(kbox, 120)

        self.b_run.clicked.connect(self.run)
        self.b_video.clicked.connect(self.check_video)
        self.b_save.clicked.connect(self.save)
        self.b_all.clicked.connect(self.check_all)
        self.b_none.clicked.connect(self.check_none)
        self.b_steam.clicked.connect(self.check_steam)
        self.b_reload.clicked.connect(self.reload_targets)
        self.b_add.clicked.connect(self.add_custom)
        self.b_del.clicked.connect(self.delete_custom)
        self.new_host.returnPressed.connect(self.add_custom)
        self.listw.itemChanged.connect(self._on_item_changed)

        self.refresh_targets()
        self.run()

    # --- запоминание выбора -------------------------------------------------

    def _settings(self):
        return getattr(self.win, "settings", None)

    def _load_list(self, key):
        s = self._settings()
        if s is None:
            return self._mem.get(key)
        try:
            if not s.contains(key):
                return None
            value = s.value(key)
        except (AttributeError, TypeError):
            return self._mem.get(key)
        if value is None:
            return None
        if isinstance(value, str):
            value = [value]
        try:
            return [str(x) for x in value]
        except TypeError:
            return None

    def _save_list(self, key, values):
        values = list(values)
        self._mem[key] = values
        s = self._settings()
        if s is None:
            return
        try:
            s.setValue(key, values)
            s.sync()
        except (AttributeError, TypeError):
            pass

    def _custom(self):
        out = []
        for line in self._load_list(CUSTOM_KEY) or []:
            parts = line.split("|")
            if len(parts) != 4 or not parts[1]:
                continue
            name, host, port, klass = parts
            out.append({"name": name or host, "host": host, "port": port or "443",
                        "klass": klass or "info"})
        return out

    # --- список целей -------------------------------------------------------

    def refresh_targets(self):
        targets = []
        seen = set()

        def add(t, origin):
            host = str(t.get("host") or "").strip()
            if not host:
                return
            port = str(t.get("port") or "443")
            if (host.lower(), port) in seen:
                return
            seen.add((host.lower(), port))
            targets.append({"name": str(t.get("name") or host), "host": host, "port": port,
                            "klass": str(t.get("klass") or "info"), "origin": origin})

        for t in config_model.read_targets():
            add(t, "config")
        for t in presets.STEAM_TARGETS:
            add(t, "preset")
        for t in self._custom():
            add(t, "user")

        stored = self._load_list(SEL_KEY)
        if stored is None:
            self._selected = {target_key(t) for t in targets if t["origin"] == "config"}
        else:
            self._selected = set(stored)
        self._targets = targets
        self._fill_list()
        self._save_selection()

    def _fill_list(self):
        self.listw.blockSignals(True)
        try:
            self.listw.clear()
            for t in self._targets:
                item = QtWidgets.QListWidgetItem(
                    "%s — %s:%s   [%s]" % (t["name"], t["host"], t["port"],
                                           ORIGIN_TXT.get(t["origin"], t["origin"])))
                item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(QtCore.Qt.CheckState.Checked if target_key(t) in self._selected
                                   else QtCore.Qt.CheckState.Unchecked)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, target_key(t))
                self.listw.addItem(item)
        finally:
            self.listw.blockSignals(False)
        self._update_count()

    def _update_count(self):
        self.count_lbl.setText("выбрано %d из %d" % (len(self._selected), len(self._targets)))

    def _save_selection(self):
        self._save_list(SEL_KEY, sorted(self._selected))
        self._update_count()

    def selected_targets(self):
        return [t for t in self._targets if target_key(t) in self._selected]

    def _on_item_changed(self, item):
        key = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if not key:
            return
        if item.checkState() == QtCore.Qt.CheckState.Checked:
            self._selected.add(key)
        else:
            self._selected.discard(key)
        self._save_selection()

    # --- кнопки выбора ------------------------------------------------------

    def check_all(self):
        self._selected = {target_key(t) for t in self._targets}
        self._fill_list()
        self._save_selection()
        self.win.set_status("отмечены все сайты: %d" % len(self._targets))

    def check_none(self):
        self._selected = set()
        self._fill_list()
        self._save_selection()
        self.win.set_status("все галочки сняты — проверять нечего")

    def check_steam(self):
        keys = {target_key(t) for t in self._targets if t["origin"] == "preset"}
        if not keys:
            self.win.set_status("в списке нет готовых целей Steam")
            return
        self._selected |= keys
        self._fill_list()
        self._save_selection()
        self.win.set_status("отмечены цели Steam: %d (магазин, сообщество, API, CDN)" % len(keys))

    def reload_targets(self):
        self.refresh_targets()
        self.win.set_status("список целей обновлён: %d" % len(self._targets))

    def add_custom(self):
        parsed = split_host_port(self.new_host.text())
        if not parsed:
            self.win.set_status("введите адрес сайта, например store.steampowered.com")
            return
        host, port = parsed
        for t in self._targets:
            if t["host"].lower() == host and str(t["port"]) == port:
                self._selected.add(target_key(t))
                self._fill_list()
                self._save_selection()
                self.new_host.clear()
                self.win.set_status("этот сайт уже в списке — отметил галочкой: %s:%s" % (host, port))
                return
        self._save_list(CUSTOM_KEY, [
            "%s|%s|%s|%s" % (host, host, port, "info")] + [
            "%s|%s|%s|%s" % (t["name"], t["host"], t["port"], t["klass"]) for t in self._custom()])
        new = {"name": host, "host": host, "port": port, "klass": "info", "origin": "user"}
        self._targets.append(new)
        self._selected.add(target_key(new))
        self.new_host.clear()
        self._fill_list()
        self._save_selection()
        self.win.set_status("добавлен сайт: %s:%s" % (host, port))

    def delete_custom(self):
        chosen = [t for t in self.selected_targets() if t["origin"] == "user"]
        if not chosen:
            self.win.set_status("удалить можно только свои сайты: отметьте добавленный вами сайт")
            return
        drop = {(t["host"].lower(), str(t["port"])) for t in chosen}
        keep = [t for t in self._custom()
                if (t["host"].lower(), str(t["port"])) not in drop]
        self._save_list(CUSTOM_KEY, ["%s|%s|%s|%s" % (t["name"], t["host"], t["port"], t["klass"])
                                     for t in keep])
        self._selected -= {target_key(t) for t in chosen}
        self._targets = [t for t in self._targets if t not in chosen]
        self._fill_list()
        self._save_selection()
        self.win.set_status("удалено своих сайтов: %d" % len(chosen))

    # --- проверка -----------------------------------------------------------

    def run(self):
        targets = self.selected_targets()
        if not targets:
            self.table.setRowCount(0)
            self.win.set_status("не выбрано ни одной цели — отметьте сайты в списке выше")
            return

        def work():
            rows = []
            for t in targets:
                code = curl_code(t["host"], t["port"])
                rows.append((t, code, verdict_ok(t, code)))
            return rows, kernel_counters()

        def done(res):
            rows, counters = res
            self.table.setRowCount(len(rows))
            for i, (t, code, ok) in enumerate(rows):
                self.table.setItem(i, 0, QtWidgets.QTableWidgetItem(t["name"]))
                self.table.setItem(i, 1, QtWidgets.QTableWidgetItem("%s:%s" % (t["host"], t["port"])))
                self.table.setItem(i, 2, QtWidgets.QTableWidgetItem(t["klass"]))
                self.table.setItem(i, 3, QtWidgets.QTableWidgetItem(code))
                verdict = "ок" if ok else ("МОЛЧИТ" if code == "000" else "код %s" % code)
                self.table.setItem(i, 4, QtWidgets.QTableWidgetItem(verdict))
            self.table.resizeColumnsToContents()
            keys = ["udp_rcvbuferrors", "udp_sndbuferrors", "udp_inerrors",
                    "ipext_innoroutes", "ipext_ecn", "conntrack_count", "conntrack_max"]
            self.kernel.setPlainText("\n".join("%-22s %s" % (k, counters.get(k, "—")) for k in keys))
            bad = [t["name"] for t, _code, ok in rows if not ok]
            if bad:
                self.win.set_status("проверено %d, не отвечают: %s"
                                    % (len(rows), ", ".join(bad[:8])))
            else:
                self.win.set_status("проверено %d — все сайты отвечают" % len(rows))

        self.bg(work, done, "проверяю сайты…")

    # --- проверка видео -----------------------------------------------------

    def check_video(self):
        """Скачать кусок потока и контрольную загрузку в фоне, показать вердикт."""
        def done(res):
            text = "\n".join(format_video_report(res))
            self.video.setPlainText(text)
            verdict = [x for x in text.splitlines() if x.startswith("Вердикт")]
            self.win.set_status(verdict[-1] if verdict else "проверка видео закончена")

        self.bg(video_report, done, "качаю видео и проверяю…")

    def report_text(self):
        lines = ["# Отчёт Zapret2 Control", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ""]
        lines.append("## Проверка сайтов")
        lines.append("Проверялось целей: %d" % self.table.rowCount())
        for r in range(self.table.rowCount()):
            cells = [self.table.item(r, c).text() if self.table.item(r, c) else ""
                     for c in range(self.table.columnCount())]
            lines.append(" | ".join(cells))
        lines += ["", "## Счётчики ядра", self.kernel.toPlainText(), ""]
        video = self.video.toPlainText().strip()
        if video:
            lines += ["", "## Проверка видео", video, ""]
        return "\n".join(lines)

    def save(self):
        default = os.path.join(os.path.expanduser("~"), "zapret-report-%s.txt"
                               % datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Куда сохранить отчёт", default,
                                                        "Текст (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.report_text())
            self.win.set_status("отчёт сохранён: %s" % path)
        except OSError as e:
            self.win.fail("не удалось сохранить: %s" % e)
