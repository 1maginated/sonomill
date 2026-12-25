r"""Roadmap 55 step 3 (25 Dec 2026): are two files the same recording (sonomill/audio/same_recording.py)? Made-up sound, no ffmpeg.
    python -m unittest tests.test_same_recording -v
"""
import sys
import unittest
import unittest.mock
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonomill.audio import same_recording as R  # noqa: E402

SR = R.SR


def tune(seed, seconds=40, base=110.0):
    """Notes that change every quarter second, with overtones, a beat and a little noise."""
    r = np.random.default_rng(seed)
    out, n = [], SR // 4
    t = np.arange(n) / SR
    for _ in range(seconds * 4):
        f = base * 2 ** (r.integers(0, 24) / 12)
        x = sum(np.sin(2 * np.pi * f * k * t + r.uniform(0, 6)) / k for k in range(1, 9) if f * k < 3800)
        out.append((x * np.exp(-3 * t) + 0.1 * r.standard_normal(n)) * 0.2)
    return np.concatenate(out).astype(np.float32)


BACKING, VOICE = tune(1), tune(2, base=300.0)
SONG = np.stack([BACKING + VOICE, BACKING * 0.8 + VOICE])


def codec(x, seed=5, level=0.12):
    """What a lossy copy does: the same curve with noise on it that follows the loudness."""
    noise = np.random.default_rng(seed).standard_normal(x.shape)
    ones = np.ones(400) / 400
    loud = np.stack([np.sqrt(np.convolve(c.astype(float) ** 2, ones, "same")) for c in x])
    noise = np.stack([np.convolve(c, np.ones(4) / 4, "same") for c in noise]) * 2
    return (x + level * loud * noise).astype(np.float32)


def ask(old, new=SONG):
    return R.compare(0, 1, read=lambda i: (old, new)[i])


class Compare(unittest.TestCase):
    def is_(self, verdict, old, new=SONG):
        got = ask(old, new)
        self.assertEqual(got["verdict"], verdict, got)
        return got

    def test_a_lossy_copy_is_the_same(self):
        self.is_("same", codec(SONG))

    def test_louder_later_upside_down_and_other_bass_are_the_same(self):
        self.is_("same", codec(SONG) * 0.3)
        self.is_("same", -codec(SONG))
        self.is_("same", codec(np.pad(SONG, ((0, 0), (9037, 0)))))
        self.is_("same", codec(SONG[:, 5003:]))
        more_bass = np.stack([np.convolve(c, np.ones(4) / 4)[: SONG.shape[1]] for c in SONG]) + SONG * 0.7
        self.is_("same", codec(more_bass))

    def test_another_song_is_different(self):
        other = np.stack([tune(7), tune(7)])
        self.is_("different", other)

    def test_no_singer_is_not_the_same(self):
        got = ask(codec(np.stack([BACKING, BACKING * 0.8])))
        self.assertIn(got["verdict"], ("unsure", "different"))

    def test_one_missing_word_is_unsure_and_says_where(self):
        clean = SONG.copy()
        clean[:, 20 * SR: 20 * SR + SR // 2] = np.stack([BACKING, BACKING * 0.8])[:, 20 * SR: 20 * SR + SR // 2]
        got = self.is_("unsure", codec(clean))
        self.assertAlmostEqual(got["at"], 20, delta=1)
        self.assertIn("0:20", got["why"])

    def test_a_part_cut_out_is_different(self):
        self.is_("different", codec(np.delete(SONG, slice(18 * SR, 20 * SR), axis=1)))

    def test_a_little_faster_is_not_the_same(self):
        n = SONG.shape[1]
        at = np.arange(int(n / 1.01)) * 1.01
        self.assertNotEqual(ask(np.stack([np.interp(at, np.arange(n), c) for c in SONG]).astype(np.float32))["verdict"], "same")

    def test_an_end_that_is_missing_is_not_the_same(self):
        self.assertNotEqual(ask(codec(SONG), SONG[:, : -3 * SR])["verdict"], "same")

    def test_channels_that_cancel_out_are_looked_at_one_by_one(self):
        wide = np.stack([BACKING + 0.02 * VOICE, -BACKING + 0.02 * VOICE])
        self.is_("same", codec(wide), wide)

    def test_a_very_long_file_is_left_for_the_person(self):
        with unittest.mock.patch.object(R, "MAX_SECONDS", 30):
            self.assertIn("aren't compared", self.is_("unsure", codec(SONG))["why"])

    def test_silence_and_unreadable_files_are_unsure(self):
        self.is_("unsure", np.zeros_like(SONG))

        def broken(_i):
            raise R.Unreadable("no")
        self.assertEqual(R.compare(0, 1, read=broken)["verdict"], "unsure")
        self.assertEqual(ask(SONG[:, :100])["verdict"], "unsure")


class RealQuality(unittest.TestCase):
    RATE = 44100

    def noise(self, top=None, slope=False):
        x = np.random.default_rng(3).standard_normal(self.RATE * 20)
        f = np.fft.rfftfreq(len(x), 1 / self.RATE)
        s = np.fft.rfft(x)
        if slope:
            s *= 1 / (1 + (f / 4000.0) ** 2)
        if top:
            s[f > top] *= 1e-5
        return (np.fft.irfft(s) * 0.05).astype(np.float32)[None]

    def look(self, x, lossless=True):
        return R.real_quality("x", lossless, 200, read=lambda *a, **k: x)

    def test_a_full_range_file_passes(self):
        self.assertEqual(self.look(self.noise())["doubt"], "")
        self.assertEqual(self.look(self.noise(slope=True))["doubt"], "")

    def test_a_cliff_is_a_doubt(self):
        got = self.look(self.noise(top=16000))
        self.assertAlmostEqual(got["cut_hz"], 16000, delta=400)
        self.assertIn("16 kHz", got["doubt"])
        self.assertTrue(self.look(self.noise(top=16000), lossless=False)["doubt"])

    def test_a_big_mp3_may_stop_at_20_khz_but_a_flac_may_not(self):
        self.assertEqual(self.look(self.noise(top=20000), lossless=False)["doubt"], "")
        self.assertTrue(self.look(self.noise(top=20000))["doubt"])


if __name__ == "__main__":
    unittest.main()
