r"""scheduler.py (30 Nov 2026, packaging): the jobs that replace the Windows scheduled tasks.

Everything runs in a temporary folder with tiny Python scripts standing in for the real ones. Covered: the shipped
schedule.default.json loads and every job validates; user overrides (trigger swap, enabled, per-step args); bad jobs are
refused with a clear message; triggers (every, daily, weekly, cron); conditions (players switches, file, negation, unknown
words are off); a missing script is skipped, not failed; needs; soft steps; retries; the time limit stops the whole process
tree with exit 124 and clears locks; per-user steps get SONO_UID; args_if; placeholders; the status file; a reload keeps
unchanged and pending jobs and stops a switched-off service.
"""
import importlib.util
import json, os, shutil, sys, tempfile, textwrap, time, unittest
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

try:
    import apscheduler  # noqa: F401
    HAVE_APS = True
except ImportError:
    HAVE_APS = False


@unittest.skipUnless(HAVE_APS, "apscheduler is not installed (pip install -r requirements.txt)")
class SchedulerTest(unittest.TestCase):
    def setUp(self):
        from sonomill.ops import scheduler
        self.s = scheduler
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-sched-"))
        self._saved = (scheduler.HERE, scheduler.LOG_DIR, scheduler.STATUS_FILE, scheduler.USER_FILE, scheduler.DEFAULT_FILE)
        scheduler.HERE = self.tmp
        scheduler.LOG_DIR = self.tmp / "logs"
        scheduler.STATUS_FILE = self.tmp / "status.json"

    def tearDown(self):
        (self.s.HERE, self.s.LOG_DIR, self.s.STATUS_FILE, self.s.USER_FILE, self.s.DEFAULT_FILE) = self._saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def script(self, name, body):
        p = self.tmp / name
        p.write_text(textwrap.dedent(body), encoding="utf-8")
        return name

    def job(self, steps, **kw):
        j = dict(name="t", every="30m", steps=steps)
        j.update(kw)
        self.s.validate(j)
        return j

    # ---------------------------------------------------------------- reloads
    def test_reload_keeps_pending_jobs_and_stops_switched_off_services(self):
        from apscheduler.schedulers.background import BackgroundScheduler
        s = self.s
        self.script("svc.py", "import time\nwhile True: time.sleep(0.2)\n")
        d, u = self.tmp / "d.json", self.tmp / "u.json"
        s.DEFAULT_FILE, s.USER_FILE = d, u
        d.write_text(json.dumps({"jobs": [
            {"name": "tick", "every": "30m", "steps": [{"name": "x", "run": "x.py"}]},
            {"name": "once", "at_start": "1h", "steps": [{"name": "x", "run": "x.py"}]},
            {"name": "svc", "service": True, "steps": [{"name": "svc", "run": "svc.py"}]}]}))
        sc = s.Scheduler()
        sc.sched = BackgroundScheduler()
        sc.sched.start()
        try:
            sc.apply()
            tick_next, once_next = sc.sched.get_job("tick").next_run_time, sc.sched.get_job("once").next_run_time
            for _ in range(50):
                if "svc" in sc.svc_running:
                    break
                time.sleep(0.1)
            self.assertIn("svc", sc.svc_running)
            t = sc.service_threads["svc"][0]
            u.write_text(json.dumps({"jobs": {"svc": {"enabled": False}}}))
            sc.apply()
            self.assertEqual(sc.sched.get_job("tick").next_run_time, tick_next, "an unchanged interval is not restarted")
            self.assertEqual(sc.sched.get_job("once").next_run_time, once_next, "a pending at_start job is kept")
            self.assertNotIn("svc", sc.service_threads)
            self.assertFalse(t.is_alive(), "a switched-off service stops without a scheduler restart")
            u.write_text(json.dumps({"jobs": {"tick": {"every": "15m"}}}))
            sc.apply()
            self.assertIn("svc", sc.service_threads, "switched back on")
            self.assertNotEqual(sc.sched.get_job("tick").next_run_time, tick_next, "a changed trigger is rescheduled")
        finally:
            sc.stop.set()
            for th, halt, _ in sc.service_threads.values():
                halt.set()
                th.join(10)
            sc.sched.shutdown(wait=False)

    # ---------------------------------------------------------------- files
    def test_shipped_schedule_loads(self):
        jobs = self.s.load_jobs(REPO / "schedule.default.json", self.tmp / "none.json")
        names = {j["name"] for j in jobs}
        for n in ("library-sync", "nightly-digest", "discovery-weekly", "morning-check", "listen-receiver", "dashboard"):
            self.assertIn(n, names)
        for j in jobs:
            for st in j["steps"]:
                self.assertTrue((REPO / st["run"]).exists() or self.s._moved(st["run"]),
                                "%s step %s runs a script that is not in the repo" % (j["name"], st["run"]))

    def test_shipped_steps_run_everywhere(self):
        """Every shipped step must run on Linux and in Docker too, not only on Windows (no .ps1 steps)."""
        jobs = self.s.load_jobs(REPO / "schedule.default.json", self.tmp / "none.json")
        for j in jobs:
            for st in j["steps"]:
                # 19 Dec 2026: or a module of the sonomill package, run as python -m (roadmap 53 step 2, "sonomill.ops.follow")
                module = self.s._moved(st["run"]) == st["run"]
                self.assertTrue(st["run"].endswith(".py") or module, "%s step %s is Windows-only" % (j["name"], st["run"]))
                if module:
                    self.assertIsNotNone(importlib.util.find_spec(st["run"]), st["run"])

    def test_user_overrides(self):
        d = self.tmp / "d.json"
        d.write_text(json.dumps({"jobs": [{"name": "a", "every": "30m", "steps": [{"name": "x", "run": "x.py", "args": ["1"]}]}]}))
        u = self.tmp / "u.json"
        u.write_text(json.dumps({"jobs": {"a": {"daily": "04:15", "enabled": False, "steps": {"x": {"args": ["2"], "timeout": 9}}}},
                                 "extra_jobs": [{"name": "mine", "cron": "*/5 * * * *", "steps": [{"name": "y", "run": "y.py"}]}]}))
        jobs = {j["name"]: j for j in self.s.load_jobs(d, u)}
        self.assertEqual(jobs["a"].get("daily"), "04:15")
        self.assertNotIn("every", jobs["a"])
        self.assertFalse(jobs["a"]["enabled"])
        self.assertEqual((jobs["a"]["steps"][0]["args"], jobs["a"]["steps"][0]["timeout"]), (["2"], 9))
        self.assertIn("mine", jobs)

    def test_bad_jobs_are_refused(self):
        for j in ({"name": "Bad Name", "every": "1m", "steps": [{"name": "a", "run": "a.py"}]},
                  {"name": "two", "every": "1m", "daily": "03:00", "steps": [{"name": "a", "run": "a.py"}]},
                  {"name": "none", "steps": [{"name": "a", "run": "a.py"}]},
                  {"name": "nosteps", "every": "1m", "steps": []},
                  {"name": "fast", "every": "2s", "steps": [{"name": "a", "run": "a.py"}]},
                  {"name": "time", "daily": "25:00", "steps": [{"name": "a", "run": "a.py"}]},
                  {"name": "day", "weekly": "funday 03:00", "steps": [{"name": "a", "run": "a.py"}]},
                  {"name": "needs", "every": "1m", "steps": [{"name": "a", "run": "a.py", "needs": "b"}]}):
            with self.assertRaises(ValueError, msg=j["name"]):
                self.s.validate(j)

    def test_triggers(self):
        import datetime as dt
        now = dt.datetime(2026, 11, 30, 10, 0).astimezone()     # a Monday
        t = self.s.make_trigger({"name": "a", "daily": "03:30"}).get_next_fire_time(None, now)
        self.assertEqual((t.day, t.hour, t.minute), (1, 3, 30))
        t = self.s.make_trigger({"name": "a", "weekly": "mon 03:05"}).get_next_fire_time(None, now)
        self.assertEqual((t.day, t.hour, t.minute), (7, 3, 5))
        t = self.s.make_trigger({"name": "a", "cron": "15 * * * *"}).get_next_fire_time(None, now)
        self.assertEqual((t.hour, t.minute), (10, 15))
        self.assertEqual(self.s.parse_duration("30m"), 1800)
        self.assertIsNone(self.s.make_trigger({"name": "a", "service": True}))

    # ---------------------------------------------------------------- conditions
    def test_conditions(self):
        import sonopaths
        (self.tmp / "flag").write_text("x")
        self.assertTrue(self.s.condition("file:flag"))
        self.assertFalse(self.s.condition("!file:flag"))
        self.assertFalse(self.s.condition("no-such-word"))
        self.assertTrue(self.s.conditions(None))
        old = os.environ.get("SONO_PLAYERS_QUEUE_REFILL")
        try:
            os.environ["SONO_PLAYERS_QUEUE_REFILL"] = "0"
            sonopaths.players(refresh=True)
            self.assertFalse(self.s.condition("players.queue_refill"))
            self.assertTrue(self.s.condition("!players.queue_refill"))
        finally:
            if old is None:
                os.environ.pop("SONO_PLAYERS_QUEUE_REFILL", None)
            else:
                os.environ["SONO_PLAYERS_QUEUE_REFILL"] = old
            sonopaths.players(refresh=True)
        os.environ["SONO_EXTRAS_TAGGER"] = "1"
        try:
            self.assertTrue(self.s.condition("extras.tagger"))
        finally:
            del os.environ["SONO_EXTRAS_TAGGER"]

    # ---------------------------------------------------------------- running
    def test_steps_missing_needs_soft_and_exit_code(self):
        ok = self.script("ok.py", "print('fine')\n")
        bad = self.script("bad.py", "import sys; print('broke'); sys.exit(3)\n")
        j = self.job([{"name": "gone", "run": "not-here.py"},
                      {"name": "soft", "run": bad, "soft": True},
                      {"name": "first", "run": ok},
                      {"name": "fails", "run": bad},
                      {"name": "after", "run": ok, "needs": "fails"},
                      {"name": "later", "run": bad}])
        code, res = self.s.run_job(j)
        states = {r["step"]: r["state"] for r in res}
        self.assertEqual(states, {"gone": "not installed", "soft": "failed", "first": "ok", "fails": "failed",
                                  "after": "skipped", "later": "failed"})
        self.assertEqual(code, 3, "the first counted failure's exit code")
        log = (self.tmp / "logs" / "t.log").read_text(encoding="utf-8")
        self.assertIn("first> fine", log)
        self.assertIn("not-here.py is not installed", log)

    def test_ok_exits_mean_not_ready(self):
        s = self.script("wait.py", "import sys; print('nothing to do yet'); sys.exit(3)\n")
        code, res = self.s.run_job(self.job([{"name": "a", "run": s, "ok_exits": [0, 3]}, {"name": "b", "run": s}]))
        self.assertEqual([r["state"] for r in res], ["not ready", "failed"])
        self.assertEqual(code, 3, "only the step without ok_exits fails the job")
        code, res = self.s.run_job(self.job([{"name": "a", "run": s, "ok_exits": [0, 3]}]))
        self.assertEqual(code, 0)

    def test_retry(self):
        s = self.script("flaky.py", """
            import pathlib, sys
            p = pathlib.Path(__file__).with_name('count')
            n = int(p.read_text()) + 1 if p.exists() else 1
            p.write_text(str(n))
            sys.exit(0 if n >= 2 else 1)
            """)
        code, res = self.s.run_job(self.job([{"name": "f", "run": s, "retry": {"times": 1, "wait": 0}}]))
        self.assertEqual(code, 0)
        self.assertEqual((self.tmp / "count").read_text(), "2")

    def test_timeout_stops_the_tree_and_clears_locks(self):
        (self.tmp / "my.lock").write_text("1")
        s = self.script("slow.py", """
            import subprocess, sys, time, pathlib
            code = "import time, pathlib; time.sleep(4); pathlib.Path(" + repr(%r) + ").write_text('child lived')"
            child = subprocess.Popen([sys.executable, '-c', code])
            print('started', flush=True)
            time.sleep(30)
            """ % str(self.tmp / "child.txt"))
        t0 = time.time()
        code, res = self.s.run_job(self.job([{"name": "slow", "run": s, "timeout": 1, "locks": ["my.lock"]}]))
        self.assertEqual(code, 124)
        self.assertLess(time.time() - t0, 10)
        self.assertFalse((self.tmp / "my.lock").exists(), "the step's lock is cleared after a timeout")
        time.sleep(4.5)
        self.assertFalse((self.tmp / "child.txt").exists(), "the child process was stopped with its parent")

    def test_a_stop_is_not_a_failure(self):
        """23 Dec 2026 (fresh-install test): Ctrl+C left two red "exit 124" rows on Health."""
        import threading
        stop, ran = threading.Event(), []
        (self.tmp / "my.lock").write_text("1")
        s = self.script("slow.py", "import time; time.sleep(30)")
        after = self.script("after.py", "import pathlib; pathlib.Path(%r).write_text('ran')" % str(self.tmp / "after.txt"))
        threading.Timer(1, stop.set).start()
        job = self.job([{"name": "slow", "run": s, "locks": ["my.lock"], "retry": {"times": 2, "wait": 0}}, {"name": "after", "run": after}])
        code, res = self.s.run_job(job, stop=stop)
        self.assertEqual((code, [r["state"] for r in res]), (0, ["stopped"]))
        self.assertFalse((self.tmp / "my.lock").exists())
        self.assertFalse((self.tmp / "after.txt").exists())
        self.s.set_status(job["name"], state="idle", last_exit=0)
        sch = self.s.Scheduler(services=False)
        with mock.patch.object(self.s, "run_job", lambda *a, **k: (code, res)), mock.patch.object(self.s, "_record", lambda *a: ran.append(a)):
            sch._timed(job)
        st = json.loads(self.s.STATUS_FILE.read_text(encoding="utf-8"))["jobs"][job["name"]]
        self.assertEqual((st["state"], st["last_exit"], ran), ("stopped", 0, []))

    def test_a_stop_between_two_steps_is_not_a_finished_job(self):
        import threading
        stop, s = threading.Event(), self.script("ok.py", "pass")

        def one(*a):
            stop.set()                                         # Sonomill is stopped as the first step ends by itself
            return 0, ""
        code, res = self.s.run_job(self.job([{"name": "a", "run": s}, {"name": "b", "run": s}, {"name": "c", "run": s}]), stop=stop, runner=one)
        self.assertEqual([(r["step"], r["state"]) for r in res], [("a", "ok"), ("b", "stopped")])

    def test_a_step_for_each_listener_counts_like_any_other(self):
        s, codes = self.script("each.py", "pass"), {}
        each, after = {"name": "each", "run": s, "per_user": "mixes"}, {"name": "after", "run": s, "needs": "each"}

        def go(u2, u3, **more):
            codes.update(u2=u2, u3=u3)
            with mock.patch.object(self.s, "_others", lambda f: ["u2", "u3"]):
                code, res = self.s.run_job(self.job([dict(each, **more), after]), runner=lambda a, t, env, *r: (codes.get(env.get("SONO_UID"), 0), ""))
            return code, res[-1]["state"]
        self.assertEqual(go(0, 0), (0, "ok"))
        self.assertEqual(go(3, 0), (3, "skipped"))
        self.assertEqual(go(0, 4), (4, "skipped"))
        self.assertEqual(go(0, 4, soft=True), (0, "skipped"))

    def test_the_run_log_names_the_step_that_failed(self):
        from sonomill.ops import runlog
        rows = []
        with mock.patch.object(runlog, "_append", rows.append):
            self.s._record("backup", 3, [{"step": "backup", "state": "failed"}], 1)
            self.s._record("backup", 1, [{"step": "-", "state": "crashed", "why": "no disk"}], 1)
            self.s._record("backup", 0, [{"step": "backup", "state": "ok"}], 1)
        self.assertEqual([r["error"] for r in rows], ["in the step backup", "no disk", None])

    def test_a_failure_reads_as_a_sentence(self):
        j = {"title": "Playlist sync and tagging", "last_exit": 124, "last_end": "2026-12-22T23:50:08", "steps": [{"step": "sync", "state": "failed"}]}
        self.assertEqual(self.s.failure_text("library-sync", j),
                         "Playlist sync and tagging took too long and was stopped at 23:50, in the step sync. The log is on System > Jobs.")
        self.assertIn("nightly failed (code 3).", self.s.failure_text("nightly", {"last_exit": 3}))

    def test_per_user_args_if_env_and_placeholders(self):
        s = self.script("who.py", "import os, sys; print('uid=%s args=%s k=%s' % (os.environ.get('SONO_UID'), sys.argv[1:], os.environ.get('K')))\n")
        (self.tmp / "apply.flag").write_text("x")
        self.s._others = lambda feature: ["u2", "u3"] if feature == "mixes" else []
        try:
            j = self.job([{"name": "w", "run": s, "args": ["{nav}"], "args_if": {"file:apply.flag": ["--apply"], "file:nope": ["--no"]},
                           "env": {"K": "v"}},
                          {"name": "each", "run": s, "per_user": "mixes"},
                          {"name": "nobody", "run": s, "per_user": "digest"}])
            code, res = self.s.run_job(j)
        finally:
            import importlib
            importlib.reload(self.s)
            self.s.HERE, self.s.LOG_DIR, self.s.STATUS_FILE = self.tmp, self.tmp / "logs", self.tmp / "status.json"
        self.assertEqual(code, 0)
        self.assertEqual([r["step"] for r in res], ["w", "each[u2]", "each[u3]", "nobody"])
        log = (self.tmp / "logs" / "t.log").read_text(encoding="utf-8")
        self.assertIn("uid=None args=%r k=v" % [str(self.tmp), "--apply"], log)
        self.assertIn("each[u2]> uid=u2", log)
        self.assertIn("each[u3]> uid=u3", log)
        self.assertNotIn("--no", log)

    def test_dry_run_runs_nothing(self):
        s = self.script("touch.py", "import pathlib; pathlib.Path(__file__).with_name('ran').write_text('x')\n")
        code, res = self.s.run_job(self.job([{"name": "a", "run": s}]), dry=True)
        self.assertEqual((code, res[0]["state"]), (0, "dry run"))
        self.assertFalse((self.tmp / "ran").exists())

    def test_ps1_is_windows_only(self):
        self.script("x.ps1", "Write-Host hi\n")
        cmd = self.s.command({"run": "x.ps1"})
        if os.name == "nt":
            self.assertEqual(cmd[0], "powershell.exe")
        else:
            self.assertIsNone(cmd)
            code, res = self.s.run_job(self.job([{"name": "p", "run": "x.ps1"}]))
            self.assertEqual((code, res[0]["state"]), (0, "windows only"))

    def test_status_file(self):
        self.s.set_status("a", state="idle", last_exit=0)
        st = self.s.read_status()
        self.assertEqual(st["jobs"]["a"]["last_exit"], 0)
        self.assertIn("updated", st)


