"""Вкладка «Конфиг»: правка файла с проверкой, бэкапом и автооткатом."""
import os

from PySide6 import QtGui, QtWidgets

from . import config_model, priv
from .common import MONO, Page


class ConfigPage(Page):
    def __init__(self, win):
        super().__init__(win)
        self.path = config_model.CONFIG

        info = QtWidgets.QLabel(
            "Файл: <code>%s</code>. Кнопка «Применить» сначала проверяет синтаксис и "
            "аргументы nfqws2, делает бэкап, перезапускает службу и проверяет доступ к "
            "сайтам. Если доступ сломался — конфиг автоматически вернётся назад." % self.path)
        info.setWordWrap(True)
        self.vbox.addWidget(info)

        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.b_reload = QtWidgets.QPushButton("Обновить с диска")
        self.b_check = QtWidgets.QPushButton("Проверить")
        self.b_diff = QtWidgets.QPushButton("Показать diff")
        self.b_apply = QtWidgets.QPushButton("Применить")
        self.b_backups = QtWidgets.QPushButton("Бэкапы / откат")
        for b in (self.b_reload, self.b_check, self.b_diff, self.b_apply, self.b_backups):
            h.addWidget(b)
        h.addStretch(1)
        self.vbox.addWidget(row)

        self.editor = QtWidgets.QPlainTextEdit()
        self.editor.setFont(MONO)
        self.editor.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.vbox.addWidget(self.editor, 1)

        self.result = QtWidgets.QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setFont(MONO)
        self.result.setMaximumHeight(160)
        self.vbox.addWidget(self.result)

        self.b_reload.clicked.connect(self.reload)
        self.b_check.clicked.connect(self.check)
        self.b_diff.clicked.connect(self.show_diff)
        self.b_apply.clicked.connect(self.apply)
        self.b_backups.clicked.connect(self.backups)
        self.reload()

    def reload(self):
        try:
            self.editor.setPlainText(config_model.read_text(self.path))
            ok, size = config_model.roundtrip_ok(self.path)
            self.log("прочитано %s байт; проверка целостности: %s"
                     % (size, "ok" if ok else "ФАЙЛ ИСКАЖАЕТСЯ"))
        except OSError as e:
            self.log("не читается: %s" % e)

    def log(self, text):
        self.result.appendPlainText(text)

    def current(self):
        return self.editor.toPlainText()

    def check(self):
        text = self.current()

        def work():
            return self.win.root_call("dryrun", stdin_text=text)

        def done(res):
            if res.get("ok"):
                self.log("ПРОВЕРКА ОК: nfqws2 подтвердил параметры (конфиг НЕ применён)")
            else:
                self.log("ПРОВЕРКА НЕ ПРОЙДЕНА: " + str(res.get("detail") or res.get("error")))
            self.win.set_status("проверка выполнена")

        self.bg(work, done, "проверяю аргументы nfqws2…")

    def show_diff(self):
        try:
            disk = config_model.read_text(self.path)
        except OSError as e:
            self.log("не читается: %s" % e)
            return
        d = config_model.diff_text(disk, self.current(), os.path.basename(self.path))
        if not d:
            self.log("изменений нет — редактор совпадает с файлом на диске")
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Изменения конфига")
        dlg.resize(900, 600)
        lay = QtWidgets.QVBoxLayout(dlg)
        view = QtWidgets.QPlainTextEdit(dlg)
        view.setReadOnly(True)
        view.setFont(MONO)
        view.setPlainText(d)
        lay.addWidget(view)
        btn = QtWidgets.QPushButton("Закрыть", dlg)
        btn.clicked.connect(dlg.accept)
        lay.addWidget(btn)
        dlg.exec()

    def apply(self):
        text = self.current()
        if "NFQWS2_OPT=" not in text:
            QtWidgets.QMessageBox.warning(self, "Отказ",
                                          "В тексте нет NFQWS2_OPT — это не конфиг zapret2.")
            return
        ok = QtWidgets.QMessageBox.question(
            self, "Применить конфиг?",
            "Будет создан бэкап и перезапущена служба zapret2.\n"
            "Если сайты перестанут открываться — конфиг вернётся автоматически.\n\nПродолжить?")
        if ok != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        def work():
            return self.win.root_call("apply", stdin_text=text, timeout=420)

        def done(res):
            if res.get("ok"):
                h = res.get("health") or {}
                self.log("ПРИМЕНЕНО. бэкап: %s; youtube=%s discord=%s"
                         % (res.get("backup"), h.get("youtube"), h.get("discord")))
                self.win.set_status("конфиг применён")
            else:
                self.log("НЕ ПРИМЕНЕНО: %s" % res.get("error"))
                if res.get("reverted"):
                    h = res.get("health_after_revert") or {}
                    self.log("выполнен автоматический откат к %s; youtube=%s discord=%s"
                             % (res.get("backup"), h.get("youtube"), h.get("discord")))
                if res.get("detail"):
                    self.log(str(res["detail"])[-1500:])
                QtWidgets.QMessageBox.warning(self, "Не применено",
                                              str(res.get("error") or "см. лог ниже"))
                self.reload()

        self.bg(work, done, "применяю: проверка → бэкап → перезапуск → проверка сайтов…")

    def backups(self):
        def work():
            return self.win.root_call("list-backups")

        def done(res):
            items = res.get("items") or []
            if not items:
                self.log("бэкапов нет")
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("Бэкапы конфига")
            dlg.resize(560, 420)
            lay = QtWidgets.QVBoxLayout(dlg)
            lst = QtWidgets.QListWidget(dlg)
            for it in items:
                lst.addItem("%s   (%s байт, %s)" % (it["name"], it["size"], it["mtime"]))
            lay.addWidget(lst)
            row = QtWidgets.QHBoxLayout()
            b_roll = QtWidgets.QPushButton("Откатить выбранный", dlg)
            b_close = QtWidgets.QPushButton("Закрыть", dlg)
            row.addWidget(b_roll)
            row.addStretch(1)
            row.addWidget(b_close)
            lay.addLayout(row)
            b_close.clicked.connect(dlg.reject)

            def roll():
                cur = lst.currentRow()
                if cur < 0:
                    return
                name = items[cur]["name"]
                if QtWidgets.QMessageBox.question(
                        dlg, "Откат", "Вернуть конфиг из %s?" % name
                ) != QtWidgets.QMessageBox.StandardButton.Yes:
                    return
                dlg.accept()

                def work2():
                    return self.win.root_call("rollback", name, timeout=300)

                def done2(res):
                    self.log("откат: %s" % res)
                    self.reload()

                self.bg(work2, done2, "откатываю…")

            b_roll.clicked.connect(roll)
            dlg.exec()

        self.bg(work, done, "читаю список бэкапов…")
