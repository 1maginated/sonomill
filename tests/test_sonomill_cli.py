"""Installer doctor checks for the tools used by scheduled backups."""
import builtins, contextlib, io, json, os, shutil, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock

from _fixtures import REPO  # noqa: E402

sys.path.insert(0, str(REPO))
from sonomill import cli  # noqa: E402


class DoctorBackupToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-doctor-"))
        self.home = self.tmp / "home"
        (self.home / "dashboard").mkdir(parents=True)
        self.keys = self.home / "dashboard" / "keys.secrets.json"
        self.real_import = builtins.__import__

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _doctor(self, repository, available):
        self.keys.write_text(json.dumps({"backup_repository": repository}), encoding="utf-8")
        output = io.StringIO()

        def import_module(name, globals=None, locals=None, fromlist=(), level=0):
            if name in ("apscheduler", "mutagen", "numpy", "requests", "PIL"):
                return types.ModuleType(name)
            return self.real_import(name, globals, locals, fromlist, level)

        with mock.patch.dict(os.environ, {"SONO_BACKUP_REPOSITORY": ""}), \
             mock.patch.object(cli.shutil, "which", side_effect=lambda name, path=None: available.get(name)), \
             mock.patch("builtins.__import__", side_effect=import_module), \
             contextlib.redirect_stdout(output):
            result = cli.doctor(self.home)
        return result, output.getvalue()

    def test_restic_is_required_and_rclone_is_optional_for_local_backup(self):
        result, output = self._doctor("", {"ffmpeg": "ffmpeg", "ffprobe": "ffprobe", "yt-dlp": "yt-dlp"})
        self.assertEqual(result, 1)
        self.assertIn("restic   MISSING", output)
        self.assertIn("rclone   optional", output)

    def test_rclone_is_required_only_for_a_configured_rclone_repository(self):
        available = {"ffmpeg": "ffmpeg", "ffprobe": "ffprobe", "yt-dlp": "yt-dlp", "restic": "restic"}
        result, output = self._doctor("rclone:private-remote:backup", available)
        self.assertEqual(result, 1)
        self.assertIn("rclone   MISSING (configured backup repository needs rclone)", output)
        self.assertNotIn("private-remote", output)

    def test_configured_backup_tools_pass(self):
        available = {name: name for name in ("ffmpeg", "ffprobe", "yt-dlp", "restic", "rclone")}
        result, output = self._doctor("rclone:private-remote:backup", available)
        self.assertEqual(result, 0)
        self.assertIn("restic   restic", output)
        self.assertIn("rclone   rclone", output)

    def test_deno_is_named_but_not_required(self):
        tools = {name: name for name in ("ffmpeg", "ffprobe", "yt-dlp", "restic", "rclone")}
        result, output = self._doctor("", tools)
        self.assertEqual(result, 0)
        self.assertIn("deno     missing", output)
        self.assertIn("deno     deno", self._doctor("", dict(tools, deno="deno"))[1])


class FirstRunGuidanceTest(unittest.TestCase):
    def test_setup_preserves_existing_navidrome_library_guidance(self):
        output = io.StringIO()
        with tempfile.TemporaryDirectory(prefix="sono-setup-guidance-") as home, \
             mock.patch.object(cli.H, "install", return_value={"added": 0, "updated": 0, "removed": 0, "unchanged": 0}), \
             mock.patch.object(cli.H, "first_run_files", return_value=["dashboard/config.json"]), \
             contextlib.redirect_stdout(output):
            cli.setup(Path(home))
        text = output.getvalue()
        self.assertLess(text.index("Install and start Navidrome"), text.index("127.0.0.1:4533"))   # 23 Dec 2026: said nowhere
        self.assertIn("https://github.com/navidrome/navidrome/releases", text)
        self.assertIn("For a new Navidrome", text)
        self.assertIn("If Navidrome already uses your library, keep that folder", text)


if __name__ == "__main__":
    unittest.main()
