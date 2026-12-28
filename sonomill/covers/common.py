"""sonomill/covers/common.py, was covers_common.py. Shared helpers for the square-cover (outpainting) job. Read-only: touches no music file.
trim_bars(): find baked-in dark bars (letterbox / pillarbox) around a thumbnail.
shape_class(): sort a trimmed thumbnail by shape (see the report, "Plan: square covers by outpainting").
"""
import numpy as np
from PIL import Image

BAR_MEAN = 22      # a row/column is a bar if its mean grey is below this ...
BAR_STD = 9        # ... and its grey spread is below this
MARGIN = 2         # px trimmed beyond the detected bar edge
MIN_KEEP = 0.5     # never trim away more than half of a dimension


def _scan(profile_mean, profile_std):
    """number of leading bar lines in a profile."""
    n = 0
    for m, s in zip(profile_mean, profile_std):
        if m < BAR_MEAN and s < BAR_STD:
            n += 1
        else:
            break
    return n


def trim_bars(im):
    """returns (box, info): box = (l, t, r, b) of the picture without dark bars."""
    g = np.asarray(im.convert("L")).astype(np.float32)
    h, w = g.shape
    rm, rs = g.mean(1), g.std(1)
    cm, cs = g.mean(0), g.std(0)
    t = _scan(rm, rs); b = _scan(rm[::-1], rs[::-1])
    l = _scan(cm, cs); r = _scan(cm[::-1], cs[::-1])
    ft, fb, fl, fr = flat_trim(im)                 # flat bars of any colour (v4, 24 Oct: grey side bars around square art)
    t, b, l, r = max(t, ft), max(b, fb), max(l, fl), max(r, fr)
    t, b, l, r = [(v + MARGIN if v >= 3 else 0) for v in (t, b, l, r)]
    if h - t - b < MIN_KEEP * h:
        t = b = 0
    if w - l - r < MIN_KEEP * w:
        l = r = 0
    return (l, t, w - r, h - b), {"top": t, "bottom": b, "left": l, "right": r}


# --- a bar with a logo in it (28 Dec 2026) --------------------------------------------------------------------
# A film-wide video has a black bar above and below, and some channels put their logo in the lower one. trim_bars() stops at the
# logo's first row, so the rest of that bar stayed and an AI cover grew the picture from it: a hard black edge across the cover.
LOGO_MARK = 24     # grey levels above the bar's own tone that make a pixel part of a mark
LOGO_WIDE = 0.15   # a logo takes at most this share of the bar's length ...
LOGO_SIDE = 0.35   # ... and lies within this share of one end. A title or a caption is longer or sits in the middle: it stays
LOGO_SLACK = 4     # px: the two bars of a video are this equal
LOGO_BAR = 8       # px: the thinnest bar this looks at


def _logo_side(g, bar):
    """g: grey lines from an outer edge inwards, bar: how thick the plain bar on the opposite edge is. True when this edge has
    the same bar with nothing but a small logo in it, and a picture along most of the bar behind it."""
    h, w = g.shape
    strip, deep = g[:bar - LOGO_SLACK], max(6, h * 3 // 100)
    tone = np.median(strip, axis=1)
    if (tone >= BAR_MEAN).any():
        return False
    mark = strip > tone.max() + LOGO_MARK
    cols = np.flatnonzero(mark.any(0))
    if not len(cols) or cols[-1] - cols[0] + 1 > LOGO_WIDE * w:
        return False
    if cols[-1] >= LOGO_SIDE * w and cols[0] < (1 - LOGO_SIDE) * w:
        return False
    if mark[-3:].any():                                    # it reaches into the picture: a cut would leave half of it
        return False
    behind = g[bar:bar + deep] > tone.max() + 16
    return bool(behind.any(0).mean() >= 0.5)


def trim_logo_bars(im, box):
    """box as trim_bars() found it, without a bar it left because a logo lies in it. Only where the opposite edge has the same
    bar, plain; every doubt keeps the picture as it is."""
    g = np.asarray(im.convert("L")).astype(np.float32)
    l, t, r, b = box
    h, w = g.shape

    def pair(a, first, last):
        """a: the lines across this pair of bars; first, last: px trimmed at either end so far -> px to trim"""
        for bar, other, side in ((first, last, a[::-1]), (last, first, a)):
            if bar - MARGIN >= LOGO_BAR and other < bar - LOGO_SLACK and a.shape[0] - 2 * bar >= MIN_KEEP * a.shape[0] \
                    and _logo_side(side, bar):
                return bar, bar
        return first, last
    t, below = pair(g[:, l:r], t, h - b)
    l, right = pair(g[t:h - below].T, l, w - r)
    return l, t, w - right, h - below


def shape_class(w, h):
    ar = w / h
    if 0.9 <= ar <= 1.1:
        return "square"
    if 1.25 <= ar <= 2.0:
        return "wide"
    return "other"


# --- flat bars of any colour (v4) ---------------------------------------------------------------------------
FLAT_STD = 4.0      # a bar line: spread along the line (per channel) below this
FLAT_SAME = 6.0     # ... and the same colour as the outermost line
FLAT_MIN = 8        # px
FLAT_STEP = 12.0    # hard edge: mean colour step between the last bar line and the first picture line
FLAT_ROWS = 0.85    # ... seen over at least this share of the line


def _flat_side(a):
    """a: (lines, length, 3) float, lines from the outer edge inwards -> number of flat lines that end in a hard step, else 0."""
    m = a.mean(1); s = a.std(1).max(1)
    n = 0
    for i in range(a.shape[0]):
        if s[i] < FLAT_STD and np.abs(m[i] - m[0]).max() < FLAT_SAME:
            n += 1
        else:
            break
    if n < FLAT_MIN or n >= a.shape[0]:
        return 0
    d = np.abs(a[n] - a[n - 1]).max(1)
    return n if (d.mean() >= FLAT_STEP and (d >= 6).mean() >= FLAT_ROWS) else 0


def _flat_len(a):
    """number of flat lines at the outer edge, with or without a hard step."""
    m = a.mean(1); s = a.std(1).max(1)
    n = 0
    for i in range(a.shape[0]):
        if s[i] < FLAT_STD and np.abs(m[i] - m[0]).max() < FLAT_SAME:
            n += 1
        else:
            break
    return n if n >= FLAT_MIN else 0


def flat_trim(im):
    """(top, bottom, left, right) lines of flat bars (any colour, e.g. the grey side bars round square art)."""
    a = np.asarray(im.convert("RGB")).astype(np.float32)
    at = a.transpose(1, 0, 2)
    sides = [a, a[::-1], at, at[::-1]]
    n = [_flat_side(x) for x in sides]
    # pillarbox / letterbox bars come in pairs: if one side has a bar with a hard step and the opposite side is flat for the same
    # width (its edge just happens to have the picture's colour, so no step), trim that side too (v4b, 24 Oct)
    for i, j in ((0, 1), (2, 3)):
        for p, q in ((i, j), (j, i)):
            if n[p] and not n[q]:
                m = _flat_len(sides[q])
                if abs(m - n[p]) <= 4:
                    n[q] = m
    return tuple(n)


