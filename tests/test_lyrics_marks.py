r"""lyrics_marks.py (roadmap 16, 9 Dec 2026): how transcribed lyrics are judged, marked, written and recognised later.
Real lyrics (from a person or a lyrics site) must never be overwritten; ours must always be recognisable and replaceable."""
import os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.lyrics import marks as M  # noqa: E402

SONG = ["I been walking down this road all night", "Looking for the light you left behind",
        "Every corner of this town remembers you", "And I keep on calling out your name",
        "Hold on, hold on, don't let it fade away", "We were young and we were made of gold"]


class QualityTest(unittest.TestCase):
    def test_real_sounding_lyrics_pass(self):
        ok, why = M.judge(SONG, duration=180)
        self.assertTrue(ok, why)

    def test_too_few_words_is_rejected(self):
        self.assertEqual(M.judge(["yeah", "uh huh"], duration=180), (False, "too few words"))

    def test_a_looping_hallucination_is_rejected(self):
        ok, why = M.judge(["la la la la la"] * 30, duration=180)
        self.assertFalse(ok)
        self.assertIn(why, ("too repetitive", "too few distinct words"))

    def test_known_whisper_filler_is_rejected(self):
        lines = ["Thank you for watching", "Please subscribe to my channel"] + SONG[:2]
        self.assertEqual(M.judge(lines, duration=180), (False, "filler text"))

    def test_too_fast_to_be_singing(self):
        ok, why = M.judge(SONG * 10, duration=20)
        self.assertEqual((ok, why), (False, "implausible words per minute"))

    def test_chorus_repeats_are_fine(self):
        chorus = ["Hold on, hold on, don't let it fade away", "We were young and we were made of gold"]
        ok, why = M.judge(SONG + chorus * 3, duration=200)
        self.assertTrue(ok, why)


class RenderTest(unittest.TestCase):
    def test_synced_output_has_hidden_tags_and_a_visible_note(self):
        text = M.render([(12.5, "first line"), (15.0, "second line")], visible_note=True)
        self.assertIn("[re:Sonomill lyrics-transcribe]", text)
        self.assertIn("[by:AI transcription]", text)
        self.assertIn("[00:00.00]" + M.NOTE, text)
        self.assertIn("[00:12.50]first line", text)

    def test_note_moves_before_a_very_early_first_line(self):
        text = M.render([(0.0, "straight in")], visible_note=True)
        lines = [l for l in text.splitlines() if l.startswith("[00:")]
        self.assertEqual(lines[0], "[00:00.00]" + M.NOTE)
        self.assertEqual(lines[1], "[00:00.00]straight in")

    def test_plain_output_starts_with_the_note(self):
        text = M.render([(None, "first line"), (None, "second line")], visible_note=True)
        self.assertEqual(text.splitlines()[0], M.NOTE)
        self.assertNotIn("[00:", text)

    def test_note_can_be_turned_off(self):
        self.assertNotIn(M.NOTE, M.render([(1.0, "a")], visible_note=False))

    def test_words_only_strips_marks_and_stamps(self):
        text = M.render([(12.5, "first line"), (15.0, "second line")], visible_note=True)
        self.assertEqual(M.words_only(text), ["first line", "second line"])
        self.assertEqual(M.words_only("[ar:x]\n[00:01.00] <00:01.00>hi <00:01.50>there\n\nplain\n"), ["hi there", "plain"])


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.song = self.tmp / "Song.mp3"
        self.song.write_bytes(b"x")
        self.ledger = M.Ledger(self.tmp / "lyrics-transcribed.tsv")

    def test_write_new_creates_and_records(self):
        path = M.write_new(self.song, ".lrc", "[00:01.00]hi\n", self.ledger, engine="qwen", model="0.6B")
        self.assertEqual(path, self.tmp / "Song.lrc")
        self.assertTrue(M.is_ours(path, self.ledger))

    def test_write_new_never_overwrites_any_sidecar(self):
        (self.tmp / "Song.txt").write_text("real words", encoding="utf-8")
        self.assertIsNone(M.write_new(self.song, ".lrc", "[00:01.00]hi\n", self.ledger))
        self.assertFalse((self.tmp / "Song.lrc").exists())
        self.assertEqual((self.tmp / "Song.txt").read_text(encoding="utf-8"), "real words")

    def test_a_human_file_is_not_ours(self):
        p = self.tmp / "Song.lrc"
        p.write_text("[00:01.00]hi\n", encoding="utf-8")
        self.assertFalse(M.is_ours(p, self.ledger))

    def test_an_edited_transcription_counts_as_human(self):
        path = M.write_new(self.song, ".txt", "words\n", self.ledger)
        path.write_text("words, fixed by hand\n", encoding="utf-8")
        self.assertFalse(M.is_ours(path, self.ledger))

    def test_ledger_survives_a_reload(self):
        path = M.write_new(self.song, ".txt", "words\n", self.ledger)
        again = M.Ledger(self.tmp / "lyrics-transcribed.tsv")
        self.assertTrue(M.is_ours(path, again))

    def test_has_real_lyrics_ignores_our_unchanged_file(self):
        self.assertFalse(M.has_real_lyrics(self.song, self.ledger))
        path = M.write_new(self.song, ".txt", "words\n", self.ledger)
        self.assertFalse(M.has_real_lyrics(self.song, self.ledger))
        path.write_text("edited\n", encoding="utf-8")
        self.assertTrue(M.has_real_lyrics(self.song, self.ledger))

    def test_set_aside_moves_ours_out_of_the_music_folder(self):
        path = M.write_new(self.song, ".lrc", "[00:01.00]hi\n", self.ledger)
        keep = self.tmp / "replaced"
        self.assertTrue(M.set_aside(path, self.ledger, keep))
        self.assertFalse(path.exists())
        self.assertTrue((keep / "Song.lrc").exists())
        self.assertFalse(M.is_ours(path, M.Ledger(self.tmp / "lyrics-transcribed.tsv")))

    def test_set_aside_refuses_a_human_file(self):
        p = self.tmp / "Song.lrc"
        p.write_text("real\n", encoding="utf-8")
        self.assertFalse(M.set_aside(p, self.ledger, self.tmp / "replaced"))
        self.assertTrue(p.exists())


if __name__ == "__main__":
    unittest.main()
