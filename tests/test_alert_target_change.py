r"""Roadmap 66, finding A2 (20 Dec 2026): changing or removing an alert target from anywhere but the server PC sends one
alert to the targets as they were before the change, so another admin can't silence the owner's phone unseen.
    python -m unittest tests.test_alert_target_change -v
"""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for p in (ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import admin_alert  # noqa: E402
from sonomill.core import sonokeys as K  # noqa: E402

OLD = "https://ntfy.sh/sonomill-owner-k3x9"
NEW = "https://ntfy.sh/sonomill-other-q7z2"
HOOK = "https://discord.com/api/webhooks/1/owner-hook"


class Ctx:
    def __init__(self, is_local=False, proxied=False, user="owner"):
        self.is_local, self.is_tailnet, self.proxied, self.user, self.logs = is_local, True, proxied, user, []

    def need_confirm(self, body, sentence):
        return None

    def log(self, msg):
        self.logs.append(msg)


ADMIN = dict(proxied=True, user="kay")
LOCAL = dict(is_local=True)


class _SyncThread:
    sent = []

    def __init__(self, target, args, daemon=None):
        self.args = args

    def start(self):
        _SyncThread.sent.append(self.args)


class AlertTargetChange(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.dir = Path(td.name)
        self.cfg = self.dir / "config.json"
        self.cfg.write_text("{}", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("SONO_")}
        env.update(SONO_CONFIG=str(self.cfg), SONO_KEYS_FILE=str(self.dir / "keys.secrets.json"))
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(K, "_nav", return_value=self.dir)):
            p.start()
            self.addCleanup(p.stop)
        import keys as P
        self.P = P
        p = mock.patch.object(P, "_cfg_path", return_value=self.cfg)
        p.start()
        self.addCleanup(p.stop)
        _SyncThread.sent = []
        t = mock.patch.object(admin_alert.threading, "Thread", _SyncThread)
        t.start()
        self.addCleanup(t.stop)
        K.set_value("ntfy_url", OLD)

    def act(self, action, body, who):
        code, res = self.P.act(action, body, Ctx(**who))
        self.assertEqual(code, 200, res)
        return res

    def test_admin_changing_the_topic_tells_the_old_topic(self):
        self.act("set", {"id": "ntfy_url", "value": NEW}, ADMIN)
        self.assertEqual(K.get("ntfy_url"), NEW)
        self.assertEqual(len(_SyncThread.sent), 1)
        title, text, targets = _SyncThread.sent[0]
        self.assertEqual(targets["ntfy"], OLD)                 # the phone that was getting alerts
        self.assertIn("kay", text)
        self.assertIn("Phone alerts", text)
        for secret in (OLD, NEW, "k3x9", "q7z2"):
            self.assertNotIn(secret, text)

    def test_admin_removing_the_topic_tells_the_old_topic(self):
        self.act("clear", {"id": "ntfy_url", "confirmed": True}, ADMIN)
        self.assertFalse(K.get("ntfy_url"))
        self.assertEqual(len(_SyncThread.sent), 1)
        self.assertEqual(_SyncThread.sent[0][2]["ntfy"], OLD)

    def test_webhook_and_heartbeat_changes_count_too(self):
        K.set_value("alert_webhook_url", HOOK)
        self.act("set", {"id": "alert_webhook_url", "value": "https://discord.com/api/webhooks/2/other"}, ADMIN)
        self.act("set", {"id": "heartbeat_url", "value": "https://hc-ping.com/abc"}, ADMIN)
        self.assertEqual(len(_SyncThread.sent), 2)
        self.assertEqual(_SyncThread.sent[0][2]["webhook"], HOOK)
        self.assertEqual(_SyncThread.sent[1][2]["ntfy"], OLD)

    def test_nothing_from_the_server_pc(self):
        self.act("set", {"id": "ntfy_url", "value": NEW}, LOCAL)
        self.assertEqual(_SyncThread.sent, [])

    def test_nothing_when_the_value_is_the_same(self):
        self.act("set", {"id": "ntfy_url", "value": OLD}, ADMIN)
        self.assertEqual(_SyncThread.sent, [])

    def test_nothing_when_there_were_no_targets(self):
        K.clear("ntfy_url")
        self.act("set", {"id": "ntfy_url", "value": NEW}, ADMIN)
        self.assertEqual(_SyncThread.sent, [])

    def test_other_keys_unchanged(self):
        self.act("set", {"id": "lastfm_api_key", "value": "0123456789abcdef0123456789abcdef"}, ADMIN)
        self.assertEqual(_SyncThread.sent, [])

    def test_send_goes_to_the_given_targets(self):
        got = []
        fake = mock.Mock(send=lambda t, *a: got.append(t), targets=lambda: {"ntfy": NEW})
        with mock.patch.dict(sys.modules, {"sonomill.ops.health_alerts": fake}), \
                mock.patch("sonomill.ops.health_alerts", fake, create=True):
            import sonomill.ops
            with mock.patch.object(sonomill.ops, "health_alerts", fake, create=True):
                admin_alert._send("t", "x", {"ntfy": OLD})
                admin_alert._send("t", "x")
        self.assertEqual(got, [{"ntfy": OLD}, {"ntfy": NEW}])


if __name__ == "__main__":
    unittest.main()
