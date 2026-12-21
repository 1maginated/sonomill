r"""Roadmap 66, findings A3 and A4 (20 Dec 2026): switching a safety net off, or letting Sonomill write into the owner's own
songs, from anywhere but the server PC alerts the owner (admin_alert.notify: who, what, from where, never a value).
    python -m unittest tests.test_safety_off_alerts -v
"""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent / "dashboard", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import admin_alert  # noqa: E402
import test_storage_settings as TS  # noqa: E402  (temp users.json and config.json)
import test_tag_others as TT  # noqa: E402  (a temp library with songs of the owner's own)


class Ctx(TS.Ctx):
    def __init__(self, local=False):
        super().__init__()
        self.is_local, self.proxied, self.user = local, not local, "owner" if local else "kay"


class _Sync:
    sent = []

    def __init__(self, target, args, daemon=None):
        self.args = args

    def start(self):
        _Sync.sent.append(self.args[1])


def _capture(test):
    _Sync.sent = []
    p = mock.patch.object(admin_alert.threading, "Thread", _Sync)
    p.start()
    test.addCleanup(p.stop)


class StorageAlerts(TS._Tmp):
    def setUp(self):
        super().setUp()
        _capture(self)

    def save(self, body, local=False):
        code, out = TS.P.act("save", dict(body, confirmed=True), Ctx(local))
        self.assertEqual(code, 200, out)

    def test_backups_off_alerts(self):
        self.save({"backup": {"enabled": False}})
        self.assertEqual(len(_Sync.sent), 1)
        self.assertIn("backups (switched off)", _Sync.sent[0])
        self.assertIn("kay", _Sync.sent[0])

    def test_fewer_backups_kept_alerts_without_numbers(self):
        self.save({"backup": {"keep": {"daily": 2, "weekly": 4, "monthly": 6}}})
        self.assertEqual(len(_Sync.sent), 1)
        self.assertIn("how many backups are kept (fewer)", _Sync.sent[0])
        self.assertNotIn("2", _Sync.sent[0])

    def test_storage_guard_off_alerts(self):
        self.save({"guard": {"enabled": False}})
        self.assertEqual(len(_Sync.sent), 1)
        self.assertIn("storage guard (switched off)", _Sync.sent[0])

    def test_turning_things_on_or_more_sends_nothing(self):
        self.save({"backup": {"keep": {"daily": 14, "weekly": 4, "monthly": 6}}})
        self.save({"guard": {"library": {"warn": 60, "stop": 10, "resume": 15}}})
        self.assertEqual(_Sync.sent, [])

    def test_nothing_from_the_server_pc(self):
        self.save({"backup": {"enabled": False}}, local=True)
        self.save({"guard": {"enabled": False}}, local=True)
        self.assertEqual(_Sync.sent, [])


class WriteIntoFilesAlert(TT._Tmp):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("panel_pipeline_alert", HERE.parent / "dashboard" / "panels" / "pipeline.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)
        self.P._own = lambda: TT.ownership
        self.song("My Albums", "a.mp3")
        p = mock.patch.object(self.P._sp, "LIB", self.lib)
        p.start()
        self.addCleanup(p.stop)
        _capture(self)

    def switch(self, value, local=False):
        code, out = self.P.act("tag_others", {"value": value, "confirmed": True}, Ctx(local))
        self.assertEqual(code, 200, out)

    def test_switching_on_alerts_once(self):
        self.switch("on")
        self.switch("on")                                    # nothing changed: no second alert
        self.assertEqual(len(_Sync.sent), 1)
        self.assertIn("Write tags into songs Sonomill didn't add", _Sync.sent[0])

    def test_switching_off_or_from_the_server_pc_sends_nothing(self):
        self.switch("on", local=True)
        self.switch("off")
        self.assertEqual(_Sync.sent, [])


if __name__ == "__main__":
    unittest.main()
