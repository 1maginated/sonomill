"""Roadmap 76 step 1: a score for Instant Mix's picks from real listening. Made-up songs and plays, no server.
    python -m unittest tests.test_similar_score -v
"""
import json
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.audio import similar_score as S, similar_service as service  # noqa: E402

START = datetime(2026, 12, 1, 12).timestamp()


def play(at, song, outcome="completed"):
    return {"t": START + at, "id": song, "outcome": outcome, "bin": 0}


def library(n=60, groups=3, seed=1):
    """n songs in groups that sound alike, all in library 1; song "s7" is in group 7 % groups."""
    rng = np.random.default_rng(seed)
    mat = np.eye(groups)[[i % groups for i in range(n)]] + rng.normal(size=(n, groups)) * 0.05
    mat /= np.linalg.norm(mat, axis=1, keepdims=True)
    keys = ["s%d" % i for i in range(n)]
    return service.Snapshot(keys, mat, {}, {"nd-" + k: (k, 1, "al" + k, "ar" + k, k, "x") for k in keys}, "vectors: test")


def listening(good, days=20, skips=True):
    """Each day a few sittings: a song, then songs of the same group (good) or of any group; skipped ones from another group."""
    rng, ev = np.random.default_rng(3), []
    for d in range(days):
        for sit in range(4):
            g, t = int(rng.integers(3)), d * S.DAY + sit * 7200
            for i in range(4):
                k = int(rng.integers(20)) * 3
                ev.append(play(t + i * 200, "s%d" % (k + (g if good else int(rng.integers(3))))))
                if skips:
                    ev.append(play(t + i * 200 + 100, "s%d" % (int(rng.integers(20)) * 3 + ((g + 1) % 3 if good else int(rng.integers(3)))), "skipped"))
    return ev


class Pairs(unittest.TestCase):
    def found(self, ev, made=(), start=START - 1):
        out, left = S.pairs(ev, start, made)
        return [(a, b, d) for _day, a, b, d in out], left

    def test_what_counts_as_played_after(self):
        ev = [play(0, "a"), play(200, "b", "skipped"), play(260, "c"), play(500, "a"), play(700, "d", "unknown"),
              play(700 + S.SITTING + 60, "e")]                                       # e: a new sitting
        self.assertEqual(self.found(ev)[0], [("a", "b", False), ("a", "c", True), ("c", "a", True)])
        self.assertEqual(self.found(ev, start=START + 250)[0], [("c", "a", True)])

    def test_only_the_next_few(self):
        got = self.found([play(i * 200, "s%d" % i) for i in range(9)])[0]
        self.assertEqual([b for a, b, _d in got if a == "s0"], ["s1", "s2", "s3", "s4", "s5"])

    def test_songs_sonomill_put_together_are_left_out(self):
        ev, day = [play(0, "a"), play(200, "b"), play(400, "c")], date.fromtimestamp(START)
        self.assertEqual(self.found(ev, [(day, {"a", "b"})]), ([("a", "c", True), ("b", "c", True)], 1))
        self.assertEqual(self.found(ev, [(day - timedelta(days=1), {"a", "b"})])[1], 1)
        self.assertEqual(self.found(ev, [(day - timedelta(days=2), {"a", "b"}), (day, {"a", "x"})])[1], 0)


