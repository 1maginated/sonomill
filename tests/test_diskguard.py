r"""diskguard.py (13 Dec 2026, roadmap item 20): the storage guard for every job that writes to disk.

Everything runs against fake settings, fake free space and a temporary status file: no real drives, no alerts sent.
Covered: defaults and overrides of the warn and stop floors; the legacy users.json "min_free_gb" still sets the library's
stop floor; switching the guard off; an unreadable drive counts as below the floor; gate() holds a job below the stop floor
and lets it run above; one alert per area per 6 hours, and one "back above" alert on recovery; the status file; the
dashboard's warn floors by drive letter; the scheduler holds a step that writes instead of running it, and a held step is
not a failure; the shipped schedule marks the jobs that write.
"""
import json, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from sonomill.ops import diskguard  # noqa: E402


def setting_from(d):
    return lambda name, default=None: d.get(name, default)


class Floors(unittest.TestCase):
    def test_defaults(self):
        s = diskguard.settings(setting_from({}))
        self.assertTrue(s["enabled"])
        self.assertEqual(s["library"], {"warn": 50.0, "stop": 10.0, "resume": 15.0})
        self.assertEqual(s["data"], {"warn": 15.0, "stop": 5.0, "resume": 10.0})

    def test_overrides_and_bad_values(self):
        s = diskguard.settings(setting_from({"storage_guard": {"library": {"stop": 25, "warn": "lots"}, "data": {"warn": 30}}}))
        self.assertEqual(s["library"], {"warn": 50.0, "stop": 25.0, "resume": 30.0}, "a bad value keeps the default")
        self.assertEqual(s["data"], {"warn": 30.0, "stop": 5.0, "resume": 10.0})

    def test_warn_never_below_stop(self):
        s = diskguard.settings(setting_from({"storage_guard": {"library": {"stop": 80}}}))
        self.assertEqual(s["library"], {"warn": 80.0, "stop": 80.0, "resume": 85.0})

    def test_legacy_min_free_gb_sets_library_stop(self):
        self.assertEqual(diskguard.stop_floor("library", setting_from({"min_free_gb": 20})), 20.0)
        both = {"min_free_gb": 20, "storage_guard": {"library": {"stop": 12}}}
        self.assertEqual(diskguard.stop_floor("library", setting_from(both)), 12.0, "the new setting wins")
        for bad in (None, True, "20", 0, -5, [20]):
            self.assertEqual(diskguard.stop_floor("library", setting_from({"min_free_gb": bad})), 10.0, bad)

    def test_switched_off(self):
        off = setting_from({"storage_guard": {"enabled": False}})
        self.assertIsNone(diskguard.stop_floor("library", off))
        self.assertEqual(diskguard.check("library", setting=off, free=1.0)["level"], "off")

    def test_levels(self):
        st = setting_from({})
        self.assertEqual(diskguard.check("library", setting=st, free=200)["level"], "ok")
        self.assertEqual(diskguard.check("library", setting=st, free=30)["level"], "warn")
        self.assertEqual(diskguard.check("library", setting=st, free=9.9)["level"], "stop")

    def test_unreadable_drive_is_stop(self):
        def boom(path):
            raise OSError("gone")
        with mock.patch.object(diskguard, "free_gb", boom):
            c = diskguard.check("data", setting=setting_from({}))
        self.assertEqual(c["level"], "stop")
        self.assertIsNone(c["free_gb"])

    def test_would_hold_only_looks(self):
        with mock.patch.object(diskguard, "_free_for", lambda area: {"library": 3.0, "data": 90.0}[area]), \
                mock.patch.object(diskguard, "_write_status") as w:
            self.assertIn("library drive has 3.0 GB", diskguard.would_hold(["library", "data"], setting_from({})))
            self.assertIsNone(diskguard.would_hold(["data"], setting_from({})))
        w.assert_not_called()

    def test_unknown_area_is_refused(self):
        with self.assertRaises(ValueError):
            diskguard.check("photos", setting=setting_from({}), free=100)


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-diskguard-"))
        self.p = mock.patch.object(diskguard, "STATUS", self.tmp / "storage-guard.json")
        self.p.start()
        self.sent = []
        self.free = {"library": 200.0, "data": 100.0}
        self.f = mock.patch.object(diskguard, "_free_for", lambda area: self.free[area])
        self.f.start()

    def tearDown(self):
        self.f.stop()
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def gate(self, job, areas, now=1000.0, setting=None):
        return diskguard.gate(job, areas, setting=setting or setting_from({}), now=now,
                              send=lambda title, text, level: self.sent.append((title, text, level)))

    def test_runs_above_the_floor(self):
        self.assertIsNone(self.gate("library-sync", ["library", "data"]))
        self.assertEqual(self.sent, [])
        st = json.loads(diskguard.STATUS.read_text(encoding="utf-8"))
        self.assertEqual(st["areas"]["library"]["level"], "ok")

    def test_holds_below_the_stop_floor_and_alerts_once(self):
        self.free["library"] = 4.2
        why = self.gate("library-sync", ["library"])
        self.assertIn("library drive has 4.2 GB free", why)
        self.assertIn("10 GB", why)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0][2], "warn")
        self.assertIn("library-sync", self.sent[0][1])
        self.assertIn("deletes nothing", self.sent[0][1])
        self.gate("cover-ai", ["library"], now=1000.0 + 3600)
        self.assertEqual(len(self.sent), 1, "no second alert within 6 hours")
        self.gate("cover-ai", ["library"], now=1000.0 + 6 * 3600 + 1)
        self.assertEqual(len(self.sent), 2, "a reminder after 6 hours")
        st = json.loads(diskguard.STATUS.read_text(encoding="utf-8"))
        self.assertEqual(st["areas"]["library"]["held"], ["library-sync", "cover-ai"])

    def test_one_alert_on_recovery(self):
        self.free["data"] = 1.0
        self.gate("backup", ["data"])
        self.free["data"] = 80.0
        self.assertIsNone(self.gate("backup", ["data"], now=2000.0))
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.sent[1][2], "ok")
        self.assertIn("back", self.sent[1][0].lower())
        self.gate("backup", ["data"], now=3000.0)
        self.assertEqual(len(self.sent), 2, "only one recovery alert")

    def test_stays_held_until_the_resume_level(self):
        self.free["library"] = 8.0
        self.assertIsNotNone(self.gate("library-sync", ["library"]))
        self.free["library"] = 12.0                     # above stop (10), below resume (15)
        why = self.gate("library-sync", ["library"], now=2000.0)
        self.assertIn("resume level of 15 GB", why)
        self.assertEqual(len(self.sent), 1, "still the same hold: no recovery alert yet")
        self.free["library"] = 16.0
        self.assertIsNone(self.gate("library-sync", ["library"], now=3000.0))
        self.assertEqual(self.sent[-1][2], "ok")
        self.free["library"] = 12.0                     # between the levels, not held before: runs
        self.assertIsNone(self.gate("library-sync", ["library"], now=4000.0))

    def test_switched_off_never_holds(self):
        self.free["library"] = 0.1
        self.assertIsNone(self.gate("library-sync", ["library"], setting=setting_from({"storage_guard": {"enabled": False}})))
        self.assertEqual(self.sent, [])

    def test_an_alert_failure_never_breaks_the_gate(self):
        self.free["library"] = 1.0

        def bad(*a):
            raise RuntimeError("ntfy down")
        why = diskguard.gate("x", ["library"], setting=setting_from({}), now=1.0, send=bad)
        self.assertIn("library drive", why)


