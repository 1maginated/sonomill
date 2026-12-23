"""Docker fresh install on Linux (G3a, 9 Dec 2026): what a clean Ubuntu + Docker Engine install showed on its first hour.

Covered: the scheduler's status file is written whole while its lock is held, so two threads (a service starting while the
main thread updates a timed job) cannot interleave their writes into invalid JSON; the minute heartbeat runs late instead of
being dropped when the scheduler wakes more than a second late (a clock step, a busy CPU), so the health check stays green;
feedhealth.py believes the scheduler's status file about the Now Playing poll when the poll runs in another container.
"""
import json, shutil, sys, tempfile, threading, time, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

try:
    import apscheduler  # noqa: F401
    HAVE_APS = True
except ImportError:
    HAVE_APS = False


class StatusFileWrites(unittest.TestCase):
    def setUp(self):
        from sonomill.ops import scheduler
        self.s = scheduler
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-g3a-"))
        self._saved, self._jobs = scheduler.STATUS_FILE, dict(scheduler._status)
        scheduler.STATUS_FILE = self.tmp / "scheduler-status.json"
        scheduler._status.clear()
        scheduler._status["jobs"] = {}

    def tearDown(self):
        self.s.STATUS_FILE = self._saved
        self.s._status.clear()
        self.s._status.update(self._jobs)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_file_is_replaced_while_the_lock_is_held(self):
        held = []
        real = self.s.replace_retry

        def spy(path, target):
            held.append(self.s._status_lock.locked())
            return real(path, target)

        with mock.patch.object(self.s, "replace_retry", spy):
            self.s.set_status("nowplaying-poll", state="running")
        self.assertEqual(held, [True], "two writers sharing the .tmp file must take turns")

    def test_many_threads_leave_valid_json(self):
        def worker(n):
            for i in range(60):
                self.s.set_status("job%d" % n, state="x" * ((i * 7 + n) % 50), last_start=self.s._now())

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        st = json.loads(self.s.STATUS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(len(st["jobs"]), 8)


@unittest.skipUnless(HAVE_APS, "apscheduler is not installed (pip install -r requirements.txt)")
class HeartbeatRunsLate(unittest.TestCase):
    def test_reload_job_is_never_dropped_for_being_late(self):
        from sonomill.ops import scheduler
        added = {}

        class FakeSched:
            def __init__(self, **kw):
                pass

            def start(self):
                pass

            def add_job(self, func, trigger=None, **kw):
                added[kw.get("id")] = kw

            def get_job(self, _id):
                return None

            def get_jobs(self):
                return []

            def shutdown(self, wait=False):
                pass

        sch = scheduler.Scheduler(services=False, timed=False)
        sch.stop.set()
        with mock.patch("apscheduler.schedulers.background.BackgroundScheduler", FakeSched), \
                mock.patch.object(scheduler, "load_jobs", return_value=[]), \
                mock.patch.object(scheduler, "set_status"), mock.patch.object(scheduler, "read_status", return_value=None):
            try:
                sch.run()
            except Exception:
                pass
        self.assertIn("_reload", added)
        self.assertIn("misfire_grace_time", added["_reload"])
        self.assertIsNone(added["_reload"]["misfire_grace_time"], "None = run however late; 1 s (the default) drops it")


class PollInAnotherContainer(unittest.TestCase):
    def rows(self, status):
        from sonomill.ops import feedhealth
        with tempfile.TemporaryDirectory() as d:
            if status is not None:
                (Path(d) / "scheduler-status.json").write_text(json.dumps(status), encoding="utf-8")
            with mock.patch.object(feedhealth, "DIGEST", Path(d)), \
                    mock.patch.object(feedhealth, "_http_ok", return_value=True), \
                    mock.patch.object(feedhealth, "_proc_running", return_value=False):
                return {r["key"]: r for r in feedhealth.check()}

    def status(self, beat_age_s, state="running"):
        beat = datetime.fromtimestamp(time.time() - beat_age_s).replace(microsecond=0).isoformat()
        return {"jobs": {"_scheduler": {"state": "running", "heartbeat": beat},
                         "nowplaying-poll": {"state": state, "trigger": "service"}}}

    def test_scheduler_says_running(self):
        row = self.rows(self.status(30))["feed:poller"]
        self.assertNotEqual(row["level"], "bad", row["text"])
        self.assertIn("Now Playing poll running", row["text"])

    def test_stale_scheduler_is_not_believed(self):
        self.assertEqual(self.rows(self.status(3600))["feed:poller"]["level"], "bad")

    def test_restarting_poll_is_not_running(self):
        self.assertEqual(self.rows(self.status(30, state="restarting"))["feed:poller"]["level"], "bad")

    def test_no_status_file_keeps_the_old_answer(self):
        self.assertEqual(self.rows(None)["feed:poller"]["level"], "bad")


if __name__ == "__main__":
    unittest.main()
