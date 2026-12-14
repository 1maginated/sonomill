r"""Cleanup stage 3: the original Windows scheduled-task setup is optional and lives in contrib/windows. The built-in
scheduler is the supported way to run Sonomill; these scripts only register Windows tasks for servers that want them."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRIB = ROOT / "contrib" / "windows"
REGISTER = ("Register-BootCheckTask.ps1", "Register-DigestTask.ps1", "Register-DiscoveryTask.ps1",
            "Register-MorningCheckTask.ps1", "Register-NowPlayingPollTask.ps1", "Register-SonowebTask.ps1",
            "Register-DashboardTask.ps1", "Register-HwMonitorTask.ps1", "Register-BackupTask.ps1")


class ContribWindows(unittest.TestCase):
    def test_register_scripts_moved(self):
        for name in REGISTER:
            self.assertTrue((CONTRIB / name).is_file(), name)
        self.assertEqual(sorted(p.name for p in ROOT.glob("Register-*.ps1")), [])
        self.assertEqual(sorted(p.name for p in (ROOT / "dashboard").glob("Register-*.ps1")), [])

    def test_each_script_finds_the_app_two_folders_up(self):
        for name in REGISTER:
            src = (CONTRIB / name).read_text(encoding="utf-8")
            m = re.search(r"^\$(Nav|here) = (.+)$", src, re.M)
            self.assertIsNotNone(m, name)
            self.assertIn(r"Join-Path $PSScriptRoot '..\..'", m.group(2), name)

    def test_guide_moved_and_linked(self):
        self.assertFalse((ROOT / "docs" / "WINDOWS-TASKS.md").exists())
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

    def test_hardware_monitor_hint_names_the_new_path(self):
        src = (ROOT / "dashboard" / "panels" / "server_power.py").read_text(encoding="utf-8")
        self.assertIn(r"contrib\\windows\\Register-HwMonitorTask.ps1", src)


if __name__ == "__main__":
    unittest.main()
