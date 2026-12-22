"""calibrate.py (roadmap item 12, 9 Dec 2026): Radio's genre mix stays near the listener's long-term taste.
    python -m unittest tests.test_calibrate -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonomill.mixes import calibrate as cal  # noqa: E402
import sonomill.listening as SL  # noqa: E402
import sonomill.mixes as SM  # noqa: E402

# A library that is 30% phonk; the listener's 90 days are 45% phonk; the ranking is phonk-first (a 3-day phonk binge).
GEN = {}
for i in range(30):
    GEN["p%d" % i] = ["Phonk"]
for i in range(70):
    GEN["o%d" % i] = ["Pop"] if i % 2 else ["Rock"]
LIB = list(GEN)
PLAYS = ["p%d" % (i % 30) for i in range(45)] + ["o%d" % (i % 70) for i in range(55)]
RANKED = ["p%d" % i for i in range(30)] + ["o%d" % i for i in range(70)]


class Calibrate(unittest.TestCase):
    def test_target_blends_plays_and_library(self):
        t = cal.target(PLAYS, LIB, GEN)
        self.assertAlmostEqual(t["phonk"], 0.7 * 0.45 + 0.3 * 0.30)

    def test_binge_cannot_take_over(self):
        cap = cal.caps(cal.target(PLAYS, LIB, GEN), 40)
        chosen, skipped = cal.pick(RANKED, GEN, cap, 40)
        phonk = sum(1 for c in chosen if GEN[c] == ["Phonk"])
        self.assertEqual(len(chosen), 40)
        self.assertEqual(phonk, cap["phonk"])                   # ceil(40 * (0.405 + 0.05)) = 19, not 30
        self.assertEqual(phonk, 19)
        self.assertEqual(len(skipped), 30 - 19)

    def test_loved_genre_keeps_its_share(self):
        plays = ["p%d" % (i % 30) for i in range(100)]          # listens to nothing else
        cap = cal.caps(cal.target(plays, LIB, GEN), 40)
        chosen, _ = cal.pick(RANKED, GEN, cap, 40)
        self.assertGreaterEqual(sum(1 for c in chosen if GEN[c] == ["Phonk"]), 30)

    def test_unknown_genre_gets_exploration_room(self):
        cap = cal.caps({"Pop": 0.5}, 40)
        self.assertEqual(cap[None], 4)
        self.assertTrue(cal.allowed("x", {"x": ["Jazz"]}, __import__("collections").Counter(), cap))

    def test_family_spellings_share_one_cap(self):
        gen = {"a": ["Phonk"], "b": ["Drift Phonk"], "c": ["Brazilian Phonk", "Gym"], "d": ["Funk Automotivo"], "e": ["Pop"]}
        self.assertEqual(cal.labels(gen["c"]), {"phonk", "Gym"})
        self.assertEqual(cal.labels(["Brazilian Funk"]), {"funk"})
        chosen, skipped = cal.pick(list(gen), gen, {"phonk": 2, "Gym": 5, None: 5}, 5)
        self.assertEqual(chosen, ["a", "b", "d", "e"])
        self.assertEqual(skipped, ["c"])

    def test_library_genres_reads_the_mix_cache(self):
        import json, tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "cache.json"
            p.write_text(json.dumps({"FULL PLAYLIST V2/abc.mp3": [1, 2, ["Phonk", "Gym"]], "x.mp3": [1, 2]}))
            self.assertEqual(cal.library_genres(p), {"abc": ["Phonk", "Gym"], "x": []})
        self.assertEqual(cal.library_genres("/no/such/file"), {})

    def test_no_plays_falls_back_to_library(self):
        self.assertEqual(cal.target([], LIB, GEN), cal.shares(LIB, GEN))
        self.assertEqual(cal.shares([], GEN), {})

    def test_songs_without_genres_are_never_held(self):
        chosen, _ = cal.pick(["a", "b"], {}, cal.caps({}, 2), 2)
        self.assertEqual(chosen, ["a", "b"])


if __name__ == "__main__":
    unittest.main()


class RadioWiring(unittest.TestCase):
    """radio.draw() with made-up vectors: a phonk-heavy week of seeds must not fill Radio past the cap."""
    def test_radio_draw_is_calibrated(self):
        import numpy as np
        from unittest import mock
        from sonomill.mixes import radio
        from sonomill.discovery import similar
        rng = np.random.default_rng(0)
        ids = ["p%02d" % i for i in range(60)] + ["o%02d" % i for i in range(140)]
        base = rng.normal(size=(1, 16))
        vec = rng.normal(size=(200, 16)) * 0.5
        vec[:60] += base * 3                           # the phonk songs sit close together
        vec /= np.linalg.norm(vec, axis=1, keepdims=True)
        genres = {i: {"genres": ["Phonk"] if i.startswith("p") else ["Pop"]} for i in ids}
        now = 1_800_000_000.0
        week = [(now - 3600 * h, "p%02d" % (h % 12)) for h in range(60)]            # 60 recent phonk plays (seeds)
        older = [(now - 86400 * (20 + d % 60), "o%02d" % (d % 140)) for d in range(200)]  # months of mostly pop
        res = lambda path: genres if path == similar.RESULTS else {}
        with mock.patch.object(radio, "read_plays", return_value=week + older), \
                mock.patch.object(similar, "pick_models", return_value=({"m": 1.0}, "test vectors")), \
                mock.patch.object(similar, "build", return_value=(ids, {"m": vec})), \
                mock.patch.object(similar, "read_jsonl", side_effect=res), \
                mock.patch.object(radio, "MAX_SHARE", 1.0), \
                mock.patch.dict(sys.modules, {"sonomill.mixes.video_mixes": mock.Mock(stems=lambda: set()),
                                              "sonomill.mixes.freshness": None, "sonomill.tags.songid": None,
                                              "sonomill.listening.taste": None, "sonomill.listening.skipdata": None}), \
                mock.patch.object(SL, "taste", None, create=True), mock.patch.object(SL, "skipdata", None, create=True), \
                mock.patch.object(SM, "freshness", None, create=True):
            with mock.patch.object(cal, "ENABLED", False):
                before, _t, _n = radio.draw("2026-12-09", count=40, now=now)
            after, _t, note = radio.draw("2026-12-09", count=40, now=now)
        ph = lambda tr: sum(1 for t in tr if Path(t).stem.startswith("p"))
        self.assertGreater(ph(before), 30)
        tgt = cal.target([s for _t, s in week + older], ids, {i: g["genres"] for i, g in genres.items()})
        self.assertLessEqual(ph(after), cal.caps(tgt, 40)["phonk"])
        self.assertLess(ph(after), ph(before))
        self.assertIn("genre balance", note)
