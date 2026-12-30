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


# --- which rule cut a cover's bars -----------------------------------------------------------------------------
# A cover's state keeps the number of the rule it was cut with, because it is measured again later where its picture is.
# 0: before 28 Dec 2026. 1 (28 Dec): a bar with a small logo goes too. 2 (30 Dec): so does one with a wide logo, or with a logo that
# touches the picture; and a dark side of the picture isn't taken for a bar any more.
RULE = 2


def trim_bars(im, rule=RULE):
    """returns (box, info): box = (l, t, r, b) of the picture without dark bars."""
    g = np.asarray(im.convert("L")).astype(np.float32)
    h, w = g.shape
    rm, rs = g.mean(1), g.std(1)
    cm, cs = g.mean(0), g.std(0)
    t = _scan(rm, rs); b = _scan(rm[::-1], rs[::-1])
    l = _scan(cm, cs); r = _scan(cm[::-1], cs[::-1])
    if rule >= 2:
        t, b = _only_bars(g, t, b)
        l, r = _only_bars(g.T, l, r)
    ft, fb, fl, fr = flat_trim(im)                 # flat bars of any colour (v4, 24 Oct: grey side bars around square art)
    t, b, l, r = max(t, ft), max(b, fb), max(l, fl), max(r, fr)
    t, b, l, r = [(v + MARGIN if v >= 3 else 0) for v in (t, b, l, r)]
    if h - t - b < MIN_KEEP * h:
        t = b = 0
    if w - l - r < MIN_KEEP * w:
        l = r = 0
    return (l, t, w - r, h - b), {"top": t, "bottom": b, "left": l, "right": r}


# --- a dark side of the picture isn't a bar (30 Dec 2026) -----------------------------------------------------
# _scan() goes by darkness alone, so it took the unlit 4 tenths of a portrait for a bar and cut into the face. A bar ends in a hard edge
# along the line, or the opposite side has the same one.
EDGE_STEP = 10.0   # grey levels a pixel must jump within three lines ...
EDGE_SHARE = 0.5   # ... on at least this share of the line, for a hard edge. The side of a lit face is one too, but not a straight one
FULL_SHARE = 0.85  # nearly the whole line: no shadow stops everywhere at once, so ...
FAINT_STEP = 4.0   # ... there a small jump is enough
PART_SHARE = 0.15  # ... or along part of it, where the size fits a film
BLACK = 3.0        # a bar without any edge has to be this dark, and leave one of these shapes (picture height or width per length)
USUAL = (3 / 4, 1, 4 / 3, 9 / 16, 1 / 2.35, 1 / 2.4)
SAME = 4           # px: the two bars of a video are this equal
SOFT_MAX = 0.12    # a dark side without a hard edge may still go up to this share of the picture: nothing shows in it


def _hard_edge(g, n, step=EDGE_STEP, share=EDGE_SHARE):
    """g: grey lines from an outer edge inwards. Does the dark part of n lines end in a hard edge?"""
    if n < 3 or n + 3 > g.shape[0]:
        return False
    return bool((np.abs(g[n + 1:n + 3].mean(0) - g[n - 3:n - 1].mean(0)) >= step).mean() >= share)


def _plain(g, n, spread=3.0, drift=2.0):
    """How many of the first n lines are one even tone, as a bar is. A dark sky has grain."""
    if not n:
        return 0
    mean = g[:n].mean(1)
    even = (g[:n].std(1) < spread) & (np.abs(mean - np.median(mean[:FLAT_MIN])) < drift)
    even[:2] = True                                        # an upload can have a stray line at its very edge
    return n if even.all() else int(np.argmin(even))


