"""The fpcalc download (22 Dec 2026, roadmap 71): the official file only, checked, tried once, and nothing left behind
when any step fails. No network and no real fpcalc: the download and the program are stand-ins.
    python -m unittest tests.test_fpcalc -v
"""
import hashlib
import io
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonomill.ops import fpcalc as F  # noqa: E402


def zipped(name="chromaprint/fpcalc.exe", body=b"program"):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("chromaprint/README.md", "read me")
        z.writestr(name, body)
    return b.getvalue()


def tarred(name="chromaprint/fpcalc", body=b"program"):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        i = tarfile.TarInfo(name)
        i.size = len(body)
        t.addfile(i, io.BytesIO(body))
    return b.getvalue()


def ran(code=0):
    return lambda cmd, **k: subprocess.CompletedProcess(cmd, code)


class Fetch(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name) / "helpers"
        env = {k: v for k, v in os.environ.items() if k != "SONO_FPCALC"}
        for p in (mock.patch.object(F, "_folder", return_value=self.dir), mock.patch.dict(os.environ, env, clear=True),
                  mock.patch.object(F.shutil, "which", return_value=None)):
            p.start()
            self.addCleanup(p.stop)

    def fetch(self, data, file="f.zip", sha=None, run=None):
        with mock.patch.object(F, "release", return_value=(file, sha or hashlib.sha256(data).hexdigest())):
            return F.install(download=lambda url: data, run=run or ran())

    def test_zip_and_tar_keep_only_the_program(self):
        for data, file in ((zipped(), "f.zip"), (tarred(), "f.tar.gz")):
            self.assertIsNone(F.path())
            where = self.fetch(data, file)
            self.assertEqual(F.path(), where)
            self.assertEqual([p.name for p in self.dir.iterdir()], [Path(where).name])
            self.assertEqual(Path(where).read_bytes(), b"program")
            Path(where).unlink()

    def test_a_wrong_file_is_thrown_away(self):
        with self.assertRaisesRegex(F.Failed, "isn't the file"):
            self.fetch(zipped(), sha="0" * 64)
        self.assertFalse(self.dir.exists())

    def test_no_program_inside(self):
        with self.assertRaisesRegex(F.Failed, "no fpcalc"):
            self.fetch(zipped(name="chromaprint/other.exe"))

    def test_a_program_that_wont_start_leaves_the_old_one(self):
        old = Path(self.fetch(zipped(body=b"old")))
        with self.assertRaisesRegex(F.Failed, "doesn't start"):
            self.fetch(zipped(body=b"new"), run=ran(1))
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual(len(list(self.dir.iterdir())), 1)

    def test_no_answer(self):
        def down(url):
            raise OSError("no route")
        with self.assertRaisesRegex(F.Failed, "Try again"):
            F.install(download=down)

    def test_which_file_for_which_computer(self):
        self.assertIn("windows-x86_64", F.release("Windows", "AMD64")[0])
        self.assertIn("windows-x86_64", F.release("Windows", "ARM64")[0])
        self.assertIn("linux-arm64", F.release("Linux", "aarch64")[0])
        self.assertIn("macos-arm64", F.release("Darwin", "arm64")[0])
        self.assertIsNone(F.release("Linux", "armv7l"))
        with mock.patch.object(F, "release", return_value=None), self.assertRaisesRegex(F.Failed, "no ready-made"):
            F.install()
        for file, sha in F.FILES.values():
            self.assertIn("-%s-" % F.VERSION, file)
            self.assertRegex(sha, "^[0-9a-f]{64}$")

    def test_the_owners_own_copy_wins(self):
        with mock.patch.dict(os.environ, SONO_FPCALC="/my/fpcalc"):
            self.assertEqual(F.path(), "/my/fpcalc")


if __name__ == "__main__":
    unittest.main()
