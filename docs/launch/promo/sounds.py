"""Extra sounds for the Sonomill promo, made in code so nothing is downloaded or paid for.

    python docs/launch/promo/sounds.py OUT_DIR

Adds to the saas-animation skill's free kit (its synth_sfx.py): a tonal click (marimba-like), a soft low drum hit,
a mechanical click, a slide-appear, a low sub hit, a swell, and a pad bed in A minor. All 48 kHz stereo WAV."""
import os
import sys
import wave

import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
rng = np.random.default_rng(7)


def save(folder, name, x, width=14):
    x = np.asarray(x, dtype=np.float64)
    x = x / (np.abs(x).max() + 1e-9) * 0.9
    st = np.stack([x, np.roll(x, width)], 1)
    w = wave.open(os.path.join(folder, name + ".wav"), "wb")
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((st * 32767).astype(np.int16).tobytes()); w.close()


def t_(dur):
    return np.arange(int(dur * SR)) / SR


def env(t, a, d):
    return np.minimum(t / max(a, 1e-4), 1) * np.exp(-t / d)


def bp(x, lo, hi):
    return sosfilt(butter(2, [lo / (SR / 2), hi / (SR / 2)], "band", output="sos"), x)


def lp(x, f):
    return sosfilt(butter(2, f / (SR / 2), "low", output="sos"), x)


def main(folder):
    os.makedirs(folder, exist_ok=True)
    t = t_(0.6)   # tonal click: a struck bar, fundamental plus a quick 4th partial
    save(folder, "Tonal Click", np.sin(2 * np.pi * 880 * t) * env(t, 0.001, 0.09) + 0.35 * np.sin(2 * np.pi * 3520 * t) * env(t, 0.001, 0.015))
    t = t_(0.5)   # soft low drum: a pitched-down sine with a little felt noise
    save(folder, "Soft Drum", np.sin(2 * np.pi * np.cumsum(np.linspace(110, 48, len(t))) / SR) * env(t, 0.002, 0.14)
         + 0.15 * bp(rng.standard_normal(len(t)), 300, 2500) * env(t, 0.001, 0.02))
    t = t_(0.12)  # mechanical click: two clicks a few milliseconds apart
    c = bp(rng.standard_normal(len(t)), 1800, 7000) * env(t, 0.0003, 0.004)
    save(folder, "Mech Click", c + 0.7 * np.roll(c, int(0.028 * SR)))
    t = t_(0.45)  # slide-appear: a short airy rise that ends in a soft tick
    n = bp(rng.standard_normal(len(t)), 2000, 9000) * (t / t[-1]) ** 2 * np.exp(-((t - t[-1]) ** 2) / 0.002)
    tk = np.zeros_like(t); k = int(0.4 * SR); tk[k:] = np.sin(2 * np.pi * 1320 * t[: len(t) - k]) * env(t[: len(t) - k], 0.0005, 0.02)
    save(folder, "Slide Appear", 0.5 * n + tk)
    t = t_(2.2)   # low sub hit for the reveal
    save(folder, "Sub Hit", np.sin(2 * np.pi * np.cumsum(np.linspace(70, 34, len(t))) / SR) * env(t, 0.004, 0.6)
         + 0.2 * lp(rng.standard_normal(len(t)), 400) * env(t, 0.002, 0.05))
    t = t_(3.0)   # swell: filtered noise and a fifth that bloom into the reveal
    u = t / t[-1]
    save(folder, "Swell", (0.5 * bp(rng.standard_normal(len(t)), 600, 5000) + 0.5 * (np.sin(2 * np.pi * 220 * t) + 0.6 * np.sin(2 * np.pi * 330 * t))) * u ** 3)
    t = t_(16.0)  # pad bed in A minor, slow breathing, loops cleanly over 16 s
    lfo = 0.75 + 0.25 * np.sin(2 * np.pi * t / 8.0)
    chord = sum(np.sin(2 * np.pi * f * t + p) for f, p in [(110, 0), (164.81, 1.1), (220, 2.3), (261.63, 0.4), (329.63, 1.7)])
    det = sum(np.sin(2 * np.pi * f * 1.004 * t) for f in (220, 329.63))
    save(folder, "Pad Bed", lp(chord + 0.5 * det, 1400) * lfo, width=40)
    print("Wrote the extra sounds to", folder)


if __name__ == "__main__":
    main(sys.argv[1])
