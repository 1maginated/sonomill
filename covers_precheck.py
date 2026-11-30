"""covers_precheck.py (30 Oct 2026, v6 test): pre-generation and post-generation checks for the square-cover job. TEST MODULE: nothing live imports it.
Why: the 30 Oct skip analysis (covers-skip-lessons.md) found that the faults come from the picture handed to the model, not from compose():
  - trim_bars() stops at a 1 px dark/light edge line, so grey (lum 64) 224 px pillars round square art stay in (5 skips, one picture type);
  - a watermark inside a bar (the Instagram tag on eZZR2YQoVyg) makes that bar 'not flat', so only the other side was trimmed;
  - a dark margin that holds picture content (AFQk6QioZs8, puzzle pieces) was trimmed on one side only.
trim_bars_v5() fixes those three; strip_metrics()/badness() are the post-generation gate (best of up to 3 seeds, never reject outright).
"""
import numpy as np
from PIL import Image

BAR_MEAN, BAR_STD, MARGIN, MIN_KEEP = 22, 9, 2, 0.5      # as covers_common.py
EDGE_LINES = 3          # outer lines that may be a 1-3 px border of another colour
FLAT_DEV, FLAT_FRAC = 6.0, 0.90     # a bar line: >= 90% of its pixels within 6 grey levels of its median (a watermark may break the rest)
FLAT_SAME, FLAT_MIN = 6.0, 8
FLAT_STEP, FLAT_ROWS = 12.0, 0.85   # hard edge between bar and picture (as covers_common.py)
SOFT_PAIR_TOL = 24      # a dark-only (no hard edge) trim counts only when the opposite side is trimmed about as much


def _flat_side(a):
    """a: (lines, length, 3) lines from the outer edge inwards. Returns (n_hard, n_flat): bar lines ending in a hard step, and flat lines with or without one."""
    L = a.shape[0]
    if L <= EDGE_LINES + FLAT_MIN: return 0, 0
    med = np.median(a, axis=1)                                           # (L, 3)
    flat = (np.abs(a - med[:, None, :]).max(2) <= FLAT_DEV).mean(1) >= FLAT_FRAC
    ref = med[EDGE_LINES]; n = EDGE_LINES
    while n < L and flat[n] and np.abs(med[n] - ref).max() < FLAT_SAME: n += 1
    if n < FLAT_MIN or n >= L: return 0, 0
    d = np.abs(a[n] - a[n - 1]).max(1)
    hard = d.mean() >= FLAT_STEP and (d >= 6).mean() >= FLAT_ROWS
    return (n if hard else 0), n


def _dark_side(g_mean, g_std):
    """leading dark flat lines, allowing up to EDGE_LINES odd outer lines (a 1 px border)."""
    ok = (g_mean < BAR_MEAN) & (g_std < BAR_STD)
    s = 0
    while s < EDGE_LINES and s < len(ok) and not ok[s]: s += 1
    n = s
    while n < len(ok) and ok[n]: n += 1
    return 0 if n == s else n


def bar_widths(im):
    """returns dict side -> (hard, flat, dark) for top, bottom, left, right."""
    a = np.asarray(im.convert("RGB")).astype(np.float32); g = a.mean(2)
    at = a.transpose(1, 0, 2)
    views = {"top": (a, g.mean(1), g.std(1)), "bottom": (a[::-1], g.mean(1)[::-1], g.std(1)[::-1]),
             "left": (at, g.mean(0), g.std(0)), "right": (at[::-1], g.mean(0)[::-1], g.std(0)[::-1])}
    out = {}
    for k, (arr, m, s) in views.items():
        hard, flat = _flat_side(arr); out[k] = (hard, flat, _dark_side(m, s))
    return out


def trim_bars_v5(im):
    """same return as covers_common.trim_bars(): (box, info)."""
    w, h = im.size; bw = bar_widths(im); n = {}
    for ax, (p, q) in (("v", ("top", "bottom")), ("h", ("left", "right"))):
        hp, fp, dp = bw[p]; hq, fq, dq = bw[q]
        if hp or hq:
            # pillar/letterbox pair with a hard edge on at least one side: the other side is flat for about the same width
            tp = max(hp, dp); tq = max(hq, dq)                # a dark-only trim on the other side stays, as in the live trim_bars()
            if hp and not hq and abs(fq - hp) <= 4: tq = max(tq, fq)
            if hq and not hp and abs(fp - hq) <= 4: tp = max(tp, fp)
            if hp and not tq: tq = 0
        else:
            tp, tq = dp, dq                                   # dark-only: as the live trim_bars() (a first try at dropping one-sided dark trims changed 36 approved covers, so it was removed)
        n[p], n[q] = tp, tq
    t, b, l, r = [(n[k] + MARGIN if n[k] >= 3 else 0) for k in ("top", "bottom", "left", "right")]
    if h - t - b < MIN_KEEP * h: t = b = 0
    if w - l - r < MIN_KEEP * w: l = r = 0
    return (l, t, w - r, h - b), {"top": t, "bottom": b, "left": l, "right": r}


# ---- post-generation metrics (wide frame: the strips are the top and bottom bands) ---------------------------
def _lap_var(a):
    g = a.mean(2); l = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(l.var())


def strip_metrics(final_w, thw):
    """final_w: PIL image in the 'wide' frame (S x S), thw: height of the real picture. Returns a dict of numbers; None where there is no strip pair."""
    a = np.asarray(final_w.convert("RGB")).astype(np.float32); S = a.shape[0]
    y0 = (S - thw) // 2; yb = y0 + thw; m = {}
    if y0 < 16 or S - yb < 16: return m
    top, bot, mid = a[:y0], a[yb:], a[y0:yb]
    tl, bl = _lap_var(top), _lap_var(bot)
    m["lap_ratio"] = max(tl, 1.0) / max(bl, 1.0)
    m["tb_color_dist"] = float(np.abs(top.mean((0, 1)) - bot.mean((0, 1))).mean())
    m["std_ratio"] = max(float(top.std()), 0.5) / max(float(bot.std()), 0.5)
    band = min(48, thw // 4)
    ref = max(_lap_var(mid[:band]), _lap_var(mid[-band:]), 1.0)          # edge bands of the real picture
    m["blur_top"] = tl / ref; m["blur_bot"] = bl / ref
    # edge-row luminance of the real picture next to each strip against the strip's mean: a strip far darker/lighter than its neighbour row
    m["jump_top"] = float(abs(top[-8:].mean() - mid[:2].mean())); m["jump_bot"] = float(abs(bot[:8].mean() - mid[-2:].mean()))
    # black block: share of strip pixels that are near black although the real edge row is not
    def blk(strip, edge):
        if edge.mean() < 40: return 0.0
        return float((strip.max(2) < 6).mean())
    m["black_top"] = blk(top, mid[:2]); m["black_bot"] = blk(bot, mid[-2:])
    return m


def badness(m, th):
    """0 = fine; the sum of how far each metric is beyond its threshold (th: dict name -> limit). Used to pick the best of several seeds."""
    if not m: return 0.0
    s = 0.0
    for k, lim in th.items():
        v = m.get(k)
        if v is None: continue
        if k in ("lap_ratio", "std_ratio"): v = max(v, 1.0 / max(v, 1e-3))
        if k in ("blur_top", "blur_bot"):      # low is bad
            s += max(0.0, (lim - v) / max(lim, 1e-3)); continue
        s += max(0.0, (v - lim) / max(lim, 1e-3))
    return s
