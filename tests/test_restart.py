"""Roadmap 64 step 1: Restart Sonomill from System > Machines. The dashboard only writes a request; Sonomill's scheduler or
the Sonomill Updater restarts the services. Every command is faked; nothing is stopped or started."""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from sonomill.ops import scheduler  # noqa: E402
import updater as UP  # noqa: E402
from sonomill.ops import restart as R  # noqa: E402
from test_updater import Base, Ctx  # noqa: E402

NOW = time.time()


def sched_status(services=True, beat_age=30, dash="running"):
    beat = (datetime.fromtimestamp(NOW) - timedelta(seconds=beat_age)).isoformat()
    return {"services": services, "jobs": {"_scheduler": {"heartbeat": beat}, "dashboard": {"state": dash}}}


class Route(unittest.TestCase):
    def test_scheduler_that_runs_the_dashboard_restarts_it(self):
        r = R.route(NOW, sched_status(), {}, "git")
        self.assertEqual(r["how"], "scheduler")

    def test_stale_or_service_free_scheduler_is_not_used(self):
        for st in (sched_status(beat_age=600), sched_status(services=False), sched_status(dash="runs elsewhere"), {}):
            self.assertIsNone(R.route(NOW, st, {}, "git")["how"], st)

    def test_windows_tasks_and_docker_go_through_a_running_updater(self):
        seen = {"seen_at": NOW - 600}
        self.assertEqual(R.route(NOW, {}, seen, "windows")["how"], "updater")
        self.assertEqual(R.route(NOW, {}, seen, "docker")["how"], "updater")
        r = R.route(NOW, {}, {"seen_at": NOW - 7200}, "windows")
        self.assertIsNone(r["how"])
        self.assertIn("hasn't run", r["why"])

    def test_no_way_says_how_to_restart_by_hand(self):
        self.assertIn("docker compose restart", R.route(NOW, {}, {}, "container")["why"])
        self.assertIn("sonomill run", R.route(NOW, {}, {}, "pipx")["why"])


class SchedulerSide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Path(self.tmp.name) / "restart-request.json"

    def test_request_is_taken_once_and_stale_ones_dropped(self):
        scheduler.request_restart("milique", path=self.f, now=NOW)
        self.assertEqual(scheduler.take_restart(self.f, now=NOW + 5)["by"], "milique")
        self.assertIsNone(scheduler.take_restart(self.f, now=NOW + 5))
        scheduler.request_restart("x", path=self.f, now=NOW - 2 * 3600)
        self.assertIsNone(scheduler.take_restart(self.f, now=NOW))
        self.assertFalse(self.f.exists())
        self.f.write_text("{not json", encoding="utf-8")
        self.assertIsNone(scheduler.take_restart(self.f, now=NOW))

    def test_every_service_is_stopped_and_started_again_timed_jobs_untouched(self):
        s = scheduler.Scheduler(services=True)
        halts = {n: threading.Event() for n in ("dashboard", "listener-page")}
        for n, h in halts.items():
            t = threading.Thread(target=h.wait)
            t.start()
            s.service_threads[n] = (t, h, "fp")
        with mock.patch.object(scheduler.Scheduler, "_sync_services") as sync, \
             mock.patch.object(scheduler, "set_status") as st, mock.patch("builtins.print"):
            names = s._restart_services({"by": "milique"})
        self.assertEqual(names, ["dashboard", "listener-page"])
        self.assertTrue(all(h.is_set() for h in halts.values()))
        self.assertEqual(s.service_threads, {})
        sync.assert_called_once()                    # _sync_services starts each one again
        self.assertEqual(st.call_args.kwargs["restarted"], names)


