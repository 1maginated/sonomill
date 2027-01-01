"""Settings > Schedule (14 Dec 2026, roadmap item 41a): job times read from schedule.default.json + schedule.json, checked
without APScheduler, saved back to schedule.json's "jobs" overrides, and shown by panels/schedule.py."""
import datetime as dt
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import sonopaths  # noqa: E402
from sonomill.settings import schedule as S  # noqa: E402
from sonomill.settings import wintasks as W  # noqa: E402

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

    def test_jobs_of_your_own_are_listed_and_can_be_changed(self):
        self.user.write_text(json.dumps({"extra_jobs": [{"name": "mine", "title": "Mine", "daily": "12:00", "steps": []}]}), encoding="utf-8")
        r = S.rows()[-1]
        self.assertEqual((r["name"], r["value"], r["default"]["value"]), ("mine", "12:00", "12:00"))
        self.assertEqual(S.save({"mine": {"daily": "13:00"}}), [])
        self.assertEqual((S.rows()[-1]["value"], self.user_json()["extra_jobs"][0]["daily"]), ("13:00", "12:00"))

    def test_jobs_that_clash_already_may_not_get_closer(self):
        self.user.write_text(json.dumps({"extra_jobs": [{"name": "mine", "title": "Mine", "daily": "05:30", "writes": "data", "steps": []}]}), encoding="utf-8")
        self.assertEqual(S.validate({"mine": {"daily": "05:31"}})[1], [])
        self.assertIn("2 minutes apart", S.validate({"mine": {"daily": "05:17"}})[1][0])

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
    def setUp(self):
        super().setUp()
        p = mock.patch.object(sonopaths, "SCHEDULER", "builtin")
        p.start()
        self.addCleanup(p.stop)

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

    def test_the_time_of_a_job_that_is_off_can_be_changed(self):
        S.save({"backup": {"enabled": False}})
        ctx, change = Ctx(), {"backup": {"daily": "06:10", "enabled": False}}
        with self.assertRaises(_Confirm) as c:
            P.act("save", {"changes": change}, ctx)
        self.assertIn("off, and daily at 06:10 once it is on", str(c.exception))
        P.act("save", {"changes": change, "confirmed": True}, ctx)
        r = {x["name"]: x for x in S.rows()}["backup"]
        self.assertEqual((r["value"], r["enabled"]), ("06:10", False))
        self.assertEqual(P.act("save", {"changes": change}, ctx)[1]["message"], "Nothing changed.")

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


def task(name, cmd="x.exe", state="Ready", nxt=None, *triggers):
    return {"name": name, "cmd": cmd, "state": state, "next": nxt, "triggers": list(triggers)}


DAILY = {"kind": "MSFT_TaskDailyTrigger", "start": "2026-12-18T02:30:00", "days": 0, "step": 1, "rep": ""}


