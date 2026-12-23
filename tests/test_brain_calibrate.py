"""brain.py + calibrate.order (roadmap item 12, 11 Dec 2026): the brain's top of the list keeps the listener's long-term
genre mix instead of letting one family fill it (9 Dec skew report: phonk was 62.6% of the brain's top 10% against 29% of
the library and 43% of plays).
    python -m unittest tests.test_brain_calibrate -v
"""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonomill.mixes import calibrate as cal  # noqa: E402
import sonomill.discovery as _SD  # noqa: E402  (recommend.py moved here, 19 Dec 2026)

# Library: 30% phonk, 10% Gym-tagged phonk, the rest Pop/Rock. The ranking puts every phonk song first.
GEN = {}
for i in range(30):
    GEN["p%d" % i] = ["Phonk"]
for i in range(10):
    GEN["g%d" % i] = ["Drift Phonk", "Gym"]
for i in range(60):
    GEN["o%d" % i] = ["Pop"] if i % 2 else ["Rock"]
LIB = list(GEN)
RANKED = ["g%d" % i for i in range(10)] + ["p%d" % i for i in range(30)] + ["o%d" % i for i in range(60)]
PLAYS = ["p%d" % (i % 30) for i in range(40)] + ["o%d" % (i % 60) for i in range(60)]


def family_share(ids, fam):
    return sum(1 for s in ids if fam in cal.labels(GEN[s])) / len(ids)


class Order(unittest.TestCase):
    def setUp(self):
        self.tgt = cal.target(PLAYS, LIB, GEN)

    def test_keeps_every_song_once(self):
        out = cal.order(RANKED, GEN, self.tgt, block=10)
        self.assertEqual(sorted(out), sorted(RANKED))

    def test_top_block_follows_the_target(self):
        out = cal.order(RANKED, GEN, self.tgt, block=10)
        top = out[:10]
        cap = cal.caps(self.tgt, 10)["phonk"]
        self.assertLessEqual(sum(1 for s in top if "phonk" in cal.labels(GEN[s])), cap)
        self.assertLess(family_share(top, "phonk"), family_share(RANKED[:10], "phonk"))

    def test_best_first_inside_a_genre(self):
        out = cal.order(RANKED, GEN, self.tgt, block=10)
        for prefix in ("g", "p", "o"):   # songs with the same genres keep their ranked order
            self.assertEqual([s for s in out if s[0] == prefix], [s for s in RANKED if s[0] == prefix])

    def test_short_block_is_filled_with_the_best_left(self):
        # Only phonk left at the end: the caps cannot be met, so the block still fills, best first.
        ranked = ["p%d" % i for i in range(30)]
        out = cal.order(ranked, GEN, {"phonk": 0.1}, block=10)
        self.assertEqual(out, ranked)

    def test_songs_without_genres_pass(self):
        gen = dict(GEN, x1=[], x2=None)
        out = cal.order(["x1"] + RANKED + ["x2"], gen, self.tgt, block=10)
        self.assertEqual(out[0], "x1")
        self.assertEqual(len(out), len(RANKED) + 2)


class BrainBuild(unittest.TestCase):
    """brain.build() reorders by calibrated rank before turning ranks into weights; BRAIN_CALIBRATE=0 keeps the old order."""

    def _build(self, enabled):
        rows = []
        for n, sid in enumerate(RANKED):   # score falls along RANKED, so the uncalibrated top is all phonk
            rows.append({"id": sid, "title": sid, "artist": "a", "score": 1000 - n, "plays": 0,
                         "skip_penalty": 0.0, "reasons": [], "genres": GEN[sid]})
        for sid in PLAYS:
            next(r for r in rows if r["id"] == sid)["plays"] += 1
        fake = types.ModuleType("recommend")
        fake.LAST_ROWS = []
        fake.analyse = lambda now, count, keep_all=False: fake.LAST_ROWS.__setitem__(slice(None), rows)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(sys.modules, {"sonomill.discovery.recommend": fake}), \
                mock.patch.object(_SD, "recommend", fake, create=True):
            from sonomill.mixes import brain
            with mock.patch.object(brain, "SCORES", Path(d) / "brain-scores.json"), \
                    mock.patch.object(brain, "OUT", Path(d)), \
                    mock.patch.object(brain, "CALIBRATE", enabled), \
                    mock.patch.object(brain, "_library_genres", lambda: {}), \
                    mock.patch.object(brain._users, "current", lambda: brain._users.OWNER_UID):
                with mock.patch.object(brain, "MIN_SCORED", 20):
                    payload = brain.build(now=1_800_000_000)
            return payload

    def _top_share(self, payload, frac=0.1):
        w = payload["weights"]
        top = sorted(w, key=lambda k: -w[k])[: int(len(w) * frac)]
        return family_share(top, "phonk")

    def test_calibrated_top_is_closer_to_taste(self):
        before = self._top_share(self._build(False))
        after = self._top_share(self._build(True))
        self.assertEqual(before, 1.0)
        self.assertLess(after, 0.75)

    def test_payload_says_whether_it_calibrated(self):
        self.assertTrue(self._build(True)["calibrated"])
        self.assertFalse(self._build(False)["calibrated"])

    def test_same_weight_range(self):
        w = self._build(True)["weights"]
        self.assertAlmostEqual(min(w.values()), 0.45)
        self.assertAlmostEqual(max(w.values()), 1.75)


class Preview(unittest.TestCase):
    def test_preview_writes_nothing_and_shows_both_orders(self):
        from sonomill.mixes import brain
        rows = [{"id": sid, "score": -n, "plays": 1 if sid in PLAYS else 0, "genres": GEN[sid]}
                for n, sid in enumerate(RANKED)][::-1]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(brain, "SCORES", Path(d) / "s.json"), \
                mock.patch.object(brain, "_library_genres", lambda: {}):
            p = brain.preview(rows)
            self.assertFalse((Path(d) / "s.json").exists())
        self.assertEqual(p["n"], 10)
        self.assertEqual(p["plain"]["phonk"], 1.0)
        self.assertLess(p["calibrated"]["phonk"], 0.75)


if __name__ == "__main__":
    unittest.main()
