r"""lyrics-embed.py (roadmap 16, 9 Dec 2026): a lyrics vector per song, from real or transcribed lyrics, in the same cache format
as the CLAP/MERT vectors so similar.py reads it. The embedding model is a fake; everything happens in a temporary folder."""
import os, sys, tempfile, unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402
from sonomill.lyrics import marks as M  # noqa: E402

E = load_script("sonomill/lyrics/embed.py", "lyrics_embed_under_test")
LONG = "\n".join(["line %d with some real words about love and rain" % k for k in range(6)])


class FakeEmbed:
    def __init__(self):
        self.seen = []

    def __call__(self, texts):
        self.seen += list(texts)
        return np.array([[len(t) % 7 + 1.0, t.count("love") + 0.5, 1.0] for t in texts], dtype=np.float32)


class EmbedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.lib = self.tmp / "lib"
        self.lib.mkdir()
        self.cache = self.tmp / "full-lyrics.npz"

    def song(self, stem, text=None, ext=".txt"):
        (self.lib / (stem + ".mp3")).write_bytes(b"x")
        if text is not None:
            (self.lib / (stem + ext)).write_text(text, encoding="utf-8")

    def test_only_songs_with_enough_words_get_a_vector(self):
        self.song("a", LONG)
        self.song("b", "too short")
        self.song("c")
        texts = E.collect(self.lib)
        self.assertEqual(sorted(texts), ["a"])

    def test_marks_and_stamps_are_not_embedded(self):
        self.song("a", M.render([(1.0 + k, "line %d with some real words about love" % k) for k in range(6)]), ext=".lrc")
        text = E.collect(self.lib)["a"]
        self.assertNotIn("AI", text)
        self.assertNotIn("[00:", text)

    def test_cache_is_written_like_the_sound_vectors(self):
        self.song("a", LONG)
        fake = FakeEmbed()
        E.update(self.lib, self.cache, fake)
        z = dict(np.load(self.cache, allow_pickle=False))
        self.assertEqual(z["ids"].tolist(), ["a"])
        self.assertEqual(z["vecs"].shape, (1, 3))

    def test_unchanged_text_is_not_embedded_again_but_changed_text_is(self):
        self.song("a", LONG)
        self.song("b", LONG + "\nmore")
        fake = FakeEmbed()
        E.update(self.lib, self.cache, fake)
        self.assertEqual(len(fake.seen), 2)
        (self.lib / "b.txt").write_text(LONG + "\nreal lyrics replaced the transcription", encoding="utf-8")
        fake2 = FakeEmbed()
        E.update(self.lib, self.cache, fake2)
        self.assertEqual(len(fake2.seen), 1)
        self.assertIn("real lyrics replaced", fake2.seen[0])

    def test_a_new_embedding_model_redoes_every_vector(self):
        self.song("a", LONG)
        E.update(self.lib, self.cache, FakeEmbed(), model="model-one")
        again = FakeEmbed()
        E.update(self.lib, self.cache, again, model="model-one")
        self.assertEqual(again.seen, [])
        other = FakeEmbed()
        E.update(self.lib, self.cache, other, model="model-two")
        self.assertEqual(len(other.seen), 1)
        self.assertEqual(str(np.load(self.cache, allow_pickle=False)["model"]), "model-two")

    def test_songs_that_lost_their_lyrics_are_dropped(self):
        self.song("a", LONG)
        self.song("b", LONG)
        E.update(self.lib, self.cache, FakeEmbed())
        (self.lib / "b.txt").unlink()
        E.update(self.lib, self.cache, FakeEmbed())
        self.assertEqual(np.load(self.cache)["ids"].tolist(), ["a"])

    def test_switched_off_does_nothing(self):
        self.song("a", LONG)
        fake = FakeEmbed()
        self.assertEqual(E.main(["--music-dir", str(self.lib), "--cache", str(self.cache)], embed=fake,
                                settings={"similarity_on": False}), 0)
        self.assertEqual(fake.seen, [])
        self.assertFalse(self.cache.exists())


if __name__ == "__main__":
    unittest.main()
