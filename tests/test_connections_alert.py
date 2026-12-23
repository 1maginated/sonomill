r"""Roadmap 66, finding A1 (20 Dec 2026): Settings > Connections edits the same guard settings as Settings > Server config
(who may open the Admin tab, blocked logins, trusted proxies), so a change there from anywhere but the server PC alerts the
owner the same way, from one shared list (admin_alert.GUARD).
    python -m unittest tests.test_connections_alert -v
"""
import unittest
from unittest import mock

import tests.test_exposure_settings as T  # the Connections fixtures: a temp config.json and a clean environment
from tests.test_exposure_settings import P, X

import admin_alert
from panels import server_config


class _Sync:
    sent = []

    def __init__(self, target, args, daemon=None):
        self.args = args

    def start(self):
        _Sync.sent.append(self.args)


class ConnectionsAlert(T.Base):
    def setUp(self):
        super().setUp()
        _Sync.sent = []
        t = mock.patch.object(admin_alert.threading, "Thread", _Sync)
        t.start()
        self.addCleanup(t.stop)

    def save(self, changes, proxied):
        code, out = P.act("save", {"changes": changes, "confirmed": True}, T.Ctx(proxied=proxied))
        self.assertEqual(code, 200, out)

    def test_admin_changing_who_opens_the_admin_tab_alerts(self):
        self.save({"admin_web.access": "tailnet"}, proxied=True)
        self.assertEqual(len(_Sync.sent), 1)
        self.assertIn("admin_web.access", _Sync.sent[0][1])
        self.assertNotIn("tailnet", _Sync.sent[0][1].replace("a tailnet device", ""))   # names, never values

    def test_blocked_logins_and_trusted_proxies_alert(self):
        self.save({"listener_web.blocked_logins": ["kay"]}, proxied=True)
        self.save({"listener_web.trusted_proxies": ["loopback", "10.0.0.5"]}, proxied=True)
        self.assertEqual(len(_Sync.sent), 2)
        self.assertNotIn("kay", _Sync.sent[0][1].split(" changed ")[1])

    def test_ordinary_settings_and_the_server_pc_send_nothing(self):
        self.save({"listener_web.session_hours": 24}, proxied=True)
        self.save({"admin_web.access": "local"}, proxied=False)
        self.assertEqual(_Sync.sent, [])

    def test_one_list_for_both_screens(self):
        self.assertIs(server_config.GUARD, admin_alert.GUARD)
        guarded = [k for k in X.EDITABLE if admin_alert.is_guard(k)]
        self.assertEqual(sorted(guarded), ["admin_web.access", "admin_web.allow_ranges", "admin_web.require_two_step", "listener_web.blocked_logins",
                                           "listener_web.trusted_proxies"])


if __name__ == "__main__":
    unittest.main()
