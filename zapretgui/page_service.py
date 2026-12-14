"""Вкладка «Сервис»: состояние, запуск/остановка, nftables."""
import datetime

from PySide6 import QtWidgets

from . import priv
from .common import Page

# действие: (кнопка, что делаю, что получилось, ожидаемое состояние systemd)
ACTIONS = {
    "start": ("Запустить", "запускаю", "Служба zapret2 запущена.", "active"),
    "stop": ("Остановить", "останавливаю", "Служба zapret2 остановлена.", "inactive"),
    "restart": ("Перезапустить", "перезапускаю", "Служба zapret2 перезапущена.", "active"),
    "enable": ("Включить автозапуск", "включаю автозапуск",
               "Автозапуск при загрузке включён.", ""),
    "disable": ("Выключить автозапуск", "выключаю автозапуск",
                "Автозапуск при загрузке выключен.", ""),
}
# как спросить подтверждение (только там, где рвётся интернет)
CONFIRM = {"stop": "остановить", "restart": "перезапустить"}
# как сказать о неудаче
FAILED = {"start": "запустить службу", "stop": "остановить службу",
          "restart": "перезапустить службу", "enable": "включить автозапуск",
          "disable": "выключить автозапуск"}


class ServicePage(Page):
    def __init__(self, win):
        super().__init__(win)
        box = self.box("Состояние zapret2")
        self.lbl = QtWidgets.QLabel("…")
        self.lbl.setWordWrap(True)
        box.layout().addWidget(self.lbl)

        btns = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(btns)
        h.setContentsMargins(0, 0, 0, 0)
        self.b_refresh = QtWidgets.QPushButton("Обновить")
        self.b_start = QtWidgets.QPushButton("Запустить")
        self.b_stop = QtWidgets.QPushButton("Остановить")
        self.b_restart = QtWidgets.QPushButton("Перезапустить")
        self.b_enable = QtWidgets.QPushButton("Автозапуск: вкл")
        self.b_disable = QtWidgets.QPushButton("Автозапуск: выкл")
        for b in (self.b_refresh, self.b_start, self.b_stop,
                  self.b_restart, self.b_enable, self.b_disable):
            h.addWidget(b)
        h.addStretch(1)
        box.layout().addWidget(btns)

        self.b_refresh.clicked.connect(self.refresh)
        self.b_start.clicked.connect(lambda: self.action("start"))
        self.b_stop.clicked.connect(lambda: self.action("stop"))
        self.b_restart.clicked.connect(lambda: self.action("restart"))
        self.b_enable.clicked.connect(lambda: self.action("enable"))
        self.b_disable.clicked.connect(lambda: self.action("disable"))

        logbox = self.box("Результат")
        self.log = self.textview(logbox)
        self.refresh()

    def refresh(self):
        def work():
            return priv.call("status", timeout=60)

        def done(st):
            if not st or not st.get("ok"):
                self.lbl.setText("не удалось получить состояние: %s"
                                 % (st or {}).get("error", "нет ответа"))
                return
            nft = st.get("nft")
            if nft is True:
                nft_s = "таблица inet zapret2 на месте"
            elif nft is False:
                nft_s = "<b style='color:#c00'>таблица inet zapret2 НЕ найдена</b>"
            else:
                nft_s = "не проверено (нужен root): %s" % (st.get("nft_error") or "")[:80]
            self.lbl.setText(
                "<table cellspacing=6>"
                "<tr><td><b>Служба</b></td><td>%s / %s</td></tr>"
                "<tr><td><b>Запущена с</b></td><td>%s</td></tr>"
                "<tr><td><b>PID</b></td><td>%s</td></tr>"
                "<tr><td><b>nftables</b></td><td>%s</td></tr>"
                "<tr><td><b>Профилей desync</b></td><td>%s</td></tr>"
                "<tr><td><b>TCP порты</b></td><td>%s</td></tr>"
                "<tr><td><b>UDP порты</b></td><td>%s</td></tr>"
                "<tr><td><b>Режим</b></td><td>%s, fwtype=%s</td></tr>"
                "<tr><td><b>Файл конфига</b></td><td>%s байт</td></tr>"
                "</table>" % (
                    st.get("active"), st.get("enabled"), st.get("since") or "—",
                    st.get("pid") or "—", nft_s, st.get("profiles"),
                    st.get("ports_tcp"), st.get("ports_udp"),
                    st.get("mode_filter"), st.get("fwtype"), st.get("config_size")))
            self.win.set_status("состояние обновлено")

        self.bg(work, done, "читаю состояние…")

    def action(self, what):
        info = ACTIONS.get(what)
        if info is None:
            self.win.set_status("неизвестное действие: %s" % what)
            return
        if what in CONFIRM:
            ans = QtWidgets.QMessageBox.question(
                self, "Подтверждение",
                "Точно %s службу zapret2? На несколько секунд интернет может прерваться."
                % CONFIRM[what])
            if ans != QtWidgets.QMessageBox.StandardButton.Yes:
                return

        def work():
            return self.win.root_call("svc", what)

        def done(res):
            res = res or {}
            ok = bool(res.get("ok"))
            stamp = datetime.datetime.now().strftime("%H:%M:%S")
            if ok:
                line = "[%s] %s" % (stamp, info[2])
                expect = info[3]
                active = str(res.get("active") or "").strip()
                if expect and active and active != expect:
                    line += " systemd сообщает: %s." % active
                self.win.set_status(info[2])
            else:
                err = str(res.get("error") or "").strip() or "нет ответа хелпера"
                line = "[%s] Не удалось %s: %s" % (stamp, FAILED.get(what, what), err[:300])
                self.win.set_status("не удалось %s" % FAILED.get(what, what))
            self.log.appendPlainText(line)
            self.refresh()

        self.bg(work, done, "%s службу zapret2…" % info[1])
