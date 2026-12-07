"""Served folders hold only real pages (VAULT-03): no test/mock pages and no backup copies are committed there."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVED = ("site/", "dashboard/static/", "sonoweb/static/")
BAD = re.compile(r"(^|/)_(check|mock)[^/]*\.html$|\.bak[^/]*$|~$|\.orig$", re.I)


class ServedFolders(unittest.TestCase):
    def test_no_test_pages_or_backups_are_tracked_in_served_folders(self):
        try:
            out = subprocess.run(["git", "ls-files", *SERVED], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git not available")
        bad = [f for f in out.splitlines() if BAD.search(f)]
        self.assertEqual(bad, [], "remove these from the served folders: " + ", ".join(bad))


if __name__ == "__main__":
    unittest.main()
