"""tests/repofiles.py: on a live install (a git checkout with private files beside it), checks that a file is gone or a
folder holds only certain files look at tracked files only; anywhere else every file counts. Real git in a temp folder."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import repofiles as RF


@unittest.skipUnless(shutil.which("git"), "needs git")
class LiveInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        (self.d / "app.py").write_text("x", encoding="utf-8")
        (self.d / "old").mkdir()
        (self.d / "old" / "README.md").write_text("x", encoding="utf-8")

    def tearDown(self):
        RF.tracked.cache_clear()
        self.tmp.cleanup()

    def commit(self):
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"]):
            subprocess.run(["git", *args], cwd=str(self.d), check=True, capture_output=True)
        RF.tracked.cache_clear()

    def leftovers(self):
        (self.d / "project_state.py").write_text("private", encoding="utf-8")
        (self.d / "Register-OldTask.ps1").write_text("private", encoding="utf-8")
        (self.d / "old" / "notes.txt").write_text("private", encoding="utf-8")

    def test_private_files_beside_a_checkout_do_not_count(self):
        self.commit()
        self.leftovers()
        self.assertFalse(RF.present(self.d / "project_state.py", root=self.d))
        self.assertTrue(RF.present(self.d / "app.py", root=self.d))
        self.assertEqual(RF.files(self.d, "Register-*.ps1", root=self.d), [])
        self.assertEqual([p.name for p in RF.files(self.d / "old", root=self.d)], ["README.md"])
        self.assertEqual([p.name for p in RF.files(self.d, "*.py", recursive=True, root=self.d)], ["app.py"])

    def test_a_tracked_leftover_still_counts(self):
        self.leftovers()
        self.commit()
        self.assertTrue(RF.present(self.d / "project_state.py", root=self.d))
        self.assertEqual(len(RF.files(self.d, "Register-*.ps1", root=self.d)), 1)

    def test_outside_a_checkout_every_file_counts(self):
        self.leftovers()
        self.assertTrue(RF.present(self.d / "project_state.py", root=self.d))
        # Windows sorts paths without regard to case, so compare the names, not their order
        self.assertCountEqual([p.name for p in RF.files(self.d / "old", root=self.d)], ["README.md", "notes.txt"])


if __name__ == "__main__":
    unittest.main()
