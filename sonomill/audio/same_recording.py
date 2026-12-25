r"""same_recording.py - are two files the same recording, and is a "better" file really better? (roadmap 55 step 3, 25 Dec 2026)

"Better copies by themselves" (sonomill/ops/better_night.py) swaps a song without anybody listening first, so matching title,
artist and length isn't enough: a radio edit, a clean version, an instrumental or a new take can pass all three. This
compares the sound itself. Two files, both only read; nothing is sent anywhere.

compare(old, new) -> {"verdict": "same" | "different" | "unsure", "why": a sentence, "at": seconds or None, "match": 0 to 1}

How: both files become 8 kHz sound with the bass turned down (so voices count). The old one is laid over the new one 8 seconds
at a time and the best place is found to a fraction of a sample. One filter for the whole song evens out another
mastering's bass and treble. Then every quarter second is compared as a waveform: a copy of the same recording gives nearly
the same curve, however it was compressed, and anything played, sung or cut differently doesn't.
  same       every part lies at one offset, and no half second anywhere stands out
  different  most of the song doesn't match, or the two drift apart (a part cut out or added, another speed)
  unsure     everything else: heavy reverb, a missing word, another mix. The person listens and decides.

Measured on 25 Dec 2026 with 22 pieces of music from free games and MIDI files, 480 made-up versions (docs/designs/quality-upgrades-55.md has
the table). Chromaprint fingerprints were tried too and rate a version with half a second of the singer gone as high as a
plain copy, so they can't decide this.

real_quality(path) -> {"cut_hz", "drop_db", "doubt"}: a compressed file turned into FLAC, or into a bigger MP3, keeps the cliff its
first compression left in the high tones. Such a file is left for the person. It can't see every fake: a source with little
in the high tones, or a compression without a cut-off, looks clean.

  python -m sonomill.audio.same_recording OLD NEW     print both answers
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys

import numpy as np

SR = 8000
CHUNK = 8 * SR                  # the old file is laid over the new one this much at a time
WIN = SR // 4                   # compared a quarter second at a time, moving by half of that
REACH = 5 * SR                  # how far apart two copies may start
MAX_SECONDS = 1200              # longer files are mixes; nobody waits for those
HOLDS = 0.6                     # a chunk with less than this has no sure place in the new file
QUIET = 1e-3                    # 30 dB under the usual loudness: too quiet to say anything
EQ_N = 256
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SAME_MIDDLE = 0.90              # half of the song is at least this alike
SAME_LOW = 0.85                 # and so is all but 5 % of it
SAME_WORST = 0.85               # and no two neighbouring quarter seconds are both under this
SAME_OFFSET_MS = 3.0            # and the offset stays put
CUT_MS = 20.0                   # an offset that moves more than this: something was cut out or put in

CLIFF_DB = 30.0                 # a drop this steep within about 1 kHz is a compression's cut-off, not a recording's own end
TOP_HZ = 20400                  # a cut-off up to here in a lossless file is a doubt
TOP_LOSSY_HZ = 18500            # in a bigger lossy file, only one below what 192 kbps and up keep


class Unreadable(ValueError):
    pass


def _ffmpeg():
    from sonomill.audio import replaygain_scan as rg
    return shutil.which(str(rg.FFMPEG)) or str(rg.FFMPEG)


def decode(path, rate=SR, channels=2, start=0, seconds=MAX_SECONDS):
    """The file's sound as float32, one row per channel. Raises Unreadable."""
    cmd = [_ffmpeg(), "-nostdin", "-hide_banner", "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", str(path),
           "-map", "0:a:0", "-ac", str(channels), "-ar", str(rate), "-f", "f32le", "-"]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=600, creationflags=NO_WIN)
    except (OSError, subprocess.SubprocessError) as e:
        raise Unreadable("ffmpeg couldn't read the file (%s)" % type(e).__name__)
    x = np.frombuffer(p.stdout[: len(p.stdout) // (4 * channels) * (4 * channels)], dtype=np.float32)
    if p.returncode != 0 or not len(x):
        raise Unreadable("ffmpeg couldn't read the file")
    return x.reshape(-1, channels).T


def _less_bass(x):
    out = np.zeros_like(x)
    out[:, 1:] = x[:, 1:] - 0.9 * x[:, :-1]
    return out


def _find(hay, needle):
    """(place, likeness -1 to 1) where needle fits best in hay; both are (channels, samples)."""
    n = 1 << int(np.ceil(np.log2(hay.shape[1] + needle.shape[1])))
    m = needle.shape[1]
    c = np.fft.irfft(np.fft.rfft(hay, n) * np.conj(np.fft.rfft(needle, n)), n)[:, : hay.shape[1] - m + 1].sum(0)
    power = np.concatenate([[0.0], np.cumsum((hay.astype(np.float64) ** 2).sum(0))])
    here = np.maximum(power[m:] - power[:-m], 1e-9)
    c = c / np.sqrt(here * max(float((needle.astype(np.float64) ** 2).sum()), 1e-9))
    i = int(np.argmax(np.abs(c)))
    return i, float(c[i])


def _nudge(x, part):
    """x moved by a part of a sample."""
    f = np.fft.rfftfreq(x.shape[1])
    return np.fft.irfft(np.fft.rfft(x) * np.exp(2j * np.pi * f * part), x.shape[1])


def _lay_over(old, new):
    """[(start, old's chunk, new's sound at the same place, offset in samples, likeness)] for every chunk that isn't silent."""
    wide = np.pad(new, ((0, 0), (REACH, REACH + CHUNK)))
    out, last = [], None
    for s in range(0, old.shape[1] - CHUNK // 2, CHUNK):
        q = old[:, s:s + CHUNK]
        m = q.shape[1]
        if float(np.sqrt((q ** 2).mean())) < 1e-4:
            continue
        off = like = None
        if last is not None:                                    # nearly always where the chunk before it was
            lo = max(0, s + REACH + last - 80)
            hay = wide[:, lo: lo + m + 160]
            if hay.shape[1] >= m:
                i, like = _find(hay, q)
                off = lo + i - s - REACH if abs(like) > HOLDS else None
        if off is None:
            hay = wide[:, s: s + 2 * REACH + m]
            if hay.shape[1] < m:
                break                                           # the new file ended long ago
            i, like = _find(hay, q)
            off = i - REACH
        at = s + REACH + off
        near = [float((q * wide[:, at + d: at + d + m]).sum()) if at + d >= 0 and at + d + m <= wide.shape[1] else 0.0 for d in (-1, 0, 1)]
        bend = near[0] - 2 * near[1] + near[2]
        part = float(np.clip(0.5 * (near[0] - near[2]) / bend, -0.5, 0.5)) if bend else 0.0
        if abs(like) > HOLDS:
            last = off
        out.append((s, q, _nudge(wide[:, at: at + m], part), off + part, like))
    return out


def _even_out(parts):
    """The new sound through one filter for the whole song that brings its bass and treble to the old one's."""
    w = np.hanning(EQ_N)
    up, down = np.zeros(EQ_N // 2 + 1, complex), np.full(EQ_N // 2 + 1, 1e-12)
    for _s, q, g, _off, like in parts:
        if abs(like) <= HOLDS:
            continue
        at = np.arange(EQ_N)[None] + (EQ_N // 2) * np.arange((q.shape[1] - EQ_N) // (EQ_N // 2))[:, None]
        for qc, gc in zip(q, g):
            a, b = np.fft.rfft(gc[at] * w), np.fft.rfft(qc[at] * w)
            up += (np.conj(a) * b).sum(0)
            down += (np.abs(a) ** 2).sum(0)
    if not up.any():
        return [g for _s, _q, g, _o, _l in parts]
    h = np.fft.fftshift(np.fft.irfft(up / down, EQ_N)) * w
    n = EQ_N // 2
    return [np.stack([_convolve(gc, h)[n: n + len(gc)] for gc in g]) for _s, _q, g, _o, _l in parts]


def _convolve(x, h):
    n = 1 << int(np.ceil(np.log2(len(x) + len(h))))
    return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(h, n), n)[: len(x) + len(h) - 1]


def _sums(x):
    """The sum over every window (channels together)."""
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64).sum(0))])
    at = np.arange(0, x.shape[1] - WIN + 1, WIN // 2)
    return c[at + WIN] - c[at]


def measure(old, new):
    """{"held", "offset_ms", "middle", "low", "worst", "at"} of two sounds from decode(), or None when the old one is silent."""
    parts = _lay_over(_less_bass(old), _less_bass(new))
    if not parts:
        return None
    r, loud, when = [], [], []
    for (s, q, _g, _o, _l), g in zip(parts, _even_out(parts)):
        a, b = _sums(q * q), _sums(g * g)
        r.append(np.abs(_sums(q * g)) / np.sqrt(np.maximum(a, 1e-12) * np.maximum(b, 1e-12)))
        loud.append(np.maximum(a, b))
        when.append(s + np.arange(len(a)) * (WIN // 2))
    r, loud, when = np.concatenate(r), np.concatenate(loud), np.concatenate(when)
    keep = loud > QUIET * np.median(loud)
    r, when = np.minimum(r[keep], 1.0), when[keep]
    held = np.array([abs(p[4]) > HOLDS for p in parts])
    offs = np.array([p[3] for p in parts])[held]
    two = np.maximum(r[:-1], r[1:]) if len(r) > 1 else r            # both quarter seconds of a pair have to be off
    i = int(np.argmin(two))
    return {"held": float(held.mean()), "offset_ms": float(np.ptp(offs)) * 1000.0 / SR if len(offs) else None,
            "middle": float(np.median(r)), "low": float(np.percentile(r, 5)), "worst": float(two[i]), "at": float(when[i]) / SR}


def clock(seconds):
    return "%d:%02d" % (int(seconds) // 60, int(seconds) % 60)


def judge(m):
    """The verdict for what measure() found."""
    if m is None:
        return {"verdict": "unsure", "why": "The song is silent.", "at": None, "match": 0.0}
    out = {"at": None, "match": round(m["middle"], 3)}
    if m["held"] >= 0.5 and m["offset_ms"] is not None and m["offset_ms"] > CUT_MS:
        return dict(out, verdict="different", why="They don't line up all the way through, so a part may be cut out or added.")
    if m["held"] < 0.5 and m["middle"] < 0.5:
        return dict(out, verdict="different", why="They don't sound like the same recording.")
    if m["held"] == 1.0 and m["offset_ms"] <= SAME_OFFSET_MS and m["middle"] >= SAME_MIDDLE and m["low"] >= SAME_LOW:
        if m["worst"] >= SAME_WORST:
            return dict(out, verdict="same", why="The same recording from start to end.")
        return dict(out, verdict="unsure", at=round(m["at"], 1), why="They differ for a moment at %s, for example a missing word." % clock(m["at"]))
    return dict(out, verdict="unsure", at=round(m["at"], 1), why="They are alike, but not all the way through.")


def compare(old, new, read=decode):
    """See the top. Both channels as one first; when that isn't enough each channel by itself, since some compressed files
    (Opus at low rates) turn one channel's sound around and the two cancel out when added up."""
    try:
        a, b = read(old), read(new)
    except Unreadable:
        return {"verdict": "unsure", "why": "One of the files couldn't be read.", "at": None, "match": 0.0}
    if max(a.shape[1], b.shape[1]) >= MAX_SECONDS * SR:
        return {"verdict": "unsure", "why": "Songs over %d minutes aren't compared." % (MAX_SECONDS // 60), "at": None, "match": 0.0}
    first = judge(measure(a.mean(0, keepdims=True), b.mean(0, keepdims=True)))
    if first["verdict"] == "same" or a.shape[0] < 2:
        return first
    second = judge(measure(a, b))
    rank = {"same": 2, "unsure": 1, "different": 0}
    return second if (rank[second["verdict"]], second["match"]) > (rank[first["verdict"]], first["match"]) else first


def cliff(x, rate=44100):
    """(drop in dB, Hz) of the steepest fall between 13 kHz and 20.5 kHz in the louder half of the sound."""
    n = 2048
    m = len(x) // n
    if m < 20:
        return 0.0, 0
    p = np.abs(np.fft.rfft(x[: m * n].reshape(m, n) * np.hanning(n), axis=1)) ** 2
    power = p.sum(1)
    p = p[power >= np.median(power)]
    db = 10 * np.log10(np.percentile(p, 90, axis=0) + 1e-13)
    hz, best = rate / n, (0.0, 0)
    for f in range(13000, 20600, 100):
        fall = db[int((f - 900) / hz): int((f - 200) / hz)].mean() - db[int((f + 200) / hz): int((f + 900) / hz)].mean()
        if fall > best[0]:
            best = (float(fall), f)
    return best


def real_quality(path, lossless, seconds=None, read=decode):
    """{"cut_hz", "drop_db", "doubt": a sentence or ""} for a file that says it is the better one."""
    start = max(0, int((seconds or 0) / 2) - 30)
    try:
        drop, hz = cliff(read(path, rate=44100, channels=1, start=start, seconds=60)[0])
    except Unreadable:
        return {"cut_hz": None, "drop_db": 0.0, "doubt": "The better file couldn't be read."}
    out = {"cut_hz": hz if drop >= CLIFF_DB else None, "drop_db": round(drop, 1), "doubt": ""}
    if drop >= CLIFF_DB and hz <= (TOP_HZ if lossless else TOP_LOSSY_HZ):
        out["doubt"] = "Its high tones stop at %.0f kHz, as in a file made from a smaller one, so it may only look better." % (hz / 1000.0)
    return out


def main(argv=None) -> int:
    a = sys.argv[1:] if argv is None else argv
    if len(a) != 2:
        print(__doc__)
        return 2
    from sonomill.ops import library_health as LH
    from sonomill.tags import formats
    print(json.dumps(dict(compare(a[0], a[1]), quality=real_quality(a[1], LH.quality(a[1])["lossless"], formats.length(a[1]))), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
