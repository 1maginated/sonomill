"""15 Dec 2026: alerts record whether they actually went through. health_alerts notes the last result per target (ntfy,
webhook, check-in) in digest/alerts-delivery.json; Settings > Alerts, the health checks and Get started read it. Before this,
the dashboard only knew that an address was set, and a failed send went to the console alone."""
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.settings import admin_setup  # noqa: E402
from sonomill.ops import feedhealth  # noqa: E402
from sonomill.ops import health_alerts as H  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_alert_settings_delivery", ROOT / "dashboard" / "panels" / "alert_settings.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

NODE = shutil.which("node")
PAGE = ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "alertsettings.js"
TARGETS = {"ntfy": "https://ntfy.sh/secret-topic", "webhook": "https://discord.com/api/webhooks/1/secret", "heartbeat": None}


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        p = mock.patch.object(H, "DELIVERY", Path(self.dir.name) / "digest" / "alerts-delivery.json")
        p.start()
        self.addCleanup(p.stop)


def http_error(code):
    return urllib.error.HTTPError("https://ntfy.sh/x", code, "no", {}, None)


class RecordTest(_Tmp):
    def test_send_records_each_target_on_its_own(self):
        def post(url, data, headers, timeout=15):
            if "discord" in url:
                raise http_error(403)
            return 200
        with mock.patch.object(H, "_post", side_effect=post), mock.patch("sys.stderr"):
            self.assertEqual(H.send(TARGETS, "t", "x"), 1)
        d = H.delivery()
        self.assertTrue(d["ntfy"]["ok_at"])
        self.assertNotIn("fail_at", d["ntfy"])
        self.assertTrue(d["webhook"]["fail_at"])
        self.assertEqual(d["webhook"]["why"], "it refused the message")

    def test_file_holds_no_address(self):
        with mock.patch.object(H, "_post", side_effect=http_error(404)), mock.patch("sys.stderr"):
            H.send(TARGETS, "t", "x")
        text = H.DELIVERY.read_text(encoding="utf-8")
        self.assertNotIn("secret", text)
        self.assertNotIn("http", text)

    def test_heartbeat_records_too(self):
        class R:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        with mock.patch("urllib.request.urlopen", return_value=R()):
            self.assertEqual(H.heartbeat("https://hc-ping.com/abc"), 200)
        self.assertTrue(H.delivery()["heartbeat"]["ok_at"])
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")), mock.patch("sys.stderr"):
            self.assertIsNone(H.heartbeat("https://hc-ping.com/abc"))
        self.assertEqual(H.delivery()["heartbeat"]["why"], "it couldn't be reached")

    def test_reasons_are_plain(self):
        self.assertEqual(H._why(http_error(401)), "it refused the sign-in")
        self.assertEqual(H._why(http_error(500)), "it answered with error 500")
        self.assertEqual(H._why(TimeoutError()), "it didn't answer in time")
        self.assertEqual(H._why(urllib.error.URLError(TimeoutError())), "it didn't answer in time")
        self.assertEqual(H._why(urllib.error.URLError("refused")), "it couldn't be reached")
        self.assertEqual(H._why(ValueError()), "sending failed (ValueError)")

    def test_a_broken_record_never_stops_the_send(self):
        with mock.patch.object(H, "_post", return_value=200), mock.patch.object(H, "replace_retry", side_effect=OSError("locked")), \
                mock.patch("sys.stderr"):
            self.assertEqual(H.send({"ntfy": "https://ntfy.sh/x"}, "t", "x"), 1)

    def test_main_keeps_the_record_apart_from_the_alert_state(self):
        st = Path(self.dir.name) / "digest" / "alerts-state.json"
        with mock.patch.object(H, "STATE", st), mock.patch.object(H, "targets", return_value={"ntfy": "https://ntfy.sh/x", "webhook": None, "heartbeat": None}), \
                mock.patch.object(H, "checks", return_value=[{"key": "feed:deps", "name": "dependencies", "level": "bad", "text": "x"}]), \
                mock.patch.object(H, "settings", return_value=dict(H.DEFAULTS)), mock.patch.object(H, "_post", return_value=200), \
                mock.patch("sys.stdout"):
            H.main([])
        self.assertTrue(H.delivery()["ntfy"]["ok_at"])
        self.assertIn("feed:deps", json.loads(st.read_text(encoding="utf-8")))


class FailingTest(unittest.TestCase):
    T = {"ntfy": "x", "webhook": "y", "heartbeat": None}

    def test_last_result_decides(self):
        d = {"ntfy": {"ok_at": 100, "fail_at": 200, "why": "it couldn't be reached"}, "webhook": {"ok_at": 300, "fail_at": 200}}
        self.assertEqual(H.failing(d, self.T), [("ntfy", 200, "it couldn't be reached")])

    def test_a_target_without_an_address_is_ignored(self):
        self.assertEqual(H.failing({"heartbeat": {"fail_at": 5}}, self.T), [])

    def test_nothing_sent_yet_is_not_a_failure(self):
        self.assertEqual(H.failing({}, self.T), [])


