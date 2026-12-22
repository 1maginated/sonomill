"""Settings > Schedule (14 Dec 2026, roadmap item 41a): job times read from schedule.default.json + schedule.json, checked
without APScheduler, saved back to schedule.json's "jobs" overrides, and shown by panels/schedule.py."""
import datetime as dt
import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from sonomill.settings import schedule as S  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_schedule_test", ROOT / "dashboard" / "panels" / "schedule.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

DEFAULT = {"jobs": [
    {"name": "library-sync", "title": "Sync", "writes": ["library"], "every": "8m", "steps": [{"name": "a", "run": "sync.py", "args": ["x"]}]},
    {"name": "nightly-digest", "title": "Nightly digest", "daily": "03:30"},
    {"name": "cover-ai", "title": "AI covers", "writes": ["library"], "daily": "01:30"},
    {"name": "discovery-weekly", "title": "Weekly discovery", "writes": ["library"], "weekly": "mon 03:05"},
    {"name": "morning-check", "title": "Morning check", "daily": "06:30"},
    {"name": "backup", "title": "Backup", "writes": ["data"], "daily": "05:15"},
    {"name": "odd", "title": "Odd", "cron": "0 4 * * *"},
    {"name": "models", "title": "Models", "at_start": "1m"},
    {"name": "dashboard", "title": "Dashboard", "service": True},
]}
for _j in DEFAULT["jobs"]:                       # scheduler.validate wants at least one step with a name and run
    _j.setdefault("steps", [{"name": "s", "run": "x.py"}])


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


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.default = self.tmp / "schedule.default.json"
        self.user = self.tmp / "schedule.json"
        self.default.write_text(json.dumps(DEFAULT), encoding="utf-8")
        self._old = (S.DEFAULT_FILE, S.USER_FILE)
        S.DEFAULT_FILE, S.USER_FILE = self.default, self.user
        self.addCleanup(self._restore)
        self.status = {"jobs": {}}
        self._old_status = S._status
        S._status = lambda: self.status

    def _restore(self):
        S.DEFAULT_FILE, S.USER_FILE = self._old
        S._status = self._old_status

    def user_json(self):
        return json.loads(self.user.read_text(encoding="utf-8"))


class Rows(Base):
    def test_only_timed_jobs_are_listed(self):
        names = [r["name"] for r in S.rows()]
        self.assertIn("library-sync", names)
        self.assertIn("odd", names)
        self.assertNotIn("models", names)
        self.assertNotIn("dashboard", names)

    def test_row_shows_override_default_and_next_run(self):
        self.user.write_text(json.dumps({"jobs": {"backup": {"daily": "06:00", "enabled": False}}}), encoding="utf-8")
        self.status = {"jobs": {"backup": {"next_run": "2026-12-15T06:00:00"}}}
        r = {x["name"]: x for x in S.rows()}["backup"]
        self.assertEqual((r["kind"], r["value"], r["enabled"]), ("daily", "06:00", False))
        self.assertEqual(r["default"], {"kind": "daily", "value": "05:15", "enabled": True})
        self.assertEqual(r["next_run"], "2026-12-15T06:00:00")
        self.assertTrue(r["heavy"])

    def test_trigger_override_replaces_the_default_trigger(self):
        self.user.write_text(json.dumps({"jobs": {"nightly-digest": {"weekly": "sun 02:00"}}}), encoding="utf-8")
        r = {x["name"]: x for x in S.rows()}["nightly-digest"]
        self.assertEqual((r["kind"], r["value"]), ("weekly", "sun 02:00"))

    def test_scheduler_running_reads_the_heartbeat(self):
        now = dt.datetime(2026, 12, 14, 6, 0, 0)
        st = {"jobs": {"_scheduler": {"heartbeat": "2026-12-14T05:59:10"}}}
        self.assertTrue(S.scheduler_running(st, now))
        st = {"jobs": {"_scheduler": {"heartbeat": "2026-12-14T05:00:00"}}}
        self.assertFalse(S.scheduler_running(st, now))
        self.assertFalse(S.scheduler_running({}, now))


