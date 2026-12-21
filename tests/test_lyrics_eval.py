r"""lyrics-eval.py (roadmap 16, 9 Dec 2026): does adding lyrics to song similarity predict tomorrow's plays better? Synthetic
library: sound vectors are noise, so only the lyrics can tell which songs belong together."""
import os, sys, unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402

E = load_script("sonomill/lyrics/evaluate.py", "lyrics_eval_under_test")


def unit(X):
    X = X - X.mean(0)
    return X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-9)


class EvalTest(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        self.ids = ["s%03d" % k for k in range(300)]
        self.topic = {sid: k % 10 for k, sid in enumerate(self.ids)}          # 10 lyric topics
        centres = rng.standard_normal((10, 16))
        self.sound = ({sid: k for k, sid in enumerate(self.ids)}, unit(rng.standard_normal((300, 32)).astype(np.float32)))
        lyr = np.array([centres[self.topic[s]] + 0.3 * rng.standard_normal(16) for s in self.ids], dtype=np.float32)
        self.lyrics = ({sid: k for k, sid in enumerate(self.ids)}, unit(lyr))
        rnd = rng.standard_normal((300, 16)).astype(np.float32)
        self.random_lyrics = ({sid: k for k, sid in enumerate(self.ids)}, unit(rnd))
        # each day the listener stays on one topic: today's plays predict tomorrow's
        self.days = []
        for d in range(20):
            t = d % 10
            pool = [s for s in self.ids if self.topic[s] == t]
            self.days.append(([(s, 1.0) for s in pool[:5]], set(pool[5:12])))

    def test_lyrics_that_carry_meaning_improve_the_hit_rate(self):
        r = E.evaluate(self.days, self.sound, self.lyrics, weights=(0.0, 0.3), k=50)
        self.assertGreater(r[0.3]["hit_rate"], r[0.0]["hit_rate"] + 0.2)
        self.assertLess(r[0.3]["mean_rank"], r[0.0]["mean_rank"])
        self.assertEqual(r[0.0]["days"], 20)

    def test_random_lyrics_do_not_help(self):
        r = E.evaluate(self.days, self.sound, self.random_lyrics, weights=(0.0, 0.3), k=50)
        self.assertLess(abs(r[0.3]["hit_rate"] - r[0.0]["hit_rate"]), 0.1)

    def test_days_without_targets_are_skipped(self):
        r = E.evaluate([([("s000", 1.0)], set())], self.sound, self.lyrics, weights=(0.0,), k=50)
        self.assertEqual(r[0.0]["days"], 0)

    def test_split_days_pairs_each_day_with_the_next(self):
        day = 86400
        plays = [(0 * day + 10, "a"), (0 * day + 20, "b"), (1 * day + 5, "c"), (1 * day + 6, "a"), (3 * day, "d")]
        pairs = E.split_days(plays, start=0, days=3)
        self.assertEqual(pairs[0], ([("a", 1.0), ("b", 1.0)], {"c"}))      # "a" was heard yesterday: not a new pick
        self.assertEqual(pairs[1], ([("a", 1.0), ("c", 1.0)], set()))


if __name__ == "__main__":
    unittest.main()