class Score(unittest.TestCase):
    def measured(self, ev, **kw):
        return S.measure(ev, library(), days=60, now=START + 25 * S.DAY, **kw)

    def test_listening_that_follows_the_sound_scores_high(self):
        r = self.measured(listening(True))
        for k in ("next", "skips"):
            self.assertGreater(r["picks"][k][1], 60, k)                      # even the low end is clear of chance
        self.assertGreater(r["picks"]["top"][0], 2 * r["picks"]["chance_top"])
        self.assertLess(r["most_played"]["next"][1], r["picks"]["next"][1])
        self.assertIn("Instant Mix today", S.words(r))
        self.assertIn("No list of Sonomill's mixes", S.words(r))
        self.assertIn("known back to 2026-11-30", S.words(self.measured(listening(True), made=[(date(2026, 12, 2), {"q"}), (date(2026, 11, 30), {"q"})])))

    def test_random_listening_scores_as_chance(self):
        r = self.measured(listening(False))
        for k in ("next", "skips"):
            _x, low, high = r["picks"][k]
            self.assertLess(low, 53, k)
            self.assertGreater(high, 47, k)

    def test_places_by_hand(self):
        found = [(1, "a", "b", True), (1, "a", "c", False), (1, "a", "gone", True), (2, "z", "a", True)]
        rows = S.places(found, lambda s, d: {"b": 0, "x": 1, "c": 2} if s == "a" else None, 4)
        self.assertEqual(rows, [(1, "a", 0.0, True), (1, "a", 1.0, False)])
        r = S.score(rows, 4)
        self.assertEqual((r["next"][0], r["skips"][0], r["pairs"], r["comparisons"]), (100.0, 100.0, 1, 1))

    def test_nothing_played(self):
        r = self.measured([])
        self.assertEqual((r["picks"]["pairs"], r["picks"]["next"]), (0, None))
        self.assertIn("Nothing to score", S.words(r))
        r = self.measured(listening(True, 2, skips=False))
        self.assertIsNone(r["picks"]["skips"])
        self.assertIn("take it as a hint", S.words(r))

    def test_compare_tells_a_gain_from_luck(self):
        snap, ev = library(), listening(True)
        rows, (found, _left) = S.home(snap, {e["id"] for e in ev}), S.pairs(ev, 0)
        good = S.places(found, S.picks(snap, rows), len(rows))
        rng = np.random.default_rng(5)
        def shuffled(_s, _d): return dict(zip(snap.keys, rng.permutation(len(rows)).tolist()))  # noqa: E704
        poor = S.places(found, shuffled, len(rows))
        self.assertGreaterEqual(S.compare(good, poor, len(rows))["next"][1], 99)
        self.assertLessEqual(S.compare(poor, good, len(rows))["skips"][1], 1)
        self.assertEqual(S.compare(good, good, len(rows))["next"], (0.0, 50))

    def test_most_played_looks_only_at_earlier_days(self):
        snap = library(4, 2)
        ev = [play(0, "s1"), play(S.DAY, "s2"), play(S.DAY + 300, "s2"), play(2 * S.DAY, "s0")]
        day = date.fromtimestamp(START).toordinal()
        of = S.most_played(ev, snap, S.home(snap, set(snap.keys)))
        self.assertEqual(of("s0", day), {"s0": 1.5, "s1": 1.5, "s2": 1.5, "s3": 1.5})
        self.assertEqual(of("s0", day + 2), {"s2": 0.0, "s1": 1.0, "s0": 2.5, "s3": 2.5})


class TheOrder(unittest.TestCase):
    def test_the_measured_order_is_the_one_instant_mix_uses(self):
        snap = library()
        snap.bpm = {k: 100 if i % 2 else 140 for i, k in enumerate(snap.keys)}
        rows = service._in_library(snap, 1)
        for n in (5, 20, 45):                                # 45: too few songs share the tempo, so nothing is dropped
            got = [s["id"] for s in service.answer({"kind": "track", "count": n, "seed": {"id": "nd-s7"}}, snap)["songs"]]
            order = [rows[r] for r in service.ranking(snap, "nd-s7", rows, n)]
            self.assertEqual(got, order[:n])
            self.assertEqual(sorted(order), sorted(set(rows.values()) - {"nd-s7"}))


class OnAServer(unittest.TestCase):
    def test_the_mixes_it_leaves_out_and_the_command(self):
        from sonomill.core import users
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "state.json"
            p.write_text(json.dumps({"history": {"Daily - Radio": {"2026-12-01": ["FULL PLAYLIST V2/s1.mp3", "FULL PLAYLIST V2/s2.mp3"], "x": []}}}), encoding="utf-8")
            with mock.patch.object(users, "state_path", return_value=p):
                self.assertEqual(S.own_mixes(), [(date(2026, 12, 1), {"s1", "s2"})])
            with mock.patch.object(users, "state_path", return_value=Path(d) / "none.json"):
                self.assertEqual(S.own_mixes(), [])
        from sonomill.listening import skipdata
        ev = [dict(e, t=e["t"] - START + time.time() - 25 * S.DAY) for e in listening(True)]
        with mock.patch.object(skipdata, "events", return_value=ev), mock.patch.object(service, "load_snapshot", return_value=library()), \
                mock.patch.object(S, "own_mixes", return_value=[]), mock.patch("builtins.print") as out:
            self.assertEqual(S.main(["--json"]), 0)
        self.assertGreater(json.loads(out.call_args[0][0])["picks"]["next"][0], 60)


if __name__ == "__main__":
    unittest.main()