class Values(unittest.TestCase):
    def test_every(self):
        self.assertEqual(S.check_value("every", " 15M "), "15m")
        self.assertEqual(S.check_value("every", "2h"), "2h")
        for bad in ("3m", "25h", "soon", "", "15s"):
            with self.assertRaises(ValueError):
                S.check_value("every", bad)

    def test_daily(self):
        self.assertEqual(S.check_value("daily", "03:30"), "03:30")
        for bad in ("3:30", "24:00", "03:60", "noon"):
            with self.assertRaises(ValueError):
                S.check_value("daily", bad)

    def test_weekly_sorts_and_checks_days(self):
        self.assertEqual(S.check_value("weekly", "thu,Mon  03:05"), "mon,thu 03:05")
        self.assertEqual(S.check_value("weekly", "monday 03:05"), "mon 03:05")
        for bad in ("03:05", "xyz 03:05", "mon,mon 03:05", "mon 3:05", " 03:05"):
            with self.assertRaises(ValueError):
                S.check_value("weekly", bad)


class Validate(Base):
    def test_unknown_service_and_cron_jobs_are_refused(self):
        _, e = S.validate({"nope": {"enabled": False}})
        self.assertTrue(e)
        _, e = S.validate({"dashboard": {"enabled": False}})
        self.assertIn("not a timed job", e[0])
        _, e = S.validate({"odd": {"daily": "04:00"}})
        self.assertIn("cron", e[0])
        clean, e = S.validate({"odd": {"enabled": False}})
        self.assertEqual((clean, e), ({"odd": {"enabled": False}}, []))

    def test_only_one_trigger_and_known_keys(self):
        _, e = S.validate({"backup": {"daily": "06:00", "every": "1h"}})
        self.assertTrue(e)
        _, e = S.validate({"backup": {"steps": {}}})
        self.assertTrue(e)
        _, e = S.validate({"backup": {"enabled": "yes"}})
        self.assertTrue(e)

    def test_heavy_jobs_may_not_stack(self):
        _, e = S.validate({"backup": {"daily": "01:40"}})            # 10 min after AI covers
        self.assertTrue(e)
        self.assertIn("AI covers", e[0])
        self.assertIn("Backup", e[0])
        clean, e = S.validate({"backup": {"daily": "02:00"}})        # 30 min apart is fine
        self.assertEqual(e, [])

    def test_light_jobs_and_switched_off_jobs_may_share_a_time(self):
        self.assertEqual(S.validate({"morning-check": {"daily": "01:30"}})[1], [])
        self.assertEqual(S.validate({"backup": {"daily": "01:35", "enabled": False}})[1], [])

    def test_weekly_job_only_clashes_on_its_days(self):
        # discovery mon 03:05; a backup at 03:10 clashes on Monday because backup is daily
        self.assertTrue(S.validate({"backup": {"daily": "03:10"}})[1])
        # moving discovery to sunday 23:55 clashes with... nothing heavy near it; backup at 00:05 daily wraps to Monday
        self.assertTrue(S.validate({"discovery-weekly": {"weekly": "sun 23:55"}, "backup": {"daily": "00:05"}})[1])
        self.assertEqual(S.validate({"discovery-weekly": {"weekly": "sun 23:55"}})[1], [])

    def test_an_existing_clash_does_not_block_other_changes(self):
        self.user.write_text(json.dumps({"jobs": {"backup": {"daily": "01:35"}}}), encoding="utf-8")
        self.assertEqual(S.validate({"morning-check": {"daily": "07:00"}})[1], [])

    def test_shipped_times_do_not_clash(self):
        real = json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))
        self.assertEqual(S.clashes(real["jobs"]), [])


class Save(Base):
    def test_writes_override_and_keeps_other_keys(self):
        self.user.write_text(json.dumps({"jobs": {"library-sync": {"steps": {"a": {"timeout": 9}}}},
                                         "extra_jobs": [{"name": "mine", "daily": "02:00"}], "note": "x"}), encoding="utf-8")
        self.assertEqual(S.save({"library-sync": {"every": "15m"}, "backup": {"enabled": False}}), [])
        u = self.user_json()
        self.assertEqual(u["jobs"]["library-sync"], {"steps": {"a": {"timeout": 9}}, "every": "15m"})
        self.assertEqual(u["jobs"]["backup"], {"enabled": False})
        self.assertEqual(u["extra_jobs"], [{"name": "mine", "daily": "02:00"}])
        self.assertEqual(u["note"], "x")

    def test_changing_kind_drops_old_trigger(self):
        S.save({"backup": {"daily": "06:00"}})
        S.save({"backup": {"weekly": "sat 06:00"}})
        self.assertEqual(self.user_json()["jobs"]["backup"], {"weekly": "sat 06:00"})

    def test_back_to_default_removes_the_override(self):
        S.save({"backup": {"daily": "06:00", "enabled": False}})
        S.save({"backup": {"daily": "05:15", "enabled": True}})
        self.assertNotIn("backup", self.user_json()["jobs"])

    def test_refused_change_writes_nothing(self):
        errors = S.save({"backup": {"daily": "1:00"}})
        self.assertTrue(errors)
        self.assertFalse(self.user.exists())

    def test_saved_file_loads_in_the_scheduler(self):
        from sonomill.ops import scheduler
        from unittest import mock
        S.save({"backup": {"weekly": "tue,fri 05:40"}, "library-sync": {"every": "20m"}, "cover-ai": {"enabled": False}})
        if importlib.util.find_spec("apscheduler"):
            jobs = scheduler.load_jobs(self.default, self.user)
        else:                                   # without APScheduler the trigger parser can't run; the merge still can
            with mock.patch.object(scheduler, "validate", lambda j: None):
                jobs = scheduler.load_jobs(self.default, self.user)
        jobs = {j["name"]: j for j in jobs}
        self.assertEqual(jobs["backup"]["weekly"], "tue,fri 05:40")
        self.assertNotIn("daily", jobs["backup"])
        self.assertEqual(jobs["library-sync"]["every"], "20m")
        self.assertEqual(jobs["library-sync"]["steps"][0]["args"], ["x"])
        self.assertFalse(jobs["cover-ai"]["enabled"])


