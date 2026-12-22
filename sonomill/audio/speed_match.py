#!/usr/bin/env python3
r"""speed-match.py - measure how much faster or slower an edit plays than its original (LST-04 / LST-05 phase A, 20 Nov 2026).

Why: uploaders' words ("slowed", "super slowed", "ultra slowed", "sped up", "nightcore") do not say how much the speed changed,
so tempo tiers are MEASURED against the original instead of read from the title. This measures one pair; speed-tiers.py runs
it over the library. Fully local: two audio files in, a number out. Nothing is sent anywhere and no file is changed.

Method:
  * both files are decoded to mono 22,050 Hz by ffmpeg and turned into a log-frequency spectrogram (24 bins per octave,
    55 Hz to 7 kHz, frames of about 93 ms), each frame normalised.
  * a typical slowed / sped-up / nightcore edit is a RESAMPLE by factor r: time runs 1/r as long and every pitch moves by
    log2(r) octaves. For each candidate r the edit's spectrogram is stretched in time by r and shifted in frequency by
    -log2(r) octaves, then compared with the original at every time offset (the edit may be a cut or a loop of the song).
    Score = the best mean cosine similarity over at least --min-overlap seconds.
  * two more modes are tried with the same machinery: TEMPO (time stretched, pitch kept, e.g. a time-stretch "slowed")
    and PITCH (pitch moved, speed kept). The best mode and r win.
  * a coarse grid (0.02 steps) is refined to 0.0025 around the best value.
The factor r is the edit's playback speed relative to the original: 0.80 = the edit plays at 80 % speed (slowed),
1.25 = 125 % (sped up / nightcore). With a perfect resample the edit's length is the original's length divided by r.

  python -m sonomill.audio.speed_match EDIT ORIGINAL              print the result
  python -m sonomill.audio.speed_match EDIT ORIGINAL --json       one JSON line (for scripts and songid.py)
  python -m sonomill.audio.speed_match --selftest ORIGINAL        make resampled / time-stretched copies with ffmpeg in a temp folder and
                                                   check the measured factors (nothing is written next to ORIGINAL)
Exit code 0 when a match is found (score at least --min-score 0.45 and margin at least --min-margin 0.10), 1 when not, 2 on an error.
Calibration (20 Nov 2026): 4 synthetic edits of a real song measured exactly (0.80 + reverb, 0.87, 1.25, tempo-only 0.85),
scores 0.78-0.92, margins 0.56-0.64; a real slowed remix measured 0.900 (length ratio 0.8985), score 0.78, margin 0.45;
two unrelated pairs scored 0.33 and 0.38 with margins 0.02 and 0.01.

Tier names are NOT decided here: songid.py holds the tier bands. TIER_HINT below is only a readable hint.
"""
import argparse, json, math, os, shutil, subprocess, sys, tempfile
import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

SR, NFFT, HOP = 22050, 4096, 2048
BPO, FMIN, OCTAVES = 24, 55.0, 7
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)     # 0 off Windows
TIER_HINT = [(0.0, 0.75, "slowed, very strong"), (0.75, 0.84, "slowed, strong"), (0.84, 0.93, "slowed"), (0.93, 0.985, "slightly slowed"),
             (0.985, 1.015, "same speed"), (1.015, 1.10, "slightly sped up"), (1.10, 1.22, "sped up"), (1.22, 9.0, "sped up, strong (nightcore range)")]