class WindowsTasks(Base):
    """28 Dec 2026: on a server whose jobs Windows starts, the page said 05:15 for a backup that runs at 02:30, and Home said that
    Sonomill's scheduler wasn't running, which is how it should be there."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(sonopaths, "SCHEDULER", "windows")
        p.start()
        self.addCleanup(p.stop)

    def test_home_hears_nothing_and_never_asks_windows(self):
        with mock.patch.object(P, "_windows", side_effect=AssertionError("the panel's feed must stay quick")):
            out = P.get()
        self.assertEqual(out["alerts"], [])
        self.assertTrue(out["data"]["by_windows"])

    def test_the_page_gets_the_tasks_times(self):
        found = W.parse(json.dumps([task("Sonomill Backup", "pythonw.exe -m sonomill.ops.backup run", "Ready", "2026-12-29T02:30:00", DAILY)]))
        with mock.patch.object(P, "_windows", lambda: found):
            code, data = P.act("list", {}, Ctx())
        self.assertEqual(data["windows"]["backup"], [{"name": "Sonomill Backup", "on": True, "next": "2026-12-29T02:30:00",
                                                      "times": [{"kind": "daily", "value": "02:30"}]}])

    def test_with_its_own_scheduler_running_the_page_is_as_before(self):
        self.status = {"jobs": {"_scheduler": {"heartbeat": dt.datetime.now().replace(microsecond=0).isoformat()}}}
        with mock.patch.object(P, "_windows", side_effect=AssertionError):
            code, data = P.act("list", {}, Ctx())
        self.assertFalse(data["by_windows"])
        self.assertNotIn("windows", data)

    def test_every_kind_of_time(self):
        for want, t in (({"kind": "daily", "value": "02:30"}, DAILY),
                        ({"kind": "weekly", "value": "mon 03:05"}, dict(DAILY, kind="MSFT_TaskWeeklyTrigger", start="2026-01-01T03:05:00", days=2)),
                        ({"kind": "weekly", "value": "wed,sat,sun 03:05"}, dict(DAILY, kind="MSFT_TaskWeeklyTrigger", start="2026-01-01T03:05:00", days=1 + 8 + 64)),
                        ({"kind": "every", "value": "8m"}, dict(DAILY, kind="MSFT_TaskTimeTrigger", rep="PT8M")),
                        ({"kind": "every", "value": "2h"}, dict(DAILY, kind="MSFT_TaskTimeTrigger", rep="PT2H")),
                        ({"kind": "every", "value": "24h"}, dict(DAILY, kind="MSFT_TaskTimeTrigger", rep="P1D")),
                        ({"kind": "other", "value": "when Windows starts"}, dict(DAILY, kind="MSFT_TaskBootTrigger", start="")),
                        ({"kind": "other", "value": ""}, dict(DAILY, step=2)),                       # every second day
                        ({"kind": "other", "value": ""}, dict(DAILY, start="?"))):
            self.assertEqual(W._trigger(t), want, t)

    def test_the_task_is_known_by_its_name_or_its_script(self):
        for job, name, cmd in (("library-sync", "YT Playlist Sync", "wscript.exe run-hidden.vbs"), ("library-sync", "Music", "powershell -File X:/m/task-wrapper.ps1"),
                               ("nightly-digest", "d", "powershell.exe -File C:/n/run-digest.ps1"), ("cover-ai", "Cover AI Night", "python x.py"),
                               ("cover-ai", "c", "pythonw.exe cover_ai.py run"), ("discovery-weekly", "d", "powershell -File C:/n/run-discovery.ps1"),
                               ("tempo-tiers", "t", "pythonw speed-tiers.py --budget 1200 ; pythonw songid.py"),
                               ("morning-check", "m", "wscript.exe //B run-hidden.vbs py -m sonomill.ops.morning_check"),
                               ("backup", "b", "pythonw.exe -m sonomill.ops.backup run"), ("health-alerts", "h", "pythonw.exe -m sonomill.ops.health_alerts"),
                               (None, "Family photos backup", "robocopy.exe C:/a E:/a"), (None, "Boot Check", "powershell boot-check.ps1")):
            self.assertEqual(W.job_of({"name": name, "cmd": cmd}), job, (name, cmd))

    def test_a_task_that_is_off_and_answers_that_are_none(self):
        out = W.parse(json.dumps(task("Sonomill Backup", "", "Disabled", "2026-12-29T02:30:00", DAILY)))      # one task, not a list
        self.assertEqual((out["backup"][0]["on"], out["backup"][0]["next"]), (False, None))
        self.assertEqual(W.parse("[null]"), {})
        with self.assertRaises(ValueError):
            W.parse("")

    def test_the_settings_search_does_not_say_a_wrong_time(self):
        from sonomill.settings import catalogue
        self.assertEqual({j["value"] for j in catalogue._jobs()}, {"Set in Windows"})
        with mock.patch.object(sonopaths, "SCHEDULER", "builtin"):
            self.assertIn("Daily at 05:15", {j["value"] for j in catalogue._jobs()})

    @unittest.skipUnless(os.name == "nt" and os.environ.get("GITHUB_ACTIONS"), "makes a real scheduled task on GitHub's Windows computer")
    def test_real_tasks(self):
        import subprocess
        name = "Sonomill schedule test"

        def ps(cmd):
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], check=True, capture_output=True, timeout=120)
        ps("$a=New-ScheduledTaskAction -Execute 'cmd.exe' -Argument '/c rem speed-tiers.py'; "
           "$t=@((New-ScheduledTaskTrigger -Daily -At 2:30AM),(New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Thursday -At 3:05AM),"
           "(New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 10))); "
           "Register-ScheduledTask -TaskName '%s' -Action $a -Trigger $t -Force | Out-Null" % name)
        self.addCleanup(ps, "Unregister-ScheduledTask -TaskName '%s' -Confirm:$false" % name)
        got = W.read()["tempo-tiers"]
        self.assertEqual((len(got), got[0]["name"], got[0]["on"]), (1, name, True))
        self.assertEqual(got[0]["times"], [{"kind": "daily", "value": "02:30"}, {"kind": "weekly", "value": "mon,thu 03:05"}, {"kind": "every", "value": "10m"}])
        self.assertRegex(got[0]["next"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")


class Wiring(unittest.TestCase):
    def test_tab_index_and_page_module(self):
        app = ROOT / "dashboard" / "static" / "app" / "js"
        self.assertIn("{ id: 'schedule', title: 'Schedule',", (app / "pages.js").read_text(encoding="utf-8"))
        st = (app / "pages" / "settings.js").read_text(encoding="utf-8")
        self.assertIn("import('./schedulesettings.js')", st)
        js = (app / "pages" / "schedulesettings.js").read_text(encoding="utf-8")
        self.assertIn("'/api/action/schedule/'", js)
        self.assertNotRegex(js, r"#[0-9a-fA-F]{3,6}\b")      # raw colours only in token files


if __name__ == "__main__":
    unittest.main()
