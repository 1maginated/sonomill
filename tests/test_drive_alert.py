"""30 Dec 2026 (server check of 0.5.0): the system drive alert came and went ten times a day with 39 GB free, because it counted
every temporary copy of Navidrome's database, also the ones in use that minute. Only copies nothing cleared away count now.
    python -m unittest tests.test_drive_alert -v
"""
import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from _fixtures import TempCase  # noqa: E402
from sonomill.core import ndread  # noqa: E402
from sonomill.ops import feedhealth, health_alerts  # noqa: E402


class DriveAlert(TempCase):
    def row(self, free_gb, ages=()):
        """The row with a copy of each age (seconds) in the cache folder, next to an old shared snapshot."""
        for p in Path(self.tmp).glob("nd-*.db"):
            p.unlink()
        for i, age in enumerate(list(ages) + [90000]):
            p = Path(self.tmp) / ("nd-snapshot.db" if i == len(ages) else "nd-copy%04d.db" % i)
            p.write_bytes(b"x" * 1000)
            t = time.time() - age
            os.utime(p, (t, t))
        with mock.patch.object(ndread, "CACHE_DIR", Path(self.tmp)), mock.patch.object(ndread, "SHARED", Path(self.tmp) / "nd-snapshot.db"), \
                mock.patch("shutil.disk_usage", return_value=SimpleNamespace(free=free_gb * 1e9)):
            return feedhealth._system_disk_row()

    def test_copies_in_use_are_no_problem(self):
        for ages in ([5] * 45, [700] * 45, []):                          # 45 right after a restart, seen on the server
            r = self.row(38.6, ages)
            self.assertEqual(r["level"], "ok")
            self.assertNotIn("copies", r["text"])

    def test_copies_nobody_clears_away_are(self):
        self.assertEqual(self.row(38.6, [7200] * 10)["level"], "ok")
        r = self.row(38.6, [7200] * 11 + [5] * 30)
        self.assertEqual(r["level"], "warn")
        self.assertTrue(r["text"].startswith("11 old copies of Navidrome's database"), r["text"])     # not "38.6 GB free", which is fine
        self.assertIn("restart this computer", r["text"])

    def test_little_space_is_said_first(self):
        self.assertEqual((self.row(12)["level"], self.row(5)["level"], self.row(25)["level"]), ("warn", "bad", "ok"))
        text = self.row(5, [7200] * 11)["text"]
        self.assertLess(text.index("5.0 GB free"), text.index("11 old copies"))

    def test_the_count_alone_never_sends_the_alert_again(self):
        one, two = (health_alerts._sig("warn", self.row(38.6, [7200] * n)) for n in (11, 14))
        self.assertEqual(one, two)


if __name__ == "__main__":
    unittest.main()
