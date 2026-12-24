r"""Cleanup stage 3: the original Windows scheduled-task setup is optional and lives in contrib/windows. The built-in
scheduler is the supported way to run Sonomill; these scripts only register Windows tasks for servers that want them."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRIB = ROOT / "contrib" / "windows"
from tests.repofiles import files, present  # noqa: E402  (live installs: only tracked files count)
REGISTER = ("Register-BootCheckTask.ps1", "Register-DigestTask.ps1", "Register-DiscoveryTask.ps1",
            "Register-MorningCheckTask.ps1", "Register-NowPlayingPollTask.ps1", "Register-SonowebTask.ps1",
            "Register-DashboardTask.ps1", "Register-HwMonitorTask.ps1", "Register-BackupTask.ps1",
            "Register-TempoTiersTask.ps1", "Register-HealthAlertsTask.ps1")


class ContribWindows(unittest.TestCase):
    def test_register_scripts_moved(self):
        for name in REGISTER:
            self.assertTrue((CONTRIB / name).is_file(), name)
        self.assertEqual(sorted(p.name for p in files(ROOT, "Register-*.ps1")), [])
        self.assertEqual(sorted(p.name for p in files(ROOT / "dashboard", "Register-*.ps1")), [])

    def test_each_script_finds_the_app_two_folders_up(self):
        for name in REGISTER:
            src = (CONTRIB / name).read_text(encoding="utf-8")
            m = re.search(r"^\$(Nav|here) = (.+)$", src, re.M)
            self.assertIsNotNone(m, name)
            self.assertIn(r"Join-Path $PSScriptRoot '..\..'", m.group(2), name)

    def test_guide_moved_and_linked(self):
        self.assertFalse(present(ROOT / "docs" / "WINDOWS-TASKS.md"))
        guide = (CONTRIB / "README.md").read_text(encoding="utf-8")
        self.assertIn("contrib\\windows\\Register-DigestTask.ps1", guide)
        self.assertIn("(../../INSTALL.md)", guide)
        self.assertIn("contrib/windows/README.md", (ROOT / "INSTALL.md").read_text(encoding="utf-8"))

    def test_backup_task_runs_the_shipped_backup_every_night(self):
        src = (CONTRIB / "Register-BackupTask.ps1").read_text(encoding="utf-8")
        self.assertIn("'-m sonomill.ops.backup run'", src)
        self.assertIn("-WorkingDirectory $Nav", src)
        self.assertIn("-Daily -At 2:30AM", src)
        self.assertNotRegex(src, r"(?i)c:\\(users|navidrome)")
        docs = (ROOT / "docs" / "BACKUPS.md").read_text(encoding="utf-8")
        self.assertIn(r"contrib\windows\Register-BackupTask.ps1", docs)

    def test_health_alerts_task_runs_as_often_as_the_built_in_job(self):
        """24 Dec 2026: no Windows task started this job, so an install on Windows tasks never sent a phone alert."""
        import json
        src = (CONTRIB / "Register-HealthAlertsTask.ps1").read_text(encoding="utf-8")
        job = next(j for j in json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
                   if j["name"] == "health-alerts")
        self.assertIn("New-TimeSpan -Minutes %s)" % job["every"].rstrip("m"), src)
        self.assertIn("'-m sonomill.ops.health_alerts'", src)
        self.assertIn("-WorkingDirectory $Nav", src)
        self.assertNotRegex(src, r"(?i)c:\\(users|navidrome)")
        self.assertIn("Register-HealthAlertsTask.ps1", (CONTRIB / "README.md").read_text(encoding="utf-8"))

    def test_tempo_tiers_task_runs_the_weekly_job(self):
        """15 Dec 2026: the built-in scheduler's weekly tempo-tiers job, as a Windows task (the server had none)."""
        import json
        src = (CONTRIB / "Register-TempoTiersTask.ps1").read_text(encoding="utf-8")
        job = next(j for j in json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
                   if j["name"] == "tempo-tiers")
        pos = []
        for step in job["steps"]:
            arg = "'%s %s'" % (step["run"], " ".join(step.get("args", [])))
            self.assertIn(arg, src)
            pos.append(src.index(arg))
        self.assertEqual(pos, sorted(pos), "speeds are measured before the tiers are built")
        self.assertIn("-Weekly -DaysOfWeek Wednesday -At 4:10AM", src)
        self.assertIn("-WorkingDirectory $Nav", src)
        self.assertNotRegex(src, r"(?i)c:\\(users|navidrome)")

    def test_nightly_digest_runs_the_tag_steps_dry_until_the_first_write(self):
        """15 Dec 2026: run-digest.ps1 runs the Genre tag steps the built-in scheduler runs, with --nightly (a dry run until
        the owner writes once by hand), after taste and before the brain, like schedule.default.json."""
        src = (ROOT / "run-digest.ps1").read_text(encoding="utf-8")
        tempo = src.index("Invoke-Extra 'tempo-tags' '-m' 300 'sonomill.audio.tempo_tags --nightly'")
        activity = src.index("Invoke-Extra 'activity-tags' '-m' 300 'sonomill.tags.activity_tags --nightly'")
        self.assertLess(src.index("Invoke-Extra 'taste'"), tempo)
        self.assertLess(tempo, activity)
        self.assertLess(activity, src.index("Invoke-Extra 'brain'"))
        self.assertNotIn("'sonomill.audio.tempo_tags --apply", src)

    def test_hardware_monitor_hint_names_the_new_path(self):
        sys.path[:0] = [str(ROOT), str(ROOT / "dashboard")]
        self.addCleanup(lambda: [sys.path.remove(p) for p in (str(ROOT), str(ROOT / "dashboard"))])
        import common
        from panels import server_power
        script = common.NAV / "contrib" / "windows" / "Register-HwMonitorTask.ps1"      # this install's folder, not a fixed one
        self.assertIn(str(script), server_power.SETUP)
        self.assertTrue((ROOT / "contrib" / "windows" / script.name).is_file())


if __name__ == "__main__":
    unittest.main()
