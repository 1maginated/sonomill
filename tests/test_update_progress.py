"""15 Dec 2026: Install now shows its progress. The button only queued a request for the next 15-minute tick, so after a
reload the page still showed the old version with nothing waiting in sight. Now the dashboard starts the Sonomill Updater
task at once on Windows (schtasks /Run, the task runs on its own, never inside the dashboard), and Settings > Updates
shows "queued, starts by HH:MM" and then "Installing" until the run ends."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import updater as UP  # noqa: E402
from test_updater import Base, Ctx  # noqa: E402


class StartNow(Base):
    def setUp(self):
        super().setUp()
        self.old_env = os.environ.get("SONO_UPDATE_LAYOUT")
        os.environ["SONO_UPDATE_LAYOUT"] = "windows"

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("SONO_UPDATE_LAYOUT", None)
        else:
            os.environ["SONO_UPDATE_LAYOUT"] = self.old_env
        super().tearDown()

    def test_runs_the_updater_task(self):
        UP.request("v0.3.0", now=1000)
        self.assertTrue(UP.start_now(now=1000))
        self.assertEqual(self.f.cmds, [["schtasks", "/Run", "/TN", UP.UPDATER_TASK]])
        self.assertEqual(UP.pending()["kicked_at"], 1000)

    def test_failed_start_leaves_the_request_for_the_next_tick(self):
        self.f.fail.add("schtasks")
        UP.request("v0.3.0", now=1000)
        self.assertFalse(UP.start_now(now=1000))
        self.assertEqual(UP.pending()["tag"], "v0.3.0")
        self.assertNotIn("kicked_at", UP.pending())

    def test_nothing_to_start_without_a_request(self):
        self.assertFalse(UP.start_now(now=1000))
        self.assertEqual(self.f.cmds, [])

    def test_only_the_windows_layout_starts_a_task(self):
        os.environ["SONO_UPDATE_LAYOUT"] = "git"
        UP.request("v0.3.0", now=1000)
        self.assertFalse(UP.start_now(now=1000))
        self.assertEqual(self.f.cmds, [])

    def test_panel_install_starts_it_and_says_so(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("updates_panel_progress", ROOT / "dashboard" / "panels" / "updates.py")
        P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(P)
        UP.UC.check(now=1000)
        code, body = P.act("install", {"tag": "v0.3.0"}, Ctx())
        self.assertEqual(code, 200, body)
        self.assertIn("now", body["message"])
        self.assertEqual(self.f.cmds, [["schtasks", "/Run", "/TN", UP.UPDATER_TASK]])
        self.assertEqual(P.get()["data"]["updater"]["progress"]["state"], "queued")


class Progress(Base):
    def test_nothing_going_on(self):
        self.assertIsNone(UP.progress(now=5000)["state"])

    def test_queued_starts_by_the_next_tick(self):
        UP.tick(now=1000)                                   # the updater ran at 1000, so the next tick is by 1900
        UP.request("v0.3.0", now=1200)
        p = UP.progress(now=1300)
        self.assertEqual((p["state"], p["tag"], p["starts_by"], p["starting_now"]), ("queued", "v0.3.0", 1000 + UP.TICK_S, False))

    def test_queued_without_a_recent_tick_has_no_time(self):
        UP.request("v0.3.0", now=1200)
        self.assertIsNone(UP.progress(now=1300)["starts_by"])

    def test_queued_and_started(self):
        UP.request("v0.3.0", now=1200)
        UP._write(UP.REQUEST, dict(UP.pending(), kicked_at=1200))
        self.assertTrue(UP.progress(now=1260)["starting_now"])
        self.assertFalse(UP.progress(now=1200 + 600)["starting_now"])

    def test_installing_while_the_run_record_says_running(self):
        UP._write(UP.STATE, {"last": {"tag": "v0.3.0", "to_version": "0.3.0", "result": "running", "started_at": 1000,
                                      "steps": [{"step": "backup", "ok": True}]}})
        p = UP.progress(now=1100)
        self.assertEqual((p["state"], p["tag"], p["version"], p["step"]), ("installing", "v0.3.0", "0.3.0", "backup"))

    def test_the_step_it_is_on_since_when_and_the_backups_own_progress(self):
        """Roadmap 47b: the backup took minutes on a busy PC, and the page showed nothing in that time."""
        progress = Path(self.d) / "backup-progress.json"
        self.addCleanup(setattr, UP, "BACKUP_PROGRESS", UP.BACKUP_PROGRESS)
        UP.BACKUP_PROGRESS = str(progress)
        run = {"tag": "v0.3.0", "to_version": "0.3.0", "result": "running", "started_at": 1000, "steps": [{"step": "checks", "ok": True}],
               "now": {"step": "backup", "since": 1010}}
        UP._write(UP.STATE, {"last": run, "usual": {"backup": 40}})
        progress.write_text('{"phase": "files", "percent": 43, "t": 1030}', encoding="utf-8")
        p = UP.progress(now=1035)
        self.assertEqual((p["step"], p["since"], p["usual"], p["slow"], p["backup"]),
                         ("backup", 1010, 40, False, {"phase": "files", "percent": 43}))
        self.assertTrue(UP.progress(now=1200)["slow"])
        progress.write_text('{"phase": "files", "percent": 9, "t": 500}', encoding="utf-8")      # left by a killed run
        self.assertIsNone(UP.progress(now=1035)["backup"])

    def test_an_install_says_what_it_does_and_remembers_how_long_it_took(self):
        seen = []
        real = UP._backup

        def backup(stamp):
            seen.append(UP.progress()["step"])
            return real(stamp)
        self.addCleanup(setattr, UP, "_backup", real)
        UP._backup = backup
        self.assertEqual(UP.install("v0.2.1", lay="git")["result"], "done")
        self.assertEqual(seen, ["backup"])
        st = UP.load()
        self.assertNotIn("now", st["last"])
        self.assertEqual(sorted(st["usual"]), ["backup", "checks", "health", "switch"])

    def test_a_run_that_crashed_long_ago_is_not_installing(self):
        UP._write(UP.STATE, {"last": {"tag": "v0.3.0", "result": "running", "started_at": 1000, "steps": []}})
        self.assertIsNone(UP.progress(now=1000 + 3 * 3600)["state"])

    def test_a_second_run_leaves_the_running_record_alone(self):
        UP._write(UP.STATE, {"last": {"tag": "v0.3.0", "result": "running", "started_at": 1000, "steps": []}})
        Path(UP.LOCK).write_text("1")
        self.assertEqual(UP.install("v0.3.0", lay="git")["result"], "stopped")
        self.assertEqual(UP.load()["last"]["result"], "running")

    def test_finished_run_is_not_installing(self):
        UP.tick(now=1000)
        UP.request("v0.3.0", now=1000)
        UP.tick(now=1001)
        self.assertEqual(UP.load()["last"]["result"], "done")
        self.assertIsNone(UP.progress(now=1002)["state"])


class Page(unittest.TestCase):
    """The page and the popup read the progress; the popup stays quiet while an install is queued or running."""
    def test_settings_page(self):
        js = (ROOT / "dashboard/static/app/js/pages/updatesettings.js").read_text(encoding="utf-8")
        self.assertIn("progress", js)
        self.assertIn("Installing", js)
        self.assertIn("setTimeout", js)       # it checks again by itself until the install ends

    @unittest.skipUnless(__import__("shutil").which("node"), "Node is not installed")
    def test_the_line_while_the_backup_runs(self):
        import json
        import re
        import subprocess
        js = (ROOT / "dashboard/static/app/js/pages/updatesettings.js").read_text(encoding="utf-8")
        part = js[js.index("const STEP = {"):js.index("function updaterHtml")]
        rows = [{"state": "installing", "version": "0.3.0", "step": "backup", "since": 1000, "usual": 40, "slow": True,
                 "backup": {"phase": "files", "percent": 43}},
                {"state": "installing", "version": "0.3.0", "step": "switch", "since": 1000, "usual": None, "slow": False, "backup": None}]
        script = "const esc = String;\n%s\nconsole.log(JSON.stringify(%s.map(progressHtml)));" % (part, json.dumps(rows))
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        busy, plain = json.loads(out.stdout)
        self.assertIn("backing up (saving the files, 43%). Since ", busy)
        self.assertIn("last time it took 40 seconds. It takes longer than usual", busy)
        self.assertIn('aria-valuenow="43"', busy)
        self.assertRegex(re.sub(r"<[^>]+>", "", plain), r"switching to the new version\. Since [^.]+\. The dashboard")
        self.assertNotIn("progressbar", plain)

    @unittest.skipUnless(__import__("shutil").which("node"), "Node is not installed")
    def test_a_version_that_waits_names_the_jobs(self):
        import json
        import subprocess
        js = (ROOT / "dashboard/static/app/js/pages/updatesettings.js").read_text(encoding="utf-8")
        part = js[js.index("function heldHtml"):js.index("function nowHtml")]
        rows = [{"updater": {"held": "Lookup needs durable.py.", "progress": {"state": None}}}, {"updater": {"held": None}},
                {"updater": {"held": "Lookup needs durable.py.", "progress": {"state": "installing"}}}]
        out = subprocess.run(["node", "-e", "const esc = s => String(s).toUpperCase();\n%s\nconsole.log(JSON.stringify(%s.map(heldHtml)));" % (part, json.dumps(rows))],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        waits, fine, busy = json.loads(out.stdout)
        self.assertIn("LOOKUP NEEDS DURABLE.PY.", waits)                    # escaped
        self.assertEqual((fine, busy), ("", ""))

    def test_popup(self):
        js = (ROOT / "dashboard/static/app/js/updatepopup.js").read_text(encoding="utf-8")
        self.assertIn("progress", js)


if __name__ == "__main__":
    unittest.main()
