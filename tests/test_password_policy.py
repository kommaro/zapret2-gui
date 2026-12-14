#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка политики пароля: панель не должна сама загонять вход в блокировку.

pam_faillock по умолчанию: 3 неверных пароля -> вход заблокирован на 10 минут
для всей системы. Поэтому root_call обязан делать РОВНО одну попытку на
действие, а после третьей неудачи - переходить в AccountLocked без запроса.
"""
import os
import sys
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

try:
    from PySide6 import QtWidgets
    from zapretgui import priv
    from zapretgui.app import MainWindow
    HAVE_QT = True
except Exception:                                    # нет PySide6 - тест не наш
    HAVE_QT = False


class ClassifyTest(unittest.TestCase):
    def test_lockout_text(self):
        self.assertEqual(priv.classify("sudo: Account locked due to 3 failed logins"),
                         "locked")

    def test_bad_password_text(self):
        self.assertEqual(priv.classify("Sorry, try again."), "badpw")

    def test_password_required_is_not_a_fail(self):
        # sudo -n без пароля: попытка ещё не сделана, считать нечего
        self.assertEqual(priv.classify("sudo: a password is required"), "")


@unittest.skipUnless(HAVE_QT, "PySide6 не установлен")
class RetryPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.win = MainWindow()
        self.seen = []
        self.pw = "bad"
        self.orig_call = priv.call
        priv.call = self._fake
        self.win.ask_password = lambda hint="": self.pw

    def tearDown(self):
        priv.call = self.orig_call
        self.win.deleteLater()

    def _fake(self, cmd, *a, **kw):
        pw = kw.get("password")
        self.seen.append(pw)
        if pw is None:
            raise priv.NeedSudoPassword("sudo: a password is required")
        if pw == "good":
            return {"ok": True, "cmd": cmd}
        raise priv.NeedSudoPassword("неверный пароль")

    def test_two_failures_are_soft(self):
        for i in (1, 2):
            with self.assertRaises(priv.NeedSudoPassword) as cm:
                self.win.root_call("apply")
            self.assertNotIsInstance(cm.exception, priv.AccountLocked)
            self.assertIn("попыт", str(cm.exception))
            self.assertEqual(self.win._pw_fails, i)

    def test_third_failure_locks_and_stops_asking(self):
        for _ in range(2):
            with self.assertRaises(priv.NeedSudoPassword):
                self.win.root_call("apply")
        with self.assertRaises(priv.AccountLocked):
            self.win.root_call("apply")
        self.assertEqual(self.win._pw_fails, 3)
        self.seen.clear()
        with self.assertRaises(priv.AccountLocked):
            self.win.root_call("apply")
        # дальше только безпарольная проба: ни одного пароля не отправлено
        self.assertEqual(self.seen, [None])

    def test_good_password_is_cached_and_resets_counter(self):
        self.pw = "good"
        self.assertTrue(self.win.root_call("apply")["ok"])
        self.assertTrue(self.win.root_call("apply")["ok"])
        self.assertEqual(self.seen, [None, "good", "good"])
        self.assertEqual(self.win._pw_fails, 0)

    def test_gui_invoke_from_worker_thread(self):
        box = {}

        def work():
            try:
                box["v"] = self.win.gui_invoke(lambda: "из-gui")
            except BaseException as e:               # noqa: BLE001
                box["e"] = e

        t = threading.Thread(target=work, daemon=True)
        t.start()
        deadline = time.time() + 20
        while t.is_alive() and time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertFalse(t.is_alive(), "gui_invoke завис")
        self.assertEqual(box.get("v"), "из-gui")


if __name__ == "__main__":
    unittest.main(verbosity=2)
