r"""lyrics_signal.py (roadmap 16, 9 Dec 2026): lyrics as one more "these belong together" signal next to the sound vectors.
Pure numpy on made-up vectors."""
import os, sys, tempfile, unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.lyrics import similarity as L  # noqa: E402


def vecs():
    # love songs point one way, party songs another; "x" is a love song with no sound vector of note
    return {"love1": [1, 0, 0], "love2": [0.9, 0.1, 0], "party1": [0, 1, 0], "party2": [0.1, 0.9, 0], "calm": [0, 0, 1]}


class SignalTest(unittest.TestCase):
    def setUp(self):
        d = vecs()
        self.ids = sorted(d)
        self.path = Path(tempfile.mkdtemp()) / "full-lyrics.npz"
        np.savez(self.path, ids=np.array(self.ids), vecs=np.array([d[i] for i in self.ids], dtype=np.float32),
                 hashes=np.array(["h"] * len(self.ids)))
        self.index, self.matrix = L.load(self.path)

    def test_load_matches_the_cache(self):
        self.assertEqual(sorted(self.index), self.ids)
        self.assertEqual(self.matrix.shape, (5, 3))

    def test_songs_whose_words_match_the_seeds_score_higher(self):
        aff = L.affinity([("love1", 1.0)], self.index, self.matrix)
        self.assertGreater(aff["love2"], aff["party1"])
        self.assertTrue(all(0.0 <= v <= 1.0 for v in aff.values()))

    def test_no_seed_with_lyrics_means_no_opinion(self):
        self.assertEqual(L.affinity([("instrumental", 1.0)], self.index, self.matrix), {})

    def test_weight_zero_changes_nothing(self):
        sound = {"love2": 0.4, "party1": 0.6, "nolyrics": 0.5}
        self.assertEqual(L.blend(sound, {"love2": 0.9, "party1": 0.1}, 0.0), sound)

    def test_weight_lifts_a_lyric_neighbour_and_leaves_songs_without_lyrics_alone(self):
        sound = {"love2": 0.4, "party1": 0.6, "nolyrics": 0.5}
        out = L.blend(sound, {"love2": 0.9, "party1": 0.1}, 0.3)
        self.assertGreater(out["love2"], sound["love2"])
        self.assertLess(out["party1"], sound["party1"])
        self.assertEqual(out["nolyrics"], 0.5)

    def test_missing_cache_is_harmless(self):
        idx, mat = L.load(Path(tempfile.mkdtemp()) / "none.npz")
        self.assertEqual(idx, {})
        self.assertEqual(L.affinity([("love1", 1.0)], idx, mat), {})


class SimilarCliTest(unittest.TestCase):
    def test_similar_offers_the_lyrics_vectors(self):
        from sonomill.discovery import similar
        self.assertEqual(similar.pick_models("lyrics", 0.5)[0], {"lyrics": 1.0})


if __name__ == "__main__":
    unittest.main()
