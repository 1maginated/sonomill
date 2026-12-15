r"""lyrics-align.py (9 Dec 2026, extra "lyrics_align"): one offset per song from stable-ts, only when the lines agree.
stable-ts is never loaded: main() gets a fake aligner. Everything happens in a temporary folder."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402

A = load_script("sonomill/lyrics/align.py", "lyrics_align_under_test")
LRC = "[ar:Someone]\n[00:12.29] one\n[00:15.00] two\n[00:18.50]\n[00:20.00] three\n[00:24.00][01:00.00] four\n" \
      "[00:28.00] <00:28.00>five <00:28.50>words\n[00:31.00] six\n"


class TextTest(unittest.TestCase):
    def test_parse_keeps_worded_lines_in_order(self):
        self.assertEqual(A.parse_lrc(LRC), [(12.29, "one"), (15.0, "two"), (20.0, "three"), (24.0, "four"),
                                            (28.0, "five words"), (31.0, "six")])

    def test_shift_moves_every_stamp_and_keeps_tags(self):
        out = A.shift_lrc(LRC, 1.0)
        self.assertIn("[ar:Someone]", out)
        self.assertIn("[00:13.29] one", out)
        self.assertIn("[00:25.00][01:01.00] four", out)
        self.assertIn("<00:29.00>five <00:29.50>words", out)
        self.assertIn("[00:00.00]", A.shift_lrc("[00:00.50] early\n", -2.0))


    def test_language_from_the_lyrics_script(self):
        # stable-ts 2.19 refuses to align without a language (found on the owner's server, 9 Dec 2026)
        self.assertEqual(A.language_from_text(["きみの声", "fly away"]), "ja")
        self.assertEqual(A.language_from_text(["사랑해", "oh"]), "ko")
        self.assertIsNone(A.language_from_text(["I'm going back to 505"]))


class DecideTest(unittest.TestCase):
    def test_consistent_lag_is_shifted(self):
        pairs = [(t, t + 1.1 + j) for t, j in zip([10, 14, 18, 22, 26, 30], [0, .1, -.1, .05, 0, 2.5])]
        status, off, agree = A.decide_offset(pairs)
        self.assertEqual((status, agree), ("shift", 5))       # the one stray line (+2.5 s) does not count
        self.assertAlmostEqual(off, 1.1, delta=0.05)

    def test_already_on_time_is_left_alone(self):
        self.assertEqual(A.decide_offset([(t, t + 0.1) for t in range(10, 40, 5)])[0], "fine")

    def test_disagreeing_lines_are_not_trusted(self):
        pairs = [(10, 11), (14, 17), (18, 16), (22, 30), (26, 25), (30, 35)]
        self.assertEqual(A.decide_offset(pairs)[0], "unsure")

    def test_too_few_lines_or_a_huge_jump(self):
        self.assertEqual(A.decide_offset([(10, 11), (14, 15)])[0], "unsure")
        self.assertEqual(A.decide_offset([(t, t + 40) for t in range(10, 40, 5)])[0], "unsure")


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.music = self.tmp / "library"
        self.music.mkdir()
        (self.music / "Song.mp3").write_bytes(b"x")
        (self.music / "Song.lrc").write_text(LRC, encoding="utf-8")
        patches = [mock.patch.object(A, "STATE_FILE", self.tmp / "lyrics-align.tsv"),
                   mock.patch.object(A, "ORIGINALS", self.tmp / "ai" / "orig"),
                   mock.patch.object(A.sonopaths, "LIB", self.music),
                   mock.patch.object(A, "TRANSCRIBED_LEDGER", self.tmp / "lyrics-transcribed.tsv")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.calls = []

    def late_by(self, secs):
        def fake(audio, lines, first=0.0):
            self.calls.append(audio)
            return [t + secs for t, _ in A.parse_lrc(LRC)][:len(lines)]
        return fake

    def test_switched_off_does_nothing(self):
        with mock.patch.object(A, "extra_on", return_value=False):
            self.assertEqual(A.main([], aligner=self.late_by(1.0)), 0)
        self.assertEqual(self.calls, [])

    def test_shift_keeps_the_original_and_undo_restores_it(self):
        with mock.patch.object(A, "extra_on", return_value=True):
            self.assertEqual(A.main([], aligner=self.late_by(1.2)), 0)
        self.assertIn("[00:13.49] one", (self.music / "Song.lrc").read_text(encoding="utf-8"))
        self.assertEqual((self.tmp / "ai" / "orig" / "Song.lrc").read_text(encoding="utf-8"), LRC)
        with mock.patch.object(A, "extra_on", return_value=True):          # tried once: a second run leaves it alone
            A.main([], aligner=self.late_by(5.0))
        self.assertEqual(len(self.calls), 1)
        A.main(["--undo"])
        self.assertEqual((self.music / "Song.lrc").read_text(encoding="utf-8"), LRC)

    def test_our_own_transcriptions_are_left_alone(self):
        # roadmap 16: a transcription is already timed against our audio; shifting it would also make it look hand-edited
        from sonomill.lyrics import marks as lyrics_marks
        (self.music / "Song.lrc").unlink()
        led = lyrics_marks.Ledger(self.tmp / "lyrics-transcribed.tsv")
        ours = lyrics_marks.write_new(self.music / "Song.mp3", ".lrc", LRC, led)
        with mock.patch.object(A, "extra_on", return_value=True):
            A.main([], aligner=self.late_by(1.2))
        self.assertEqual(self.calls, [])
        self.assertTrue(lyrics_marks.is_ours(ours, led))

    def test_dry_run_changes_nothing(self):
        with mock.patch.object(A, "extra_on", return_value=True):
            A.main(["--dry-run"], aligner=self.late_by(1.2))
        self.assertEqual((self.music / "Song.lrc").read_text(encoding="utf-8"), LRC)
        self.assertFalse((self.tmp / "lyrics-align.tsv").exists())

    def test_one_failing_song_does_not_stop_the_run(self):
        def boom(audio, lines, first=0.0):
            raise RuntimeError("bad audio")
        with mock.patch.object(A, "extra_on", return_value=True):
            self.assertEqual(A.main([], aligner=boom), 0)
        self.assertIn("unsure", (self.tmp / "lyrics-align.tsv").read_text(encoding="utf-8"))
        self.assertEqual((self.music / "Song.lrc").read_text(encoding="utf-8"), LRC)


if __name__ == "__main__":
    unittest.main()
