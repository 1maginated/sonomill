r"""lyrics_asr.py (roadmap 16, 9 Dec 2026): cutting a song into sung phrases, and picking an engine. No model is loaded:
the engines' imports are patched; the audio is synthetic."""
import os, sys, unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.lyrics import asr as A  # noqa: E402

SR = 16000


def song(*bursts, total=30.0, noise=0.002):
    """Quiet noise with loud 220 Hz bursts at (start, end) seconds."""
    rng = np.random.default_rng(1)
    x = (rng.standard_normal(int(total * SR)) * noise).astype(np.float32)
    for a, b in bursts:
        t = np.arange(int(a * SR), int(b * SR)) / SR
        x[int(a * SR):int(b * SR)] += 0.4 * np.sin(2 * np.pi * 220 * t).astype(np.float32)
    return x


class PhraseTest(unittest.TestCase):
    def test_silence_has_no_phrases(self):
        self.assertEqual(A.phrases(np.zeros(SR * 10, dtype=np.float32), SR), [])

    def test_two_bursts_are_two_phrases(self):
        got = A.phrases(song((2.0, 6.0), (12.0, 15.0)), SR)
        self.assertEqual(len(got), 2)
        for (a, b), (wa, wb) in zip(got, [(2.0, 6.0), (12.0, 15.0)]):
            self.assertAlmostEqual(a, wa, delta=0.35)
            self.assertAlmostEqual(b, wb, delta=0.35)

    def test_short_gap_does_not_split_a_phrase(self):
        self.assertEqual(len(A.phrases(song((2.0, 5.0), (5.3, 8.0)), SR)), 1)

    def test_a_long_phrase_is_cut_into_pieces(self):
        got = A.phrases(song((1.0, 71.0), total=75.0), SR)
        self.assertGreaterEqual(len(got), 3)
        self.assertTrue(all(b - a <= A.MAX_PHRASE + 0.01 for a, b in got))

    def test_blips_are_ignored(self):
        self.assertEqual(A.phrases(song((5.0, 5.15)), SR), [])


class LinesTest(unittest.TestCase):
    def test_each_phrase_becomes_a_timed_line(self):
        self.assertEqual(A.to_lines([(2.0, 6.0), (12.0, 15.0)], ["hello there", "  "]), [(2.0, "hello there")])

    def test_long_text_is_split_on_sentence_marks(self):
        lines = A.to_lines([(10.0, 30.0)], ["first part of the line, still the first one. Second part here? And a third one too"])
        times = [t for t, _ in lines]
        self.assertEqual(times[0], 10.0)                       # later pieces are placed by how far into the text they start
        self.assertEqual(times, sorted(times))
        self.assertTrue(all(10.0 <= t < 30.0 for t in times))
        self.assertEqual(" ".join(w for _, w in lines), "first part of the line, still the first one. Second part here? And a third one too")
        self.assertGreater(len(lines), 1)


class EngineTest(unittest.TestCase):
    def test_qwen_when_installed(self):
        with mock.patch.object(A, "_loads", side_effect=lambda m: True):
            self.assertIsInstance(A.make_engine({"engine": "qwen", "qwen_model": "x", "device": "cpu"}), A.QwenEngine)

    def test_whisper_fallback_when_qwen_is_missing(self):
        with mock.patch.object(A, "_loads", side_effect=lambda m: m != "qwen_asr"):
            e = A.make_engine({"engine": "qwen", "whisper_model": "large-v3", "device": "cpu"})
        self.assertIsInstance(e, A.WhisperEngine)

    def test_nothing_installed_says_what_to_install(self):
        with mock.patch.object(A, "_loads", return_value=False):
            with self.assertRaises(A.EngineMissing) as cm:
                A.make_engine({"engine": "qwen", "device": "cpu"})
        self.assertIn("pip install", str(cm.exception))

    def test_qwen_installed_but_broken_falls_back_to_whisper(self):
        # 10 Dec on the owner's server: sentence-transformers pulled transformers 5, and qwen-asr (pinned to 4.57.6)
        # then failed on import with a TypeError. find_spec still said "installed".
        real_import = __import__

        def fake_import(name, *a, **k):
            if name == "qwen_asr":
                raise TypeError("check_model_inputs() got an unexpected keyword argument")
            if name == "stable_whisper":
                return mock.MagicMock()
            return real_import(name, *a, **k)
        with mock.patch.object(A, "_have", return_value=True), mock.patch("builtins.__import__", side_effect=fake_import):
            e = A.make_engine({"engine": "qwen", "whisper_model": "large-v3", "device": "cpu"})
        self.assertIsInstance(e, A.WhisperEngine)


if __name__ == "__main__":
    unittest.main()
