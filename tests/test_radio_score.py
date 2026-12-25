r"""Shared genres in Daily - Radio and the score that decides about them (roadmap 76, 25 Dec 2026). Made-up songs, vectors and plays.
    python -m unittest tests.test_radio_score -v
"""
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import sonomill.mixes as SM  # noqa: E402
import sonomill.listening as SL  # noqa: E402
import sonomill.tags as ST  # noqa: E402
from sonomill.audio import similar_score as S  # noqa: E402
from sonomill.mixes import calibrate, radio, radio_score as R  # noqa: E402

N, KINDS, DAYS = 240, ("Phonk", "Jazz", "Ambient", "Drill"), 20
FIRST = date(2026, 11, 1)
NOW = datetime(2026, 11, 21, 3).timestamp()


def library(seed=1, sound_follows_genre=False):
    """240 songs, 60 of each genre. The sound is chance, or says the genre too."""
    rng = np.random.default_rng(seed)
    ids = ["s%03d" % i for i in range(N)]
    vec = rng.normal(size=(N, 24))
    if sound_follows_genre:
        vec += 1.5 * rng.normal(size=(4, 24))[[i % 4 for i in range(N)]]
    vec -= vec.mean(0)
    vec /= np.linalg.norm(vec, axis=1, keepdims=True)
    return R.Library(ids, {"m": 1.0}, {"m": vec}, {}, {s: [KINDS[i % 4]] for i, s in enumerate(ids)}, note="test vectors")


def history(lib, by_genre, seed=2):
    """Plays of a listener who stays with one genre for five days at a time (by_genre), or plays anything: every day 12 finished songs
    and 4 skipped ones of the other genres. -> (plays, events)"""
    rng, plays, events = np.random.default_rng(seed), [], []
    for d in range(-8, DAYS):
        t = datetime.combine(FIRST + timedelta(days=d), datetime.min.time()).timestamp() + 12 * 3600
        kind = ((d + 8) // 5) % 4
        mine = [s for i, s in enumerate(lib.ids) if i % 4 == kind] if by_genre else lib.ids
        other = [s for i, s in enumerate(lib.ids) if i % 4 != kind] if by_genre else lib.ids
        for n, s in enumerate(rng.choice(mine, 12, replace=False)):
            plays.append((t + n * 240, str(s)))
            events.append({"t": t + n * 240, "id": str(s), "outcome": "completed"})
        for n, s in enumerate(rng.choice(other, 4, replace=False)):
            events.append({"t": t + 4000 + n * 60, "id": str(s), "outcome": "skipped"})
    return plays, events


class Quiet(unittest.TestCase):
    """No taste profile, song families or skips of the computer the tests run on."""
    def setUp(self):
        for p in (mock.patch.dict(sys.modules, {"sonomill.listening.taste": None, "sonomill.tags.songid": None}),
                  mock.patch.object(SL, "taste", None, create=True), mock.patch.object(ST, "songid", None, create=True)):
            p.start(); self.addCleanup(p.stop)


class Score(Quiet):
    def test_genres_that_say_what_is_played_next_are_worth_it(self):
        lib = library()
        r = R.measure(*history(lib, True), lib, DAYS, now=NOW)
        self.assertGreater(r["days_used"], 15)
        self.assertGreater(r["tries"][1]["next"][0], 3)
        self.assertGreaterEqual(r["tries"][1]["next"][1], 99)
        self.assertIn(r["best"], R.STRENGTHS)
        said = R.words(r)
        self.assertIn("Worth switching on: GENRE = %s" % r["best"], said)
        self.assertIn("genre, strong, as Instant Mix", said)

    def test_genres_that_say_nothing_are_not(self):
        lib = library()
        r = R.measure(*history(lib, False), lib, DAYS, now=NOW)
        self.assertEqual(r["best"], 0)
        self.assertLess(abs(r["today"]["next"][0] - 50), 8)                  # chance
        self.assertIn("Not worth switching on", R.words(r))

    def test_a_day_is_judged_from_the_plays_before_it(self):
        lib = library()
        plays, events = history(lib, True)
        cut = datetime(2026, 11, 10, 4).timestamp()
        one_day = [e for e in events if cut <= e["t"] < cut + S.DAY]
        seen, real = [], radio.pick_seeds
        with mock.patch.object(radio, "pick_seeds", side_effect=lambda p, now, uid=None: seen.append((max(t for t, _s in p), now)) or real(p, now, uid=uid)):
            R.measure(plays, one_day, lib, 30, now=NOW)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][1], cut)
        self.assertLess(seen[0][0], cut)

    def test_songs_of_our_own_mixes_do_not_count(self):
        t = datetime(2026, 11, 10, 12).timestamp()
        ev = lambda at, s, how="completed": {"t": at, "id": s, "outcome": how}  # noqa: E731
        events = [ev(t, "a"), ev(t + 1, "b"), ev(t + 2, "c", "skipped"), ev(t + 3, "c"), ev(t + 4, "d", "skipped"), ev(t + 5, "e", "?"),
                  ev(t + 15 * 3600, "f"), ev(t + 17 * 3600, "g"), ev(t - 40 * S.DAY, "h")]
        days, left = R.days_of(events, 30, t + 2 * S.DAY, [(date(2026, 11, 9), {"a"}), (date(2026, 11, 10), {"b"}), (date(2026, 11, 8), {"c"})])
        self.assertEqual(left, 2)                                                       # a: the mix of the day before, b: of the day
        self.assertEqual(days, [(datetime(2026, 11, 10, 4).timestamp(), {"c": True, "d": False, "f": True}),     # f: 3 AM still belongs to that day
                                (datetime(2026, 11, 11, 4).timestamp(), {"g": True})])

    def test_nothing_played(self):
        r = R.measure([], [], library(), 30, now=NOW)
        self.assertEqual((r["today"]["pairs"], r["best"]), (0, 0))
        self.assertIn("Nothing to score", R.words(r))

    def test_the_order_holds_every_song_radio_may_pick_once(self):
        lib = library()
        plays, _e = history(lib, True)
        seeds, recent, _n = radio.pick_seeds(plays, NOW)
        skip = {s for s, _w in seeds} | recent
        for g in (0, 1.5):
            at = R.order(lib, plays, seeds, skip, NOW, g)
            self.assertEqual(set(at), lib.has - skip)
            self.assertAlmostEqual(sum(at.values()), sum(range(len(at))))


