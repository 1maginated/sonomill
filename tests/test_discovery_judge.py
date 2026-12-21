r"""Discovery judge fixes (23 Nov 2026, DSC-02 / docs/NEXT10_20261122.md item 6). Temporary folders only; no music file,
state file or database is touched.
  - day_age counts calendar days: a cohort stamped 03:05:01.949 is 14 days old at 03:05:01 two weeks later (it read 13);
  - move_file reports whether it moved, and moves nothing when the source is missing or the destination exists;
  - a listener whose app reports no plays is not judged (their trials wait instead of all reading as removed).
"""
import datetime as dt, os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.discovery import engine as d  # noqa: E402


class DayAge(unittest.TestCase):
    def test_second_fraction_does_not_slip_a_week(self):
        added = dt.datetime(2026, 11, 15, 20, 5, 1, 949000, tzinfo=d.TZ_OFFSET)
        judge = dt.datetime(2026, 11, 29, 20, 5, 1, 0, tzinfo=d.TZ_OFFSET)
        self.assertEqual((judge - added).days, 13)          # the old arithmetic
        self.assertEqual(d.day_age(judge, added), 14)

    def test_naive_added_is_read_in_the_engine_zone(self):
        self.assertEqual(d.day_age(dt.datetime(2026, 11, 30, tzinfo=d.TZ_OFFSET), dt.datetime(2026, 11, 16)), 14)


class MoveFile(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="disc-judge-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_moves_and_reports(self):
        src = self.tmp / "a.mp3"; src.write_bytes(b"x")
        self.assertTrue(d.move_file(src, self.tmp / "out" / "a.mp3", True))
        self.assertFalse(src.exists())

    def test_existing_destination_is_not_a_move(self):
        src = self.tmp / "a.mp3"; src.write_bytes(b"x")
        dst = self.tmp / "b.mp3"; dst.write_bytes(b"y")
        self.assertFalse(d.move_file(src, dst, True))
        self.assertTrue(src.exists())

    def test_missing_source_and_dry_run(self):
        self.assertFalse(d.move_file(self.tmp / "none.mp3", self.tmp / "x.mp3", True))
        src = self.tmp / "a.mp3"; src.write_bytes(b"x")
        self.assertFalse(d.move_file(src, self.tmp / "x.mp3", False))
        self.assertTrue(src.exists())


class Unreported(unittest.TestCase):
    def test_unreported_listener_is_not_judged(self):
        eng = d.DiscoveryEngine.__new__(d.DiscoveryEngine)
        eng.now = dt.datetime(2026, 11, 30, tzinfo=d.TZ_OFFSET)
        eng.state = {"tracks": {"v1": {"status": "trial", "added": "2026-11-01T00:00:00-04:00", "artist": "a", "title": "t"}}}
        with mock.patch.object(d.DiscoveryEngine, "get_signals", return_value={"scrobbles": 0, "days": set(), "starred": False, "skips": 5}), \
             mock.patch.object(d.DiscoveryEngine, "plays_unreported", return_value=True):
            status, why = eng.judge("v1")
        self.assertEqual(status, "trial")
        self.assertIn("reports no plays", why)


if __name__ == "__main__":
    unittest.main()
