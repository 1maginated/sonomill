r"""lyrics-transcribe.py (roadmap 16, 9 Dec 2026): lyrics for songs that have none, marked as AI, never over real lyrics.
No model and no ffmpeg: main() gets a fake engine and a fake audio loader. Everything happens in a temporary folder."""
import os, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402
import lyrics_marks as M  # noqa: E402
import lyrics_settings  # noqa: E402

T = load_script("lyrics-transcribe.py", "lyrics_transcribe_under_test")
SR = 16000
WORDS = ["I been walking down this road all night", "Looking for the light you left behind",
         "Every corner of this town remembers you", "And I keep on calling out your name",
         "Hold on, hold on, don't let it fade away", "We were young and we were made of gold"]


class FakeEngine:
    name, device = "fake", "cpu"

    def __init__(self, texts=None):
        self.calls, self.texts = [], texts

    def transcribe(self, samples, sr, segments, language=None):
        self.calls.append(len(segments))
        texts = self.texts if self.texts is not None else [WORDS[k % len(WORDS)] for k in range(len(segments))]
        return texts[:len(segments)] + [""] * (len(segments) - len(texts)), "English"


def singing(seconds=120.0):
    """Six loud phrases with pauses: enough for the phrase cutter to find six lines."""
    x = np.zeros(int(seconds * SR), dtype=np.float32)
    t = np.arange(int(8 * SR)) / SR
    for k in range(6):
        a = int((5 + k * 15) * SR)
        x[a:a + len(t)] = 0.4 * np.sin(2 * np.pi * 220 * t)
    return x


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.lib = self.tmp / "library"
        self.lib.mkdir()
        for name in ("STATE_FILE", "LEDGER_FILE", "SECOND_STATE", "LOCK_FILE", "UNDO_DIR"):
            orig = getattr(T, name)
            setattr(T, name, self.tmp / orig.name)
            self.addCleanup(setattr, T, name, orig)
        self.settings = dict(lyrics_settings.DEFAULTS, transcribe_on=True)
        self.audio = {}

    def song(self, stem, seconds=120.0, audio=None):
        p = self.lib / (stem + ".mp3")
        p.write_bytes(b"x")
        self.audio[p.name] = singing(seconds) if audio is None else audio
        return p

    def loader(self, path):
        a = self.audio[Path(path).name]
        if isinstance(a, Exception):
            raise a
        return a

    def go(self, *extra, engine=None, now=None):
        self.engine = engine or FakeEngine()
        return T.main(["--music-dir", str(self.lib)] + list(extra), engine=self.engine, settings=self.settings,
                      loader=self.loader, busy=lambda: False, now=now or datetime(2026, 12, 9, 14, 0))

    def ledger(self):
        return M.Ledger(T.LEDGER_FILE)

    def test_writes_a_marked_synced_lrc(self):
        p = self.song("aaaa")
        self.assertEqual(self.go(), 0)
        lrc = p.with_suffix(".lrc")
        text = lrc.read_text(encoding="utf-8")
        self.assertIn("[by:AI transcription]", text)
        self.assertIn("[00:00.00]" + M.NOTE, text)
        self.assertIn("I been walking down this road all night", text)
        self.assertTrue(M.is_ours(lrc, self.ledger()))

    def test_never_touches_a_song_with_lyrics(self):
        p = self.song("bbbb")
        p.with_suffix(".txt").write_text("real words", encoding="utf-8")
        self.go()
        self.assertEqual(self.engine.calls, [])
        self.assertFalse(p.with_suffix(".lrc").exists())

    def test_rejected_text_is_recorded_and_not_retried(self):
        p = self.song("cccc")
        self.go(engine=FakeEngine(texts=["thank you for watching"] * 6))
        self.assertFalse(p.with_suffix(".lrc").exists())
        self.assertIn("rejected", T.STATE_FILE.read_text(encoding="utf-8"))
        self.go()
        self.assertEqual(self.engine.calls, [])

    def test_switched_off_does_nothing(self):
        self.settings["transcribe_on"] = False
        p = self.song("dddd")
        self.assertEqual(self.go(), 0)
        self.assertEqual(self.engine.calls, [])
        self.assertFalse(p.with_suffix(".lrc").exists())

    def test_gpu_work_waits_out_the_cover_window(self):
        self.song("eeee")
        gpu = FakeEngine()
        gpu.device = "cuda"
        self.go(engine=gpu, now=datetime(2026, 12, 9, 1, 30))
        self.assertEqual(gpu.calls, [])
        self.go(engine=gpu, now=datetime(2026, 12, 9, 4, 0))
        self.assertEqual(len(gpu.calls), 1)

    def test_too_short_or_unreadable_files_are_skipped_and_the_run_goes_on(self):
        self.song("ffff", audio=np.zeros(SR * 20, dtype=np.float32))
        self.song("gggg", audio=RuntimeError("ffmpeg could not read the file"))
        good = self.song("hhhh")
        self.assertEqual(self.go(), 0)
        self.assertTrue(good.with_suffix(".lrc").exists())
        state = T.STATE_FILE.read_text(encoding="utf-8")
        self.assertIn("ffff.mp3\ttoo-short", state)
        self.assertIn("gggg.mp3\terror", state)

    def test_instrumentals_are_skipped_without_audio_work(self):
        self.song("Phonk Drift (slowed)")
        T.SECOND_STATE.write_text("id\tstatus\ttime\niiii\tinstrumental\t1\n", encoding="utf-8")
        self.song("iiii")
        self.go()
        self.assertEqual(self.engine.calls, [])

    def test_undo_removes_only_unchanged_transcriptions(self):
        a, b = self.song("jjjj"), self.song("kkkk")
        self.go()
        b.with_suffix(".lrc").write_text("fixed by a person\n", encoding="utf-8")
        self.assertEqual(self.go("--undo"), 0)
        self.assertFalse(a.with_suffix(".lrc").exists())
        self.assertEqual(b.with_suffix(".lrc").read_text(encoding="utf-8"), "fixed by a person\n")

    def test_dry_run_writes_nothing(self):
        p = self.song("llll")
        self.go("--dry-run")
        self.assertFalse(p.with_suffix(".lrc").exists())
        self.assertFalse(T.STATE_FILE.exists())

    def test_a_live_lock_blocks_a_second_run(self):
        self.song("nnnn")
        T.LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
        self.go()
        self.assertEqual(self.engine.calls, [])
        T.LOCK_FILE.unlink()
        self.go()
        self.assertEqual(len(self.engine.calls), 1)
        self.assertFalse(T.LOCK_FILE.exists())

    def test_busy_server_waits(self):
        self.song("mmmm")
        eng = FakeEngine()
        T.main(["--music-dir", str(self.lib)], engine=eng, settings=self.settings, loader=self.loader,
               busy=lambda: True, now=datetime(2026, 12, 9, 14, 0))
        self.assertEqual(eng.calls, [])


if __name__ == "__main__":
    unittest.main()