class Panel(Base):
    def test_get_lists_jobs_and_warns_when_scheduler_is_off(self):
        out = P.get()
        self.assertEqual(out["status"], "ok")
        self.assertTrue(out["data"]["jobs"])
        self.assertFalse(out["data"]["running"])
        self.assertEqual(out["alerts"][0]["level"], "info")
        self.assertEqual(out["alerts"][0]["link"], "#/settings/schedule")

    def test_no_warning_when_scheduler_runs(self):
        self.status = {"jobs": {"_scheduler": {"heartbeat": dt.datetime.now().replace(microsecond=0).isoformat()}}}
        self.assertEqual(P.get()["alerts"], [])

    def test_save_asks_first_then_writes(self):
        ctx = Ctx()
        with self.assertRaises(_Confirm) as c:
            P.act("save", {"changes": {"backup": {"daily": "06:00"}}}, ctx)
        self.assertIn("Backup: daily at 06:00", str(c.exception))
        self.assertFalse(self.user.exists())
        code, out = P.act("save", {"changes": {"backup": {"daily": "06:00"}}, "confirmed": True}, ctx)
        self.assertEqual(code, 200)
        self.assertEqual(self.user_json()["jobs"]["backup"], {"daily": "06:00"})
        self.assertTrue(ctx.logged)
        self.assertIn("jobs", out["data"])

    def test_save_refuses_bad_and_stacked_times_before_asking(self):
        code, out = P.act("save", {"changes": {"backup": {"daily": "6"}}}, Ctx())
        self.assertEqual(code, 400)
        code, out = P.act("save", {"changes": {"backup": {"daily": "01:30"}}}, Ctx())
        self.assertEqual(code, 400)
        self.assertIn("minutes", out["error"])

    def test_nothing_changed(self):
        code, out = P.act("save", {"changes": {"backup": {"daily": "05:15", "enabled": True}}}, Ctx())
        self.assertEqual((code, out["message"]), (200, "Nothing changed."))

    def test_reset_puts_the_usual_time_back(self):
        S.save({"backup": {"daily": "06:00", "enabled": False}})
        with self.assertRaises(_Confirm):
            P.act("reset", {"job": "backup"}, Ctx())
        code, _ = P.act("reset", {"job": "backup", "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertNotIn("backup", self.user_json()["jobs"])

    def test_list_and_unknown(self):
        code, data = P.act("list", {}, Ctx())
        self.assertEqual(code, 200)
        self.assertIn("gap", data)
        self.assertEqual(P.act("nope", {}, Ctx())[0], 400)


class Wiring(unittest.TestCase):
    def test_tab_index_and_page_module(self):
        app = ROOT / "dashboard" / "static" / "app" / "js"
        self.assertIn("{ id: 'schedule', title: 'Schedule' }", (app / "pages.js").read_text(encoding="utf-8"))
        st = (app / "pages" / "settings.js").read_text(encoding="utf-8")
        self.assertIn("tab: 'schedule'", st)
        self.assertIn("import('./schedulesettings.js')", st)
        js = (app / "pages" / "schedulesettings.js").read_text(encoding="utf-8")
        self.assertIn("'/api/action/schedule/'", js)
        self.assertNotRegex(js, r"#[0-9a-fA-F]{3,6}\b")      # raw colours only in token files


if __name__ == "__main__":
    unittest.main()
