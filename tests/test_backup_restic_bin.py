"""9 Dec 2026: finding restic after `winget install restic.restic` on Windows.

Without Developer Mode winget cannot make the `restic.exe` link in WinGet\\Links. It puts the package folder on PATH
instead, but the program in it is named `restic_0.20.0_windows_amd64.exe`, so `shutil.which("restic")` finds nothing
and System > Backups said "restic is not installed" on a machine where it was.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.ops import backup  # noqa: E402


def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")
    return p


class ResticBinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _env(self, **extra):
        env = {k: v for k, v in os.environ.items() if k != "SONO_RESTIC"}
        env.update(extra)
        return mock.patch.dict(os.environ, env, clear=True)

    def test_plain_restic_on_path_wins(self):
        with self._env(), mock.patch("shutil.which", return_value="/usr/bin/restic"):
            self.assertEqual(backup.restic_bin(), "/usr/bin/restic")

    def test_sono_restic_setting(self):
        with self._env(SONO_RESTIC="D:/tools/restic.exe"), mock.patch("shutil.which", return_value=None):
            self.assertEqual(backup.restic_bin(), "D:/tools/restic.exe")

    def test_winget_versioned_exe_on_path(self):
        pkg = self.root / "restic.restic_Microsoft.Winget.Source_8wekyb3d8bbwe"
        _touch(pkg / "restic_0.19.0_windows_amd64.exe")
        newest = _touch(pkg / "restic_0.20.0_windows_amd64.exe")
        with self._env(PATH=str(pkg), LOCALAPPDATA=str(self.root / "none")), mock.patch("shutil.which", return_value=None):
            self.assertEqual(backup.restic_bin(), str(newest))

    def test_winget_package_folder_not_on_path(self):
        local = self.root / "Local"
        exe = _touch(local / "Microsoft" / "WinGet" / "Packages" / "restic.restic_Microsoft.Winget.Source_8wekyb3d8bbwe"
                     / "restic_0.20.0_windows_amd64.exe")
        with self._env(PATH=str(self.root / "empty"), LOCALAPPDATA=str(local)), mock.patch("shutil.which", return_value=None):
            self.assertEqual(backup.restic_bin(), str(exe))

    def test_version_order_is_numeric(self):
        pkg = self.root / "pkg"
        _touch(pkg / "restic_0.9.6_windows_amd64.exe")
        newest = _touch(pkg / "restic_0.10.0_windows_amd64.exe")
        with self._env(PATH=str(pkg), LOCALAPPDATA=str(self.root / "none")), mock.patch("shutil.which", return_value=None):
            self.assertEqual(backup.restic_bin(), str(newest))

    def test_nothing_installed(self):
        with self._env(PATH=str(self.root), LOCALAPPDATA=str(self.root / "none"),
                       ProgramFiles=str(self.root / "none")), mock.patch("shutil.which", return_value=None):
            self.assertIsNone(backup.restic_bin())


if __name__ == "__main__":
    unittest.main()
