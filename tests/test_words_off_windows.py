"""What Docker and Linux installs read (26 Dec 2026, a brand-new Docker install opened page by page): no Windows steps, no Python error
names for a program that simply isn't there, and the schedule in the server's own time."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "dashboard"), str(ROOT / "dashboard" / "panels")]
import listeners  # noqa: E402
import server_power  # noqa: E402
from sonomill.ops import funnelstat  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "schedulesettings.js"


class NoTailscale(unittest.TestCase):
    def test_a_missing_tailscale_is_said_in_words(self):
        with mock.patch.object(funnelstat.subprocess, "run", side_effect=FileNotFoundError("tailscale")):
            row = funnelstat.health_row()
        self.assertEqual(row["level"], "info")
        self.assertIn("Tailscale isn't on this computer", row["text"])
        self.assertNotIn("Error", row["text"])

    def test_another_problem_still_names_itself(self):
        with mock.patch.object(funnelstat.subprocess, "run", side_effect=subprocess.TimeoutExpired("tailscale", 15)):
            self.assertIn("TimeoutExpired", funnelstat.health_row()["text"])


class FailedLogins(unittest.TestCase):
    def test_no_docker_command(self):
        with mock.patch.object(listeners, "_fl", {"t": 0.0, "v": None}), \
                mock.patch.object(funnelstat, "failed_logins", return_value={"web": 0, "api": 0, "lockouts": 0, "error": "FileNotFoundError"}):
            row = listeners._failed_row({})
        self.assertEqual((row["level"], "Error" in row["text"]), ("info", False))
        self.assertIn("not counted", row["text"])


class Power(unittest.TestCase):
    def test_powershell_only_on_windows(self):
        with mock.patch.object(server_power.urllib.request, "urlopen", side_effect=OSError("refused")):
            text = json.dumps(server_power.get())
        self.assertEqual("PowerShell" in text, os.name == "nt")


class FirstMinutes(unittest.TestCase):
    """The dashboard of a new install starts a few seconds before the scheduler has written its first status."""
    def test_a_missing_status_is_looked_at_again_soon(self):
        from sonomill.ops import feedhealth, scheduler
        now, seen = [1000.0], [None]
        good = {"jobs": {"backup": {"last_exit": 0}}}
        with mock.patch.object(feedhealth, "_task_cache", {"t": 0, "rows": None}), mock.patch.object(feedhealth.sonopaths, "SCHEDULER", "builtin"), \
                mock.patch.object(feedhealth.time, "time", lambda: now[0]), mock.patch.object(scheduler, "read_status", lambda: seen[0]):
            self.assertEqual(feedhealth._task_checks()[0]["level"], "bad")
            seen[0] = good; now[0] += 16
            self.assertEqual(feedhealth._task_checks()[0]["level"], "ok")
            seen[0] = None; now[0] += 200                    # an answer is still kept for five minutes
            self.assertEqual(feedhealth._task_checks()[0]["level"], "ok")

    def test_jobs_that_never_ran_are_not_counted_as_failed(self):
        import tasks
        from datetime import datetime
        from sonomill.ops import scheduler
        t = datetime.now().isoformat()
        st = {"updated": t, "jobs": {"a": {"last_exit": 0, "last_end": t}, "b": {}, "c": {}, "_scheduler": {"heartbeat": t}}}
        with mock.patch.object(scheduler, "read_status", lambda: st):
            self.assertEqual(tasks._builtin()["summary"], "1 of 1 last runs ok, 2 not run yet")


@unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
class ServerTime(unittest.TestCase):
    def test_next_run_is_the_servers_clock_wherever_the_browser_is(self):
        src = JS.read_text(encoding="utf-8")
        fn = src[src.index("function when(iso)"):src.index("function usual(")]
        for zone in ("America/Port_of_Spain", "UTC", "Asia/Tokyo"):
            out = subprocess.run(["node", "-e", fn + "process.stdout.write(when('2026-12-26T03:30:00+00:00'))"], capture_output=True, text=True,
                                 env=dict(os.environ, TZ=zone, LANG="en_US.UTF-8"), timeout=30).stdout
            self.assertRegex(out, r"^Sat,? 0?3:30", zone)


if __name__ == "__main__":
    unittest.main()