def _near(across):
    """px: how far off a bar may be measured in a picture this long."""
    return max(SAME, across // 160)


def _usual(n, across, along):
    """Would two bars of n px leave one of the usual shapes: square, 4:3, 16:9 or a wide film (also one inside the other)?"""
    return 0.05 * across <= n <= 0.25 * across and any(abs((across - along * k) / 2 - n) <= _near(across) for k in USUAL)


def _sure_bar(g, n):
    """How thick the bar at this edge is when the picture itself shows it; 0 when it can't be told from a dark side."""
    if n < FLAT_MIN:
        return 0
    if _hard_edge(g, n, share=FULL_SHARE):
        return n                                           # whatever is in it: a bar inside a bar has two tones
    even = _plain(g, n)
    for end in range(even, min(even + 3, n)) if even >= FLAT_MIN else ():
        if _hard_edge(g, end) or _hard_edge(g, end, FAINT_STEP, EDGE_SHARE if _usual(end, *g.shape) else FULL_SHARE):
            return end                                     # the picture beside the bar is dark as well
    if _hard_edge(g, n):
        return n
    black = np.median(g[:FLAT_MIN]) <= BLACK and _plain(g, n, 1.5, 2.5) >= n - SAME
    # A black picture ends in no edge, but bars come in few sizes. Above and below that isn't enough: a title on black starts there too.
    return n if black and _usual(n, *g.shape) and (g.shape[0] > g.shape[1] or _hard_edge(g, n, share=PART_SHARE)) else 0


def _only_bars(g, first, last):
    """g: grey lines across a pair of sides; first, last: the dark lines _scan() found at either end -> those that are bars."""
    if abs(first - last) <= SAME:                          # bars come in pairs
        return first, last
    n, turned = [first, last], [g, g[::-1]]
    thin = int(last < first)
    wide = 1 - thin
    even = [_plain(turned[i], n[i]) for i in (0, 1)]
    hard = [_hard_edge(turned[i], n[i]) for i in (0, 1)]
    if not _hard_edge(turned[wide], n[wide], share=FULL_SHARE):
        if hard[thin] and n[thin] >= FLAT_MIN and (not hard[wide] or abs(even[wide] - n[thin]) <= SAME):
            return n[thin], n[thin]                        # the picture beside the other bar is dark as well
        if min(even) >= FLAT_MIN and abs(even[0] - even[1]) <= SAME:
            return even[0], even[1]                        # ... or beside both
    sure = [_sure_bar(turned[i], n[i]) for i in (0, 1)]
    tone = [float(np.median(turned[i][:FLAT_MIN])) for i in (0, 1)]
    out = [s or (v if v <= SOFT_MAX * g.shape[0] else 0) for s, v in zip(sure, n)]
    for i in (0, 1):
        bar = sure[1 - i]
        if bar and not sure[i] and abs(tone[0] - tone[1]) < 2:   # the other edge's bar is here too, and a logo may cut it short
            if even[i] >= bar - _near(g.shape[0]):
                out[i] = min(bar, n[i])
            elif n[i] < bar and (turned[i][:n[i]].std(1) < 3).mean() >= 0.9:
                out[i] = n[i]
    return tuple(out)


# --- a bar with a logo in it (28 Dec 2026) --------------------------------------------------------------------
# A film-wide video has a black bar above and below, and some channels put their logo in the lower one. trim_bars() stops at the
# logo's first row, so the rest of that bar stayed and an AI cover grew the picture from it: a hard black edge across the cover.
# 30 Dec 2026: a big music channel's logo takes 18 to 19% of the width and stands right against the picture, so it kept its bar.
LOGO_MARK = 24     # grey levels above the bar's own tone that make a pixel part of a mark
LOGO_WIDE = {1: 0.15, 2: 0.21}  # by rule: a logo takes at most this share of the bar's length ...
LOGO_SIDE = 0.35   # ... and lies within this share of one end. A title or a caption is longer or sits in the middle: it stays
LOGO_SLACK = SAME
LOGO_DEEP = 0.25   # a wide logo reaches at least this far into its bar. Less is lettering that hangs over the picture's edge
LOGO_BAR = 8       # px: the thinnest bar this looks at
LOGO_OVER = 0.03   # a logo may stand this far into the picture (share of its height); that much is cut off with it. More is a title


def _logo_over(g, edge, mark):
    """How many lines a mark goes on past the bar into the picture: 0 when it ends in the bar, None when that can't be told or it
    goes on too far. edge: the picture's first line, mark: where the mark is on the bar's last lines."""
    most = max(4, round(LOGO_OVER * g.shape[0]))
    tone, on = float(np.median(g[edge - 2][mark])), mark.copy()
    for n in range(most + 2):
        reach = on | np.roll(on, 1) | np.roll(on, -1)          # a stroke may lean
        now = reach & (np.abs(g[edge + n] - tone) < 32)
        if now.sum() < 0.12 * mark.sum():
            return n if n <= most else None
        if now.sum() > 1.6 * mark.sum() + 8:                    # the picture has the logo's own tone here
            return None
        on = now
    return None


def _first_lit(g, bar, dark):
    """The picture's first line at this edge, where a bar about as thick as the opposite one ends. None without such a line."""
    from_ = max(1, bar - MARGIN - LOGO_SLACK - 2)
    lit = (g[from_:bar + LOGO_SLACK] > dark + 16).mean(1) >= 0.3
    return from_ + int(np.argmax(lit)) if lit.any() and not lit[0] else None


def _logo_side(g, bar, rule=RULE):
    """g: grey lines from an outer edge inwards, bar: how thick the plain bar on the opposite edge is. -> how many lines to cut off
    when this edge has the same bar with nothing but a small logo in it, and a picture along most of the bar behind it; else 0."""
    h, w = g.shape
    strip, deep, edge = g[:bar - LOGO_SLACK], max(6, h * 3 // 100), None
    if rule >= 2:
        edge = _first_lit(g, bar, float(np.median(strip)))
        strip = g[:edge - 1] if edge else strip
    tone = np.median(strip, axis=1)
    if (tone >= BAR_MEAN).any():
        return 0
    mark = strip > tone.max() + LOGO_MARK
    cols = np.flatnonzero(mark.any(0))
    if not len(cols) or cols[-1] - cols[0] + 1 > LOGO_WIDE[min(rule, 2)] * w:
        return 0
    if cols[-1] >= LOGO_SIDE * w and cols[0] < (1 - LOGO_SIDE) * w:
        return 0
    behind = g[bar:bar + deep] > tone.max() + 16
    if behind.any(0).mean() < 0.5:
        return 0
    if not mark[-3:].any():
        return max(bar, (edge or 0) + MARGIN)
    if edge is None:                                       # it reaches into the picture: a cut would leave half of it
        return 0
    over = _logo_over(g, edge, mark[-1]) if mark[-1].any() else 0
    return 0 if over is None else max(bar, edge + over + MARGIN)


def trim_logo_bars(im, box, rule=RULE):
    """box as trim_bars() found it, without a bar it left because a logo lies in it. Only where the opposite edge has the same
    bar, plain; every doubt keeps the picture as it is."""
    g = np.asarray(im.convert("L")).astype(np.float32)
    l, t, r, b = box
    h, w = g.shape

    def pair(a, first, last):
        """a: the lines across this pair of bars; first, last: px trimmed at either end so far -> px to trim"""
        for i, (bar, other) in enumerate(((first, last), (last, first))):
            if bar - MARGIN >= LOGO_BAR and other < bar - LOGO_SLACK and a.shape[0] - 2 * bar >= MIN_KEEP * a.shape[0]:
                cut = _logo_side(a if i else a[::-1], bar, rule if other <= (1 - LOGO_DEEP) * bar else 1)
                if cut:
                    return (cut, bar) if i else (bar, cut)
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