class PanelTest(_Tmp):
    def get(self, d):
        H.DELIVERY.parent.mkdir(parents=True)
        H.DELIVERY.write_text(json.dumps(d), encoding="utf-8")
        with mock.patch.object(H, "targets", return_value=TARGETS), mock.patch.object(H, "settings", return_value=dict(H.DEFAULTS)), \
                mock.patch.object(H, "_load_state", return_value={}):
            return P.get()

    def test_failed_send_warns_and_links_to_alerts(self):
        r = self.get({"ntfy": {"ok_at": 1, "fail_at": 2, "why": "it couldn't be reached"}})
        self.assertEqual(r["status"], "warn")
        a = [x for x in r["alerts"] if x["key"] == "alerts-not-delivered-ntfy"]
        self.assertEqual(len(a), 1)
        self.assertIn("didn't reach ntfy: it couldn't be reached", a[0]["text"])
        self.assertEqual(a[0]["link"], "#/settings/alerts")

    def test_delivery_is_times_and_reason_only(self):
        r = self.get({"ntfy": {"ok_at": 5}, "webhook": {"fail_at": 6, "why": "it refused the message"}, "heartbeat": {"ok_at": 7}})
        dl = r["data"]["delivery"]
        self.assertEqual(dl["ntfy"]["ok_at"], 5)
        self.assertNotIn("heartbeat", dl)                  # no check-in address is set
        self.assertNotIn("secret", json.dumps(r))

    def test_working_send_is_ok(self):
        r = self.get({"ntfy": {"ok_at": 3, "fail_at": 2}})
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["alerts"], [])

    def test_test_action_returns_fresh_data(self):
        class Ctx:
            def log(self, m):
                pass
        with mock.patch.object(H, "targets", return_value=TARGETS), mock.patch.object(H, "_post", return_value=200), \
                mock.patch.object(H, "settings", return_value=dict(H.DEFAULTS)), mock.patch.object(H, "_load_state", return_value={}):
            code, body = P.act("test", {}, Ctx())
        self.assertEqual(code, 200)
        self.assertTrue(body["data"]["delivery"]["ntfy"]["ok_at"])


class HealthRowTest(unittest.TestCase):
    def test_no_address_no_row(self):
        self.assertIsNone(feedhealth._alerts_row({}, {"ntfy": None, "webhook": None, "heartbeat": None}))

    def test_failure_is_a_warning_with_a_steady_signature(self):
        r = feedhealth._alerts_row({"ntfy": {"fail_at": 9, "why": "it couldn't be reached"}}, TARGETS)
        self.assertEqual((r["key"], r["level"], r["sig"]), ("feed:alerts", "warn", "ntfy"))
        self.assertIn("the last message to ntfy failed (it couldn't be reached)", r["text"])

    def test_ok_and_nothing_yet(self):
        self.assertEqual(feedhealth._alerts_row({"ntfy": {"ok_at": 1}}, TARGETS)["level"], "ok")
        self.assertEqual(feedhealth._alerts_row({}, TARGETS)["level"], "info")

    def test_row_is_in_the_alerts_catalog(self):
        self.assertIn("feed:alerts", {k for k, _n, _w in H.CATALOG})


class SetupStepTest(unittest.TestCase):
    def test_failed_alert_reopens_the_step(self):
        s, text = admin_setup._check("alerts", {"alerts": True, "alerts_failing": ["ntfy"]}, {"alert_seen": 1})
        self.assertEqual(s, "todo")
        self.assertIn("didn't go through", text)
        self.assertEqual(admin_setup._check("alerts", {"alerts": True, "alerts_failing": []}, {"alert_seen": 1})[0], "done")


FAKE = r"""
const el = () => ({ style: {}, dataset: {}, classList: { add(){}, remove(){}, toggle(){} }, addEventListener(){}, appendChild(){},
  setAttribute(){}, querySelector(){ return null; }, querySelectorAll(){ return []; } });
globalThis.document = { body: el(), documentElement: el(), createElement: el, getElementById(){ return null; },
  querySelector(){ return null; }, addEventListener(){} };
globalThis.window = globalThis; globalThis.addEventListener = () => {};
globalThis.localStorage = { getItem(){ return null; }, setItem(){}, removeItem(){} };
globalThis.location = { hash: '', pathname: '/', search: '' }; globalThis.history = { replaceState(){}, pushState(){} };
const m = await import(process.env.PAGE);
const out = {
  ok: m.targetPill('ntfy', { ok_at: 1000 }, 1000 + 7200),
  bad: m.targetPill('ntfy', { ok_at: 1, fail_at: 2 }),
  none: m.targetPill('heartbeat', undefined),
  note: m.failNote({ webhook: { fail_at: 2, why: '<b>x</b>' }, ntfy: { ok_at: 3 } }),
  quiet: m.failNote({ ntfy: { ok_at: 3, fail_at: 2 } }),
};
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node is not installed")
class PageTest(unittest.TestCase):
    def test_pills_and_note(self):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "t.mjs"
            f.write_text(FAKE, encoding="utf-8")
            r = subprocess.run([NODE, str(f)], capture_output=True, text=True, env=dict(os.environ, PAGE=PAGE.as_uri()), timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertIn("ntfy: last one went through 2 h", out["ok"])
        self.assertIn("ago", out["ok"])
        self.assertIn("ntfy: last send failed", out["bad"])
        self.assertIn("pill warn", out["bad"])
        self.assertIn("Check-in set, nothing sent yet", out["none"])
        self.assertIn("The last message to the webhook failed", out["note"])
        self.assertIn("&lt;b&gt;", out["note"])
        self.assertNotIn("ntfy", out["note"])
        self.assertEqual(out["quiet"], "")


if __name__ == "__main__":
    unittest.main()
