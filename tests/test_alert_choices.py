"""14 Dec 2026 (roadmap item 39): Settings > Alerts. Per-check choices in health_alerts (choice, allowed, plan, save_choices),
the storage guard following its own row, and the panel (list, save with confirm, test) never returning an address."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.ops import health_alerts as H  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_alert_settings_test", ROOT / "dashboard" / "panels" / "alert_settings.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


class _Confirm(Exception):
    pass


class Ctx:
    user = "owner"

    def __init__(self):
        self.logged = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, msg):
        self.logged.append(msg)


def cfg(**kw):
    return dict(H.DEFAULTS, **kw)


ROW = {"key": "feed:deps", "name": "dependencies", "level": "warn", "text": "x"}


class ChoiceTest(unittest.TestCase):
    def test_default_follows_min_level(self):
        self.assertEqual(H.choice("feed:deps", cfg()), "warn")
        self.assertEqual(H.choice("feed:deps", cfg(min_level="bad")), "bad")

    def test_own_entry_wins_over_quiet_and_min_level(self):
        c = cfg(min_level="bad", quiet=["feed:deps"], checks={"feed:deps": "warn"})
        self.assertEqual(H.choice("feed:deps", c), "warn")

    def test_quiet_still_means_off(self):
        self.assertEqual(H.choice("feed:deps", cfg(quiet=["feed:deps"])), "off")

    def test_listener_pattern_covers_each_listener_but_not_named_checks(self):
        c = cfg(checks={"users:*": "off"})
        self.assertEqual(H.choice("users:u2", c), "off")
        self.assertEqual(H.choice("users:isolation", c), "warn")   # has a row of its own

    def test_bad_values_are_ignored(self):
        self.assertEqual(H.choice("feed:deps", cfg(checks={"feed:deps": "loud"})), "warn")
        self.assertEqual(H.choice("feed:deps", cfg(checks=["nope"])), "warn")

    def test_allowed(self):
        c = cfg(checks={"disk:guard": "bad", "feed:deps": "off"})
        self.assertFalse(H.allowed("disk:guard", "warn", c))
        self.assertTrue(H.allowed("disk:guard", "bad", c))
        self.assertTrue(H.allowed("disk:guard", "ok", c))           # the "fixed" message goes out when the check is on
        self.assertFalse(H.allowed("feed:deps", "ok", c))
        self.assertFalse(H.allowed("feed:tasks", "bad", cfg(enabled=False)))

    def test_every_feedhealth_key_has_a_row(self):
        import re
        keys = set()
        for f in ("sonomill/ops/feedhealth.py", "sonomill/ops/backup.py", "sonomill/accounts/library.py", "sonomill/ops/funnelstat.py",
                  "sonomill/ops/publicpath.py"):
            p = ROOT / f
            keys |= set(re.findall(r'"key": "([a-z]+:[a-z-]+)"', p.read_text(encoding="utf-8")))
        named = {k for k, _n, _w in H.CATALOG}
        self.assertTrue(keys)
        self.assertEqual(sorted(keys - named), [])


class PlanTest(unittest.TestCase):
    def test_off_sends_nothing_and_forgets(self):
        msgs, st = H.plan([ROW], {}, cfg(checks={"feed:deps": "off"}), now=1000)
        self.assertEqual((msgs, st), ([], {}))
        msgs, _ = H.plan([], {"feed:deps": {"sig": "warn|x", "sent": 1}}, cfg(checks={"feed:deps": "off"}), now=1000)
        self.assertEqual(msgs, [])

    def test_problems_only_for_one_check(self):
        c = cfg(checks={"feed:deps": "bad"})
        self.assertEqual(H.plan([ROW], {}, c, now=1000)[0], [])
        bad = dict(ROW, level="bad")
        self.assertEqual([m[2] for m in H.plan([bad], {}, c, now=1000)[0]], ["bad"])
        other = dict(ROW, key="feed:backup", name="Sonomill backup")
        self.assertEqual(len(H.plan([other], {}, c, now=1000)[0]), 1)  # the others still send warnings

    def test_warning_under_problems_only_is_not_called_fixed(self):
        st = {"feed:deps": {"sig": "bad|x", "sent": 1, "name": "dependencies"}}
        msgs, new = H.plan([ROW], st, cfg(checks={"feed:deps": "bad"}), now=1000)
        self.assertEqual(msgs, [])
        self.assertEqual(new, {})
        msgs, _ = H.plan([dict(ROW, level="ok")], st, cfg(checks={"feed:deps": "bad"}), now=1000)
        self.assertEqual(msgs[0][0], "Fixed: dependencies")

    def test_warn_for_one_check_when_usual_is_problems_only(self):
        msgs, _ = H.plan([ROW], {}, cfg(min_level="bad", checks={"feed:deps": "warn"}), now=1000)
        self.assertEqual(len(msgs), 1)


class SaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.path.write_text(json.dumps({"theme": "dark", "alerts": {"quiet": ["feed:deps", "feed:public"], "min_level": "warn"}}),
                             encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def read(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_saves_choices_and_keeps_other_settings(self):
        errs = H.save_choices({"min_level": "bad", "repeat_hours": 12, "checks": {"feed:tasks": "warn", "users:*": "off"}},
                              path=self.path)
        self.assertEqual(errs, [])
        d = self.read()
        self.assertEqual(d["theme"], "dark")
        self.assertEqual(d["alerts"]["min_level"], "bad")
        self.assertEqual(d["alerts"]["repeat_hours"], 12)
        self.assertEqual(d["alerts"]["checks"], {"feed:tasks": "warn", "users:*": "off"})
        self.assertEqual(d["alerts"]["quiet"], ["feed:deps", "feed:public"])
        self.assertEqual(sorted(p.name for p in Path(self.tmp.name).iterdir() if p.suffix != ".lock"), ["config.json"])

    def test_a_choice_replaces_the_old_quiet_entry_and_default_removes(self):
        H.save_choices({"checks": {"feed:deps": "bad"}}, path=self.path)
        d = self.read()["alerts"]
        self.assertEqual(d["quiet"], ["feed:public"])
        self.assertEqual(d["checks"], {"feed:deps": "bad"})
        H.save_choices({"checks": {"feed:deps": "default", "feed:public": "default"}}, path=self.path)
        d = self.read()["alerts"]
        self.assertEqual((d["checks"], d["quiet"]), ({}, []))

    def test_refuses_bad_input_and_writes_nothing(self):
        before = self.path.read_text(encoding="utf-8")
        for bad in ({"checks": {"feed:nope": "off"}}, {"checks": {"feed:deps": "loud"}}, {"min_level": "info"},
                    {"repeat_hours": 0}, {"repeat_hours": "x"}, {"enabled": "yes"}, {"targets": {}}):
            self.assertTrue(H.save_choices(bad, path=self.path), bad)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_listener_key_is_accepted(self):
        self.assertEqual(H.save_choices({"checks": {"users:u2": "bad"}}, path=self.path), [])


class DiskGuardTest(unittest.TestCase):
    def test_storage_guard_follows_its_row(self):
        from sonomill.ops import diskguard
        sent = []
        with mock.patch.object(H, "targets", lambda: {"ntfy": "https://ntfy.sh/t"}), \
                mock.patch.object(H, "send", lambda t, title, text, level: sent.append(level)):
            with mock.patch.object(H, "settings", lambda: cfg(checks={"disk:guard": "off"})):
                diskguard._alert("t", "x", "warn")
            self.assertEqual(sent, [])
            with mock.patch.object(H, "settings", lambda: cfg()):
                diskguard._alert("t", "x", "warn")
            self.assertEqual(sent, ["warn"])


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.path.write_text("{}", encoding="utf-8")
        self.patches = [
            mock.patch.object(H.sonopaths, "CONFIG_FILE", str(self.path)),
            mock.patch.object(H, "targets", lambda: {"ntfy": "https://ntfy.sh/secret-topic", "webhook": "", "heartbeat": "https://hc-ping.com/abc"}),
            mock.patch.object(H, "_load_state", lambda: {"feed:tasks": {"sig": "bad|x", "sent": 1700000000}}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_list_says_which_targets_are_set_but_never_the_address(self):
        code, d = P.act("list", {}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(d["targets"], {"ntfy": True, "webhook": False, "heartbeat": True})
        self.assertNotIn("secret-topic", json.dumps(d))
        self.assertNotIn("hc-ping", json.dumps(d))
        rows = {r["key"]: r for r in d["checks"]}
        self.assertEqual(rows["feed:tasks"]["last_sent"], 1700000000)
        self.assertEqual(rows["feed:deps"]["choice"], "default")

    def test_save_asks_first_then_writes(self):
        ctx = Ctx()
        body = {"changes": {"checks": {"feed:deps": "off"}, "repeat_hours": 6}}
        with self.assertRaises(_Confirm) as c:
            P.act("save", body, ctx)
        self.assertIn("Dependencies: off", str(c.exception))
        self.assertIn("reminder every 6 hours", str(c.exception))
        self.assertEqual(json.loads(self.path.read_text()), {})
        code, out = P.act("save", dict(body, confirmed=True), ctx)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(self.path.read_text())["alerts"]["checks"], {"feed:deps": "off"})
        self.assertEqual({r["key"]: r["choice"] for r in out["data"]["checks"]}["feed:deps"], "off")
        self.assertTrue(ctx.logged)

    def test_bad_change_is_refused_before_the_question(self):
        code, out = P.act("save", {"changes": {"checks": {"feed:nope": "off"}}}, Ctx())
        self.assertEqual(code, 400)
        self.assertIn("not a check", out["error"])

    def test_nothing_changed(self):
        code, out = P.act("save", {"changes": {"enabled": True}}, Ctx())
        self.assertEqual((code, out["message"]), (200, "Nothing changed."))

    def test_test_button(self):
        sent = []
        with mock.patch.object(H, "send", lambda t, title, text, level: sent.append(title) or 1):
            code, out = P.act("test", {}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(sent, ["Sonomill: test alert"])
        with mock.patch.object(H, "send", lambda *a: 0):
            self.assertEqual(P.act("test", {}, Ctx())[0], 502)
        with mock.patch.object(H, "targets", lambda: {"ntfy": "", "webhook": "", "heartbeat": ""}):
            code, out = P.act("test", {}, Ctx())
        self.assertEqual(code, 400)
        self.assertIn("Services and keys", out["error"])

    def test_panel_shape(self):
        self.assertEqual((P.PAGE, P.TAB, P.ICON), ("settings", "alerts", "bell"))
        g = P.get()
        self.assertIn("checks", g["data"])


if __name__ == "__main__":
    unittest.main()