class SaysWhenItRuns(unittest.TestCase):
    """23 Dec 2026, fresh-install test: `sonomill run` printed its job names and then nothing, so it looked stuck."""
    def setUp(self):
        from unittest import mock
        from sonomill.ops import scheduler
        self.S, self.said = scheduler, []
        self.st = {}
        for p in (mock.patch.dict(scheduler._status, {"jobs": {"dashboard": self.st}}),
                  mock.patch.dict(os.environ, {"DASH_PORT": "4999"})):
            p.start()
            self.addCleanup(p.stop)
        self.d = scheduler.Scheduler()

    def announce(self, answers, **kw):
        """answers: what the dashboard says at each look (its uptime, or None); the scheduler is stopped after the last one."""
        left = list(answers)

        def uptime():
            v = left.pop(0)
            if not left:
                self.d.stop.set()
            return v() if callable(v) else v
        self.d.svc_running.add("dashboard")
        return self.d._announce(self.said.append, uptime, every=0, **kw)

    def test_says_where_to_go_once_the_dashboard_answers(self):
        self.assertTrue(self.announce([None, None, 1, None]))
        self.assertIn("Starting Sonomill", self.said[0])
        self.assertIn("Sonomill is running. Open http://127.0.0.1:4999", self.said[1])

    def test_another_sonomill_on_the_port_is_not_ours(self):
        def ours_stops():
            self.st.update(state="restarting", last_exit=1, why="Port 4999 is busy: in use")
            return 5000
        self.assertFalse(self.announce([5000, ours_stops, 5000]))
        self.assertFalse(any("is running" in x for x in self.said), self.said)
        self.assertEqual(sum("Port 4999 is busy" in x for x in self.said), 1)      # said once, not at every look
        self.assertTrue(any("dashboard.log" in x for x in self.said))

    def test_a_dashboard_that_starts_at_the_second_try(self):
        self.st.update(state="restarting", last_exit=3)
        self.assertTrue(self.announce([None, 1, None]))
        self.assertIn("stopped with code 3", self.said[1])
        self.assertTrue(any("is running" in x for x in self.said[2:]), self.said)

    def test_a_slow_start_is_said_once(self):
        self.assertFalse(self.announce([None, None, None], slow=-1))
        self.assertEqual(sum("doesn't answer yet" in x for x in self.said), 1)

    def test_nothing_answers(self):
        self.assertIsNone(self.S._uptime("http://127.0.0.1:1"))


if __name__ == "__main__":
    unittest.main()
