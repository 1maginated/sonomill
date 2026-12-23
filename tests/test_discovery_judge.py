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


class BrowserPlays(unittest.TestCase):
    """23 Dec 2026: a trial song replayed on YouTube counted as never played, so the weekly check removed it."""
    ADDED = dt.datetime(2026, 12, 7, 3, 5, tzinfo=d.TZ_OFFSET)

    def judge(self, browser, scrobbles=(), skips=0, now=None, total=20):
        import sqlite3
        at = lambda day, hour=20, minute=0: dt.datetime(2026, 12, day, hour, minute, tzinfo=d.TZ_OFFSET).timestamp()
        tmp = Path(tempfile.mkdtemp(prefix="disc-browser-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        con = sqlite3.connect(tmp / "nd.db")
        con.execute("create table media_file (id, path, artist, title)")
        con.execute("insert into media_file values ('m1', 'trial/v1.mp3', 'a', 't')")
        con.execute("create table scrobbles (media_file_id, user_id, submission_time)")
        con.execute("create table annotation (item_id, item_type, starred, user_id)")
        con.executemany("insert into scrobbles values (?, 'me', ?)", [("m1", at(*x)) for x in scrobbles] + [("other", at(10))] * total)
        con.commit(); con.close()
        eng = d.DiscoveryEngine.__new__(d.DiscoveryEngine)
        eng.uid, eng._nd_uid, eng.now = None, "me", now or dt.datetime(2026, 12, 21, 3, 5, tzinfo=d.TZ_OFFSET)
        eng.state = {"tracks": {"v1": {"status": "trial", "added": self.ADDED.isoformat(), "artist": "a", "title": "t"}}}
        from sonomill.listening import ytlistens
        heard = [(at(*x), "v1") for x in browser] + [(at(12), "v2")] * 9
        with mock.patch.object(d, "DB_COPY", tmp / "nd.db"), mock.patch.object(d, "STREAMS_JSONL", tmp / "none"), mock.patch.object(d, "NOWPLAYING_JSONL", tmp / "none"), \
                mock.patch.object(d, "TRIAL_DAYS", 14), mock.patch.object(d.DiscoveryEngine, "plays_unreported", return_value=False), \
                mock.patch.object(ytlistens, "plays", return_value=heard) as read:
            out = eng.judge("v1")
        self.assertLessEqual(read.call_count, 1)
        return out

    def test_replays_in_the_browser_keep_a_song(self):
        self.assertEqual(self.judge([(8,), (9,), (12,)]), ("kept", "Score: 3 plays (3 in the browser), 3 days, 1.00 ratio"))
        self.assertEqual(self.judge([(9,)], [(8,), (8, 22)])[0], "kept")
        self.assertEqual(self.judge([(8,), (8, 21), (8, 22)])[0], "removed", "all on one day")
        self.assertEqual(self.judge([]), ("removed", "Failed: 0 plays, 0 days, 0.00 ratio"))

    def test_plays_from_before_the_trial_do_not_count(self):
        self.assertEqual(self.judge([(1,), (3,), (5,), (8,)])[1], "Failed: 1 plays (1 in the browser), 1 days, 1.00 ratio")

    def test_one_listen_in_both_logs_counts_once(self):
        self.assertEqual(self.judge([(8, 20, 4), (9, 19, 55)], [(8,), (9,)])[1], "Failed: 2 plays, 2 days, 1.00 ratio")

    def test_nothing_else_changed(self):
        self.assertEqual(self.judge([(8,), (9,), (12,)], now=dt.datetime(2026, 12, 14, 3, 5, tzinfo=d.TZ_OFFSET)), ("trial", "Trial ongoing"))
        self.assertIn("rollover", self.judge([(8,), (9,), (12,)], total=0)[1])


if __name__ == "__main__":
    unittest.main()