class Lift(Quiet):
    def picks(self, genre, lib=None, count=20):
        """Which genres Radio picks for a listener with one jazz seed week."""
        lib = lib or library()
        jazz = [s for i, s in enumerate(lib.ids) if i % 4 == 1]
        plays = [(NOW - 3600 * h, jazz[h % 12]) for h in range(48)] + [(NOW - S.DAY * (20 + d), lib.ids[d]) for d in range(60)]
        rows = lambda path: {i: {"genres": g} for i, g in lib.genres_of.items()} if path == radio.similar.RESULTS else {}  # noqa: E731
        with mock.patch.object(radio, "read_plays", return_value=plays), mock.patch.object(radio.similar, "pick_models", return_value=({"m": 1.0}, "")), \
                mock.patch.object(radio.similar, "build", return_value=(lib.ids, lib.mats)), mock.patch.object(radio.similar, "read_jsonl", side_effect=rows), \
                mock.patch.object(calibrate, "library_genres", return_value={}), \
                mock.patch.dict(sys.modules, {"sonomill.mixes.video_mixes": mock.Mock(stems=lambda: set()), "sonomill.mixes.freshness": None,
                                              "sonomill.listening.skipdata": None}), \
                mock.patch.object(SM, "freshness", None, create=True), mock.patch.object(SL, "skipdata", None, create=True):
            tracks, _title, note = radio.draw("2026-11-21", count=count, now=NOW, genre=genre)
        self.assertEqual(len(tracks), count, note)
        return tracks, sum(1 for t in tracks if Path(t).stem in jazz), note

    def test_it_is_off(self):
        self.assertEqual(radio.GENRE, 0)
        self.assertEqual(self.picks(None), self.picks(0))
        self.assertNotIn("shared genres", self.picks(None)[2])

    def test_more_of_the_genre_but_never_past_the_balance(self):
        with mock.patch.object(calibrate, "ENABLED", False):
            free, free_lifted = self.picks(0)[1], self.picks(1.5)[1]
        _t, off, _n = self.picks(0)
        _t, on, note = self.picks(1.5)
        self.assertGreater(free_lifted, free + 3)
        self.assertGreaterEqual(on, off)
        self.assertLess(on, free_lifted)                                                # calibrate.py still says how much of a genre is enough
        self.assertIn("shared genres count", note)

    def test_a_seed_without_a_genre_goes_by_sound(self):
        lib = library()
        lib.genres_of = {s: g for s, g in lib.genres_of.items() if g != ["Jazz"]}
        self.assertEqual(self.picks(1.5, lib)[0], self.picks(0, lib)[0])


if __name__ == "__main__":
    unittest.main()
