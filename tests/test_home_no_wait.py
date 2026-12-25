r"""The listener page's Home never waits on a database copy (roadmap 69, step 1, 21 Dec 2026).

ndread.snapshot_path(wait=False) hands back the shared snapshot it has and refreshes it on another thread, instead of
copying navidrome.db inside the request and, on Windows, retrying the swap for up to 10.5 s when another reader holds the
old snapshot open. GET /api/home sends each card's time as Server-Timing and logs a slow load.
    python -m unittest tests.test_home_no_wait -v
"""
import os, sys, threading, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from sonomill.core import ndread  # noqa: E402
from test_ndread_snapshot import Sandbox, _db  # noqa: E402


class NoWait(Sandbox):
    def make_old_shared(self):
        ndread.connect(max_age=0, row_factory=None).close()          # a shared snapshot exists...
        old = time.time() - 3600
        os.utime(ndread.SHARED, (old, old))                            # ...and is an hour old
        return old

    def test_old_snapshot_is_used_at_once_and_refreshed_in_the_background(self):
        old = self.make_old_shared()
        self.block_shared = True                                       # another reader holds it open
        slept = []
        with mock.patch.object(ndread.time, "sleep", lambda s: slept.append(s)), \
                mock.patch.object(ndread, "_refresh_in_background") as bg:
            t = time.perf_counter()
            self.assertEqual(ndread.snapshot_path(wait=False), ndread.SHARED)
            self.assertLess(time.perf_counter() - t, 0.5)
        bg.assert_called_once()
        self.assertEqual(slept, [])                                    # no retry loop in the request
        self.assertEqual(os.stat(ndread.SHARED).st_mtime, old)

    def test_background_refresh_makes_a_fresh_one(self):
        self.make_old_shared()
        done = threading.Event()
        real = ndread.snapshot_path

        def spy(*a, **k):
            try:
                return real(*a, **k)
            finally:
                if k.get("wait", True) and threading.current_thread().name == "ndread-refresh":
                    done.set()
        with mock.patch.object(ndread, "snapshot_path", side_effect=spy):
            ndread._refresh_in_background(ndread.DEFAULT_MAX_AGE)
            self.assertTrue(done.wait(10))
        self.assertLess(time.time() - os.stat(ndread.SHARED).st_mtime, 60)

    def test_a_new_installs_first_song_shows_at_once(self):
        """23 Dec 2026 (fresh-install test): "0 songs in your library" minutes after the first song. A small database is copied
        in no time, so the page waits for a fresh one, up to 1.5 s."""
        self.make_old_shared()
        self.assertGreater(ndread.snapshot_age(), 3000)
        ndread.snapshot_path(wait=False)
        self.assertLess(ndread.snapshot_age(), 60)
        self.make_old_shared()
        with mock.patch.object(ndread, "SMALL_DB", 0), mock.patch.object(ndread, "_refresh_in_background") as bg:
            ndread.snapshot_path(wait=False)
        bg.return_value.join.assert_not_called()

    def test_one_refresh_at_a_time(self):
        started = []
        with ndread._REFRESHING:                                       # a refresh is already running
            with mock.patch.object(ndread.threading, "Thread", side_effect=lambda **k: started.append(k)):
                ndread._refresh_in_background(300)
        self.assertEqual(started, [])

    def test_missing_snapshot_is_still_made_right_away(self):
        self.assertFalse(ndread.SHARED.exists())
        con = ndread.connect(row_factory=None, wait=False)
        self.assertEqual(con.execute("select x from t").fetchone()[0], 1)
        con.close()
        self.assertTrue(ndread.SHARED.exists())

    def test_scripts_still_wait_for_a_fresh_one(self):
        old = self.make_old_shared()
        ndread.connect(row_factory=None).close()                        # default wait=True: as before
        self.assertGreater(os.stat(ndread.SHARED).st_mtime, old)


class Timing(unittest.TestCase):
    def test_server_timing_header_and_slow_log(self):
        sys.path.insert(0, str(ROOT))
        from sonoweb import server
        lines = []
        h = server.home_timing({"numbers": 12.34, "stats": 0.5}, logf=lines.append)
        self.assertEqual(h, "numbers;dur=12.3, stats;dur=0.5")
        self.assertEqual(lines, [])
        server.home_timing({"numbers": 10500.0, "now": 300.0}, logf=lines.append)
        self.assertEqual(lines, ["slow Home load: 10800 ms (numbers 10500, now 300)"])

    def test_overview_times_each_part(self):
        from sonoweb import mydash
        user = {"uid": "u9", "username": "nobody"}
        timing = {}
        with mock.patch.object(mydash, "numbers", side_effect=RuntimeError("x")):
            out = mydash.overview(user, timing=timing)
        self.assertIn("error", out["numbers"])                         # one broken card still gets a time
        self.assertEqual(set(timing), {"numbers", "stats", "taste", "discovery", "radar", "sources", "prefs", "lookback", "total"})
        self.assertTrue(all(isinstance(v, float) for v in timing.values()))

    def test_navidrome_cards_load_side_by_side(self):
        from sonoweb import mydash, server
        both = threading.Barrier(2, timeout=10)                        # only passes when both cards are waiting at once

        class Down:
            def call(self, view, **_extra):
                both.wait()
                time.sleep(0.05)
                raise OSError("navidrome is down")
        timing = {}
        out = mydash.overview({"uid": "u9", "username": "nobody"}, Down(), timing=timing)
        self.assertIn("OSError", out["mixes"]["error"])
        self.assertIn("OSError", out["now"]["error"])
        self.assertIn("mixes", timing)
        self.assertIn("now", timing)
        lines = []
        server.home_timing({"mixes": 2040.0, "now": 2050.0, "total": 2100.0}, logf=lines.append)
        self.assertEqual(lines, ["slow Home load: 2100 ms (mixes 2040, now 2050)"])

    def test_home_numbers_do_not_wait(self):
        from sonoweb import mydash
        with mock.patch("sonomill.listening.listenstats.numbers", return_value={}) as n:
            mydash.numbers("u2")
        self.assertIs(n.call_args.kwargs["wait"], False)


if __name__ == "__main__":
    unittest.main()
