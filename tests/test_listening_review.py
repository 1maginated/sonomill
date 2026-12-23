"""Home tab extras from navidrome-stat ideas (10 Dec 2026): streaks, the weekday x hour grid, and this month against last month.

digest.py computes them overnight from the listener's own plays; sonoweb/mydash.py passes them to the Home tab. Covered:
streaks (today with no play yet keeps the run alive, gaps break it, the longest run and its end); the grid counts each play
in its weekday and hour in the install's time zone; the month review (plays and minutes, songs new this month, songs back
after 90+ days, the top-10 artist that climbed most, a quiet month); mydash keeps only this month's review, a valid grid,
and a current streak counted back from yesterday.
"""
import json
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from sonomill.listening import digest
except ImportError:                 # digest.py needs numpy
    digest = None

from sonoweb import mydash  # noqa: E402


def ts(y, m, d, hr=12):
    return datetime(y, m, d, hr, tzinfo=digest.TZ).timestamp()


def song(title, artist, dur=180):
    return {"title": title, "artist": artist, "duration": dur}


@unittest.skipIf(digest is None, "numpy is not installed")
class Streaks(unittest.TestCase):
    D = date(2026, 12, 10)

    def run_(self, days):
        return digest.streaks({self.D - timedelta(days=i): 1 for i in days}, self.D)

    def test_run_up_to_today(self):
        self.assertEqual(self.run_([0, 1, 2])["streak_current"], 3)

    def test_no_play_yet_today_keeps_yesterdays_run(self):
        self.assertEqual(self.run_([1, 2, 3, 4])["streak_current"], 4)

    def test_gap_breaks_it(self):
        r = self.run_([3, 4, 5, 10, 11, 12, 13, 14])
        self.assertEqual(r["streak_current"], 0)
        self.assertEqual(r["streak_longest"], 5)
        self.assertEqual(r["streak_longest_end"], str(self.D - timedelta(days=10)))

    def test_no_plays(self):
        self.assertEqual(self.run_([]), {"streak_current": 0, "streak_longest": 0, "streak_longest_end": None})


@unittest.skipIf(digest is None, "numpy is not installed")
class History(unittest.TestCase):
    def test_grid_is_weekday_by_hour(self):
        plays = [(ts(2026, 12, 7, 9), "a"), (ts(2026, 12, 7, 9), "b"), (ts(2026, 12, 13, 23), "a")]   # Monday 9h x2, Sunday 23h
        h = digest.sec_history(plays, ts(2026, 12, 13, 23))
        g = h["by_weekday_hour"]
        self.assertEqual((len(g), len(g[0])), (7, 24))
        self.assertEqual((g[0][9], g[6][23], sum(map(sum, g))), (2, 1, 3))
        self.assertEqual(h["streak_current"], 1)


@unittest.skipIf(digest is None, "numpy is not installed")
class MonthReview(unittest.TestCase):
    S = {"old": song("Old One", "Band A"), "back": song("Back Again", "Band B", 240), "new1": song("Fresh", "Band C"),
         "new2": song("Fresher", "Band C"), "steady": song("Steady", "Band A")}

    def test_month_against_last_month(self):
        plays = [(ts(2026, 8, 1), "back"),                                         # last heard in August
                 (ts(2026, 11, 3), "old"), (ts(2026, 11, 4), "steady"), (ts(2026, 11, 5), "steady"),
                 (ts(2026, 12, 1), "back"), (ts(2026, 12, 2), "new1"), (ts(2026, 12, 3), "new1"), (ts(2026, 12, 4), "new2"),
                 (ts(2026, 12, 5), "steady")]
        r = digest.sec_review(sorted(plays), self.S, ts(2026, 12, 10))
        self.assertEqual((r["month"], r["prev_month"], r["day"]), ("2026-12", "2026-11", 10))
        self.assertEqual((r["plays"], r["prev_plays"]), (5, 3))
        self.assertEqual(r["minutes"], round((240 + 180 * 4) / 60))
        self.assertEqual(r["new_songs"], 2)
        self.assertEqual(r["new_top"][0]["title"], "Fresh")       # most played new song first
        self.assertEqual(r["new_top"][0]["plays"], 2)
        self.assertEqual((r["comebacks"], r["comeback_top"][0]["title"]), (1, "Back Again"))
        self.assertEqual(r["climber"], {"artist": "Band C", "plays": 3, "before": 0, "gain": 3})

    def test_climber_is_measured_against_the_same_days_last_month(self):
        plays = [(ts(2026, 11, 2), "steady"), (ts(2026, 11, 25), "steady"), (ts(2026, 11, 26), "steady"),   # late November ignored
                 (ts(2026, 12, 2), "steady"), (ts(2026, 12, 3), "old"), (ts(2026, 12, 4), "steady")]
        c = digest.sec_review(plays, self.S, ts(2026, 12, 10))["climber"]
        self.assertEqual((c["artist"], c["plays"], c["before"]), ("Band A", 3, 1))

    def test_recent_repeat_is_not_a_comeback(self):
        plays = [(ts(2026, 11, 20), "old"), (ts(2026, 12, 2), "old")]
        self.assertEqual(digest.sec_review(plays, self.S, ts(2026, 12, 10))["comebacks"], 0)

    def test_quiet_month(self):
        r = digest.sec_review([(ts(2026, 10, 2), "old")], self.S, ts(2026, 12, 1))
        self.assertEqual((r["plays"], r["new_songs"], r["climber"]), (0, 0, None))

    def test_january_compares_with_december(self):
        r = digest.sec_review([], self.S, ts(2027, 1, 5))
        self.assertEqual((r["month"], r["prev_month"]), ("2027-01", "2026-12"))


class HomeTabShape(unittest.TestCase):
    T = date(2026, 12, 10)

    def test_streak_counts_back_from_yesterday(self):
        byday = {str(self.T - timedelta(days=i)): 2 for i in (1, 2, 3)}
        self.assertEqual(mydash._streak({"streak_longest": 9, "streak_longest_end": "2026-10-01"}, byday, self.T),
                         {"current": 3, "longest": 9, "longest_end": "2026-10-01"})
        self.assertIsNone(mydash._streak({}, byday, self.T))          # a digest from before this change

    def test_grid_must_be_seven_by_twenty_four(self):
        self.assertIsNone(mydash._grid([[0] * 24] * 6))
        self.assertIsNone(mydash._grid("x"))
        self.assertEqual(len(mydash._grid([[1] * 24] * 7)), 7)

    def test_review_only_for_this_month(self):
        r = {"month": "2026-11", "plays": 4}
        self.assertIsNone(mydash._review(r, self.T))
        r = {"month": "2026-12", "plays": 4, "new_top": [{"title": "t", "artist": "a", "plays": 1, "id": "secret"}],
             "climber": {"artist": "A", "plays": 3, "before": 1, "gain": 2}}
        out = mydash._review(r, self.T)
        self.assertEqual(out["plays"], 4)
        self.assertNotIn("id", out["new_top"][0])                   # file ids stay on the server
        self.assertEqual(out["climber"], {"artist": "A", "plays": 3, "before": 1})

    def test_home_js_draws_them(self):
        js = (ROOT / "sonoweb/static/home.js").read_text(encoding="utf-8")
        for needle in ("function heatmap(", "function monthCard(", "in a row with music", "Show as a table"):
            self.assertIn(needle, js)


if __name__ == "__main__":
    unittest.main()