class DriveLetters(unittest.TestCase):
    def test_letters_from_paths(self):
        with mock.patch.object(diskguard, "path_of", {"library": Path("D:/Music"), "data": Path("C:/navidrome")}.get), \
                mock.patch.object(diskguard, "_drive", lambda p: str(p)[:1]):
            self.assertEqual(diskguard.letter_warn_floors(setting_from({})), {"D": 50.0, "C": 15.0})

    def test_same_drive_takes_the_higher_floor(self):
        with mock.patch.object(diskguard, "path_of", {"library": Path("D:/Music"), "data": Path("D:/nav")}.get), \
                mock.patch.object(diskguard, "_drive", lambda p: str(p)[:1]):
            self.assertEqual(diskguard.letter_warn_floors(setting_from({})), {"D": 50.0})

    def test_no_letters_keeps_the_old_defaults(self):
        with mock.patch.object(diskguard, "_drive", lambda p: ""):
            self.assertEqual(diskguard.letter_warn_floors(setting_from({})), {"C": 15.0, "D": 50.0})


class SchedulerHolds(unittest.TestCase):
    def setUp(self):
        from sonomill.ops import scheduler
        self.s = scheduler
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-sched-guard-"))
        for n in ("a.py", "b.py"):
            (self.tmp / n).write_text("print('hi')\n", encoding="utf-8")
        self.saved = (scheduler.HERE, scheduler.LOG_DIR)
        scheduler.HERE, scheduler.LOG_DIR = self.tmp, self.tmp / "logs"
        self.ran = []

    def tearDown(self):
        self.s.HERE, self.s.LOG_DIR = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def runner(self, argv, timeout, env, out, stop):
        self.ran.append(Path(argv[-1]).name)
        return 0, ""

    def job(self, **kw):
        j = {"name": "library-sync", "every": "30m", "steps": [{"name": "a", "run": "a.py"},
                                                               {"name": "b", "run": "b.py", "needs": "a"}]}
        j.update(kw)
        return j

    def test_held_job_runs_nothing_and_is_not_a_failure(self):
        with mock.patch.object(diskguard, "gate", return_value="the library drive has 3.0 GB free") as g:
            code, res = self.s.run_job(self.job(writes=["library"]), runner=self.runner)
        self.assertEqual(code, 0)
        self.assertEqual(self.ran, [])
        self.assertEqual([r["state"] for r in res], ["held", "skipped"])
        g.assert_called_with("library-sync", ["library"])

    def test_step_level_writes(self):
        j = self.job()
        j["steps"][1]["writes"] = "data"
        with mock.patch.object(diskguard, "gate", side_effect=lambda job, areas: "low" if areas == ["data"] else None):
            code, res = self.s.run_job(j, runner=self.runner)
        self.assertEqual(self.ran, ["a.py"])
        self.assertEqual([r["state"] for r in res], ["ok", "held"])

    def test_no_writes_no_check(self):
        with mock.patch.object(diskguard, "gate") as g:
            self.s.run_job(self.job(), runner=self.runner)
        g.assert_not_called()
        self.assertEqual(self.ran, ["a.py", "b.py"])

    def test_dry_run_reports_the_hold(self):
        with mock.patch.object(diskguard, "would_hold", return_value="low"), mock.patch.object(diskguard, "gate") as g:
            code, res = self.s.run_job(self.job(writes=["library"]), dry=True, runner=self.runner)
        self.assertEqual(res[0]["state"], "held")
        g.assert_not_called()           # a dry run looks but never alerts or writes the status file

    def test_bad_writes_value_is_refused(self):
        with self.assertRaises(ValueError) as e:
            self.s.validate(self.job(writes=["photos"]))
        self.assertIn("writes", str(e.exception))