class UpdaterSide(Base):
    def setUp(self):
        super().setUp()
        self.old_rr = UP.RESTART_REQUEST
        UP.RESTART_REQUEST = str(self.d / "restart.json")
        os.environ["SONO_UPDATE_LAYOUT"] = "windows"

    def tearDown(self):
        UP.RESTART_REQUEST = self.old_rr
        super().tearDown()

    def test_windows_tasks_stopped_started_and_checked(self):
        rec = UP.restart(by="milique", now=NOW)
        self.assertEqual(rec["result"], "done", rec)
        cmds = self.cmd_text()
        self.assertTrue(any("Stop-ScheduledTask" in c for c in cmds))
        self.assertTrue(any("Start-ScheduledTask" in c for c in cmds))
        # a restart never switches the code. Whole words: the commands name this test's folder, and a random one had "pip" in it (2 Jan)
        self.assertFalse(any(w in c.split() for c in cmds for w in ("checkout", "pip")))
        self.assertEqual(UP.load()["last_restart"]["by"], "milique")
        self.assertEqual(self.notes, [])

    def test_service_that_stays_down_is_reported(self):
        probes = {"n": 0}

        def probe(url):
            probes["n"] += 1
            if probes["n"] <= 2:                     # before: both answer
                return True
            return url in UP.PROBES["dashboard"]     # after: the listener page never comes back
        UP._probe = probe
        rec = UP.restart(now=NOW)
        self.assertEqual(rec["result"], "failed")
        self.assertIn("listener page", rec["message"])
        self.assertEqual(self.notes[-1][1], "bad")

    def test_not_during_an_update_and_not_on_other_layouts(self):
        self.assertTrue(UP._lock())
        try:
            self.assertEqual(UP.restart(now=NOW)["result"], "stopped")
        finally:
            UP._unlock()
        self.assertEqual(UP.restart(lay="git", now=NOW)["result"], "stopped")
        self.assertEqual(self.f.cmds, [])

    def test_tick_takes_a_restart_first(self):
        UP.request_restart("milique", now=NOW)
        rec = UP.tick(now=NOW + 60)
        self.assertEqual(rec["result"], "done")
        self.assertIsNone(UP.restart_pending())
        UP.request_restart("old", now=NOW - 2 * 3600)
        self.assertIsNone(UP.tick(now=NOW))              # stale: dropped, and nothing else is due
        self.assertIsNone(UP.restart_pending())


class Panel(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("restart_panel_test64", ROOT / "dashboard" / "panels" / "restart.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)

    def test_asks_first_then_requests(self):
        c = Ctx()
        with mock.patch.object(R, "route", return_value={"how": "scheduler", "why": ""}), \
             mock.patch.object(R, "request", return_value=(True, "Restarting.")) as req:
            code, body = self.P.act("restart", {}, c)
        self.assertEqual((code, body["ok"]), (200, True))
        self.assertEqual(len(c.asked), 1)
        req.assert_called_once_with(by="milique")

    def test_refused_from_outside_and_when_nothing_can_restart(self):
        c = Ctx()
        c.proxied = False
        self.assertEqual(self.P.act("restart", {}, c)[0], 403)
        with mock.patch.object(R, "route", return_value={"how": None, "why": "Restart it by hand."}):
            code, body = self.P.act("restart", {}, Ctx())
        self.assertEqual((code, body["error"]), (409, "Restart it by hand."))

    def test_stop_asks_first_and_says_how_to_start_again(self):
        """23 Dec 2026: without a window there is nothing to close, so the card can stop Sonomill."""
        c = Ctx()
        with mock.patch.object(R, "can_stop", return_value={"ok": True, "text": "To start it again, run sonomill start."}), \
                mock.patch.object(scheduler, "request_stop") as req, mock.patch.object(R, "route", return_value={"how": "scheduler", "why": ""}):
            code, body = self.P.act("stop", {}, c)
            items = [i["id"] for b in self.P.get()["blocks"] if b["type"] == "actions" for i in b["items"]]
        self.assertEqual((code, items), (200, ["restart", "stop"]))
        self.assertIn("sonomill start", c.asked[0])
        req.assert_called_once_with(by="milique")
        with mock.patch.object(R, "can_stop", return_value={"ok": False, "text": "docker compose stop"}), mock.patch.object(scheduler, "request_stop") as req:
            self.assertEqual(self.P.act("stop", {}, Ctx())[0], 409)
        far = Ctx()
        far.proxied = False
        self.assertEqual(self.P.act("stop", {}, far)[0], 403)
        req.assert_not_called()

    def test_button_only_when_something_can_restart(self):
        with mock.patch.object(R, "route", return_value={"how": None, "why": "by hand"}), \
             mock.patch.object(R, "last", return_value=None):
            g = self.P.get()
        self.assertFalse(any(b["type"] == "actions" for b in g["blocks"]))
        with mock.patch.object(R, "route", return_value={"how": "updater", "why": "ok"}), \
             mock.patch.object(R, "last", return_value={"at": NOW, "by": "milique", "result": "done", "message": "Restarted."}):
            g = self.P.get()
        self.assertTrue(any(b["type"] == "actions" for b in g["blocks"]))
        self.assertIn("by milique", json.dumps(g["blocks"]))


if __name__ == "__main__":
    unittest.main()