def decode(path, max_seconds=None):
    cmd = [FFMPEG, "-hide_banner", "-nostats", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(SR)]
    if max_seconds:
        cmd += ["-t", str(max_seconds)]
    cmd += ["-f", "f32le", "-"]
    p = subprocess.run(cmd, capture_output=True, timeout=600, creationflags=NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg could not read %s: %s" % (path, p.stderr.decode("utf-8", "replace")[:200]))
    return np.frombuffer(p.stdout, dtype=np.float32)


_FB = None


def filterbank():
    """Triangular filters from FFT bins to log-spaced bins (BPO per octave)."""
    global _FB
    if _FB is not None:
        return _FB
    nb = BPO * OCTAVES
    centers = FMIN * 2.0 ** (np.arange(-1, nb + 1) / BPO)
    freqs = np.fft.rfftfreq(NFFT, 1.0 / SR)
    fb = np.zeros((nb, len(freqs)), dtype=np.float32)
    for b in range(nb):
        lo, c, hi = centers[b], centers[b + 1], centers[b + 2]
        up = (freqs - lo) / (c - lo)
        down = (hi - freqs) / (hi - c)
        fb[b] = np.clip(np.minimum(up, down), 0, None)
        if fb[b].sum() == 0:
            fb[b, np.argmin(np.abs(freqs - c))] = 1.0
    _FB = fb
    return fb


def logspec(x):
    n = 1 + max(0, (len(x) - NFFT) // HOP)
    if n < 8:
        raise RuntimeError("audio too short")
    idx = np.arange(NFFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(NFFT).astype(np.float32)
    mag = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)
    S = np.log1p(100.0 * (mag @ filterbank().T))          # frames x bins
    S -= S.mean(axis=1, keepdims=True)                       # remove loudness per frame
    return S


def warp(S, r, mode):
    """Bring an edit's spectrogram back to the original's speed and pitch for a candidate factor r."""
    from scipy.ndimage import map_coordinates
    n, nb = S.shape
    t_scale = r if mode in ("resample", "tempo") else 1.0
    f_shift = -math.log2(r) * BPO if mode in ("resample", "pitch") else 0.0
    n_out = max(8, int(round(n * t_scale)))
    t = np.arange(n_out) / t_scale
    f = np.arange(nb) - f_shift
    tt, ff = np.meshgrid(t, f, indexing="ij")
    return map_coordinates(S, [tt, ff], order=1, mode="constant", cval=0.0)


def best_offset_score(A, B, min_frames):
    """Best mean cosine similarity of aligned frames over all time offsets with at least min_frames of overlap."""
    An = A / (np.linalg.norm(A, axis=1, keepdims=True) + 1e-9)
    Bn = B / (np.linalg.norm(B, axis=1, keepdims=True) + 1e-9)
    M = An @ Bn.T                                            # na x nb frame similarities
    na, nb = M.shape
    i, j = np.indices(M.shape)
    d = (j - i).ravel() + (na - 1)                           # diagonal index = offset
    sums = np.bincount(d, weights=M.ravel(), minlength=na + nb - 1)
    counts = np.bincount(d, minlength=na + nb - 1)
    ok = counts >= min_frames
    if not ok.any():
        ok = counts >= max(4, min(na, nb) // 2)
    mean = np.where(ok, sums / np.maximum(counts, 1), -1.0)
    k = int(np.argmax(mean))
    return float(mean[k]), k - (na - 1)


def measure(edit, orig, lo=0.70, hi=1.40, min_overlap=20.0, max_seconds=None, modes=("resample", "tempo", "pitch")):
    xe, xo = decode(edit, max_seconds), decode(orig, max_seconds)
    E, O = logspec(xe), logspec(xo)
    sec = HOP / SR
    min_frames = max(8, int(min_overlap / sec))
    min_frames = min(min_frames, int(0.6 * min(len(O), int(len(E) * lo))))
    results = {}
    for mode in modes:
        grid = np.arange(lo, hi + 1e-9, 0.02)
        scored = [(best_offset_score(warp(E, r, mode), O, min_frames)[0], r) for r in grid]
        s0, r0 = max(scored)
        fine = np.arange(max(lo, r0 - 0.02), min(hi, r0 + 0.02) + 1e-9, 0.0025)
        s1, r1 = max((best_offset_score(warp(E, r, mode), O, min_frames)[0], r) for r in fine)
        others = [s for s, r in scored if abs(r - r0) > 0.06]
        results[mode] = {"factor": round(float(r1), 4), "score": round(s1, 4),
                         "next_best_elsewhere": round(max(others), 4) if others else None,
                         "margin": round(s1 - max(others), 4) if others else None}
    same = best_offset_score(E, O, min_frames)[0]            # no change at all: the baseline any real match must beat
    mode = max(results, key=lambda m: results[m]["score"])
    best = dict(results[mode])
    best["mode"] = mode
    if mode == "pitch":
        best["factor_note"] = "speed unchanged; pitch moved by %.2f semitones" % (12 * math.log2(best["factor"]))
    best["unchanged_score"] = round(same, 4)
    best["all_modes"] = results
    le, lo_ = len(xe) / SR, len(xo) / SR
    best["length_ratio"] = round(lo_ / le, 4) if le else None    # original length / edit length (equals r for a full-length resample)
    best["tier_hint"] = next(name for a, b, name in TIER_HINT if a <= best["factor"] < b) if mode != "pitch" else "pitch only"
    return best


def selftest(orig, keep=False):
    tmp = tempfile.mkdtemp(prefix="speed-match-selftest-")
    cases = [("resample 0.80 + reverb", "asetrate=%d,aresample=%d,aecho=0.8:0.7:60|120:0.35|0.25" % (int(SR * 2 * 0.80), SR * 2), 0.80, "resample"),
             ("resample 0.87", "asetrate=%d,aresample=%d" % (int(SR * 2 * 0.87), SR * 2), 0.87, "resample"),
             ("resample 1.25 (nightcore)", "asetrate=%d,aresample=%d" % (int(SR * 2 * 1.25), SR * 2), 1.25, "resample"),
             ("tempo 0.85, pitch kept", "atempo=0.85", 0.85, "tempo")]
    ok_all = True
    try:
        src = os.path.join(tmp, "orig.wav")
        subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", orig, "-vn", "-ac", "1", "-ar", str(SR * 2), "-t", "150", src],
                       check=True, creationflags=NO_WINDOW)
        for name, af, want, want_mode in cases:
            dst = os.path.join(tmp, "edit.wav")
            subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-af", af, dst],
                           check=True, creationflags=NO_WINDOW)
            m = measure(dst, src)
            good = abs(m["factor"] - want) <= 0.01 and m["mode"] == want_mode
            ok_all &= good
            print("%-28s want %.3f %-8s got %.4f %-8s score %.3f (unchanged %.3f, margin %s)  %s" % (
                name, want, want_mode, m["factor"], m["mode"], m["score"], m["unchanged_score"], m["margin"], "PASS" if good else "FAIL"))
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST " + ("PASS" if ok_all else "FAIL"))
    return 0 if ok_all else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit", nargs="?")
    ap.add_argument("original", nargs="?")
    ap.add_argument("--selftest", metavar="AUDIO")
    ap.add_argument("--lo", type=float, default=0.70)
    ap.add_argument("--hi", type=float, default=1.40)
    ap.add_argument("--min-overlap", type=float, default=20.0, help="seconds of overlap a match needs (default 20)")
    ap.add_argument("--max-seconds", type=float, default=None, help="read only the first N seconds of each file")
    ap.add_argument("--min-score", type=float, default=0.45, help="below this best score the files are called unrelated")
    ap.add_argument("--min-margin", type=float, default=0.10, help="the best speed must beat every speed 0.06 or more away by this much")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest(a.selftest)
    if not (a.edit and a.original):
        ap.print_usage()
        return 2
    try:
        m = measure(a.edit, a.original, a.lo, a.hi, a.min_overlap, a.max_seconds)
    except Exception as e:
        print(json.dumps({"error": str(e)[:200]}) if a.json else "error: %s" % e)
        return 2
    # calibrated 20 Nov 2026: true matches scored 0.78-0.92 with margins 0.45-0.64; unrelated pairs 0.33-0.38 with margins 0.01-0.02
    m["match"] = m["score"] >= a.min_score and (m["margin"] or 0) >= a.min_margin
    if a.json:
        print(json.dumps(m, ensure_ascii=False))
    else:
        print("factor %.4f (%s), mode %s, score %.3f vs %.3f unchanged, margin %s, length ratio %s -> %s" % (
            m["factor"], m["tier_hint"], m["mode"], m["score"], m["unchanged_score"], m["margin"], m["length_ratio"],
            "MATCH" if m["match"] else "no clear match"))
    return 0 if m["match"] else 1


if __name__ == "__main__":
    sys.exit(main())