class TasksPanel(unittest.TestCase):
    def test_held_job_shows_as_held(self):
        sys.path.insert(0, str(REPO / "dashboard"))
        sys.path.insert(0, str(REPO / "dashboard" / "panels"))
        from sonomill.ops import scheduler
        import tasks
        st = {"updated": "2099-01-01T00:00:00", "jobs": {"cover-ai": {"title": "Cover AI", "state": "idle", "last_exit": 0,
              "last_end": "2099-01-01T00:00:00", "steps": [{"step": "run", "state": "held", "why": "the library drive has 3.0 GB free"}]}}}
        with mock.patch.object(scheduler, "read_status", return_value=st):
            out = tasks._builtin()
        row = out["blocks"][0]["rows"][0]
        self.assertEqual(row[2], {"v": "held: disk nearly full", "tone": "warn"})
        self.assertEqual(out["status"], "warn")
        self.assertIn("3.0 GB free", out["alerts"][0]["text"])


class ShippedSchedule(unittest.TestCase):
    def test_jobs_that_write_are_marked(self):
        jobs = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))
        jobs = jobs["jobs"] if isinstance(jobs, dict) else jobs
        marked = {j["name"]: j.get("writes") for j in jobs}
        for name in ("library-sync", "discovery-weekly", "cover-ai", "backup", "models", "tempo-tiers"):
            self.assertTrue(marked.get(name), name)
        for name in ("dashboard", "listener-page", "health-alerts"):
            self.assertFalse(marked.get(name), "%s must keep running when the disk is full" % name)


if __name__ == "__main__":
    unittest.main()
