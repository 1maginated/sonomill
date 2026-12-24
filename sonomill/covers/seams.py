r"""sonomill/covers/seams.py (23 Dec 2026): does an AI cover show a line where the kept picture ends?

Used twice: the cover painter (ai.py) looks at every cover it paints and tries again when it sees one, and "Run checks" on
Library > Cover review (vision.py) flags the covers that still have one. Only numpy and Pillow, about 50 ms a cover.

Every measure is taken at the picture's real edge (ai.place), on a 1024 px copy of the cover, along each edge that has a
painted part beside it:
  line   share of the edge's length where the colour jumps right at the edge and much less a little above and below it.
         Counted in 16 px pieces, so a line along a third of the edge counts too, and busy art doesn't.
  inner  the same, 24 px inside the picture: where the original was pasted back before 14 Dec 2026, or with "ai_edge" on
         keep_original.
  soft   share of the edge where the picture has detail and the painted part beside it has almost none: the blurred
         backdrop the painter started from is still there.
  blank  share of the painted part that is still the plain grey the painter started from (only when that was the start).

A line along a short stretch counts for more when its jump is big. Not measured: whether the painted part is any good. A
reflection of the picture, for one, joins without a line, which is why the painter no longer makes those.

_score() puts them on one scale. SEAM and BAD were set on 48 covers judged by eye on 23 Dec 2026 (24 of Sonomill's own, 24
of an older painter's) and checked against the 20 of the first trial: see tests/test_cover_seams.py for the made-up pictures
that stand in for them.
"""
import numpy as np
from PIL import Image, ImageFilter

SIDE = 1024
PIECE = 16                  # px of edge measured together
MIN_BAND = 24               # px of painted part an edge needs beside it, else there is nothing to see there
INNER = 24                  # px inside the edge where a pasted-back original starts (ai.FEATHER)
STEP = 3.0                  # a jump smaller than this many grey levels isn't visible
TIMES = 2.5                 # and it must be this many times the usual jump nearby
STRONG = 18.0               # a jump this big is plain to see even along a short stretch,
SHORT = 2.5                 # which then counts this many times its length
DETAIL = 2.5                # the picture's own detail an edge piece needs before "soft" says anything about it
SOFT = 0.3                  # painted part with less than this share of the picture's detail
NEAR = 30                   # px each side of the edge "soft" looks at: a background that softens further out is fine
GREY = 128                  # the grey start (ai.grey_start)
SEAM = 0.25                 # score from here on: a line worth looking at (the painter tries again, the check flags it)
BAD = 0.40                  # score from here on: plain to see


def _edges(box, side=SIDE):
    """(name, position, from, to, axis, inward) for every edge of the picture with a painted part beside it."""
    l, t, r, b = box
    out = []
    if t >= MIN_BAND:
        out.append(("top", t, l, r, 0, 1))
    if b <= side - MIN_BAND:
        out.append(("bottom", b, l, r, 0, -1))
    if l >= MIN_BAND:
        out.append(("left", l, t, b, 1, 1))
    if r <= side - MIN_BAND:
        out.append(("right", r, t, b, 1, -1))
    return out


def _strip(a, pos, lo, hi, axis, inward):
    """The cover turned so the painted part is above row c and the picture below it, cut to the edge's length. -> (strip, c)"""
    s = a if axis == 0 else a.transpose(1, 0, 2)
    s = s[:, lo:lo + (hi - lo) // PIECE * PIECE]
    return (s, pos) if inward > 0 else (s[::-1], s.shape[0] - pos)


def _line(s, c):
    """Share of the pieces with a jump at row c that stands out from the rows around it."""
    h, w, _ = s.shape
    n = w // PIECE
    if not n:
        return 0.0
    lo, hi = max(0, c - 52), min(h, c + 53)          # only the rows used below, averaged per piece first (fast)
    p = s[lo:hi].reshape(hi - lo, n, PIECE, 3).mean(2)
    c, h = c - lo, hi - lo

    def at(row):                                      # the biggest jump within 2 px: resizing moves an edge a little
        best = np.zeros(n, np.float32)
        for r in range(max(4, row - 2), min(h - 4, row + 2) + 1):
            best = np.maximum(best, np.abs(p[r - 3:r].mean(0) - p[r + 1:r + 4].mean(0)).mean(1))
        return best
    around = np.array([at(c + d) for d in range(-44, 45, 4) if abs(d) >= 10 and 4 <= c + d <= h - 4])
    if len(around) < 4:
        return 0.0
    here, usual = at(c), np.maximum(np.median(around, 0), 0.8)
    hit = (here >= STEP) & (here >= TIMES * usual) & (here >= np.percentile(around, 90, axis=0))
    run, most, last = 0, 0, -9
    for i in np.flatnonzero(hit & (here >= STRONG)):                # a short line is plain to see too when the jump is big
        run = run + 1 if i - 1 == last else 1
        most, last = max(most, run), i
    return float(max(hit.mean(), min(1.0, SHORT * most / n)))


def _soft(lap, c):
    """Share of the pieces (64 px here) where the picture's detail stops at row c. lap: detail per pixel, turned like a strip."""
    h, w = lap.shape
    n = w // 64
    if not n:
        return 0.0
    out, inn = lap[max(1, c - NEAR):c - 6, :n * 64], lap[c + 6:min(h - 1, c + NEAR), :n * 64]
    if len(out) < 8 or len(inn) < 8:
        return 0.0
    o, i = out.reshape(len(out), n, 64).mean((0, 2)), inn.reshape(len(inn), n, 64).mean((0, 2))
    return float(((i >= DETAIL) & (o < SOFT * i)).mean())


def _detail(a):
    g = np.pad(a.mean(2), 1, mode="edge")
    return np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:])


def measure(img, box, start=None, slack=0, own=None):
    """{"line", "inner", "soft", "blank", "where", "score"} for a cover whose kept picture sits at box (l, t, r, b) on the
    SIDE canvas. start: the kind of start picture (ai.STARTS) when known. slack: px the box may be off, for covers another
    program painted (the worst line within that distance counts). own: the original picture on the same canvas, joined
    without a line (ai.soft_mirror); a line 24 px inside that the original has too, like its own black bar, doesn't count."""
    im = img.convert("RGB")
    if im.size != (SIDE, SIDE):
        im = im.resize((SIDE, SIDE), Image.LANCZOS)
    a = np.asarray(im, np.float32)
    lap = _detail(a)
    mine = np.asarray(own.convert("RGB"), np.float32) if own is not None else None
    res = {"line": 0.0, "inner": 0.0, "soft": 0.0, "blank": 0.0, "where": None}
    worst = -1.0
    for name, pos, lo, hi, axis, inward in _edges(box):
        s, c = _strip(a, pos, lo, hi, axis, inward)
        d, _ = _strip(lap[..., None], pos, lo, hi, axis, inward)
        line = max(_line(s, c + o) for o in range(-slack, slack + 1, 4))
        inner, soft = _line(s, c + INNER), _soft(d[..., 0], c)
        if mine is not None and (inner or soft):
            inner = max(0.0, inner - _line(_strip(mine, pos, lo, hi, axis, inward)[0], c + INNER))
            soft = max(0.0, soft - _soft(_strip(_detail(mine)[..., None], pos, lo, hi, axis, inward)[0][..., 0], c))
        here = _score(line, inner, soft)
        if here > worst:
            worst, res["where"] = here, name
        for k, v in (("line", line), ("inner", inner), ("soft", soft)):
            res[k] = max(res[k], round(v, 2))
    if start == "grey":
        res["blank"] = round(_blank(a, box), 2)
    res["score"] = round(max(_score(res["line"], res["inner"], res["soft"]), 1.0 if res["blank"] > 0.15 else 0.0), 2)
    return res


def _step(s, c):
    """How much bigger the colour jump at row c is than the jumps around it, in grey levels, over the whole edge."""
    h, w, _ = s.shape
    n = w // PIECE
    p = s[max(0, c - 40):c + 40, :n * PIECE]
    p, c = p.reshape(len(p), n, PIECE, 3).mean(2), min(c, 40)
    at = lambda r: np.abs(p[r - 3:r].mean(0) - p[r:r + 3].mean(0)).mean(1)
    around = [at(c + d) for d in range(-30, 31, 5) if abs(d) > 6 and 3 <= c + d <= len(p) - 3]
    return float((at(c) - np.median(around, 0)).clip(0).mean()) if around else 0.0


REACH, SHIFT = 220, 36      # mend(): px the change fades out over, and the most grey levels it changes
THIN = 5                    # px each side of the join that took on some of the grey the painter started from
SAME = 28.0                 # two sides further apart than this many grey levels show different things, not another tone


def _even(v, sigma):
    """v (n, channels) smoothed along the edge."""
    reach = int(3 * sigma)
    bell = np.exp(-0.5 * (np.arange(-reach, reach + 1) / sigma) ** 2)
    bell /= bell.sum()
    return np.stack([np.convolve(np.pad(v[:, k], reach, mode="edge"), bell, "valid") for k in range(v.shape[1])], 1)


def _tone(part, c):
    """The painted side (above row c) shifted to the picture's tone at the edge, fading out over REACH px."""
    row = lambda lo, hi: np.median(part[max(0, lo):hi], 0)
    out, inn = row(c - THIN - 9, c - THIN), row(c + THIN, c + THIN + 9)
    slope = np.abs(out - row(c - THIN - 18, c - THIN - 9)).mean(1) + np.abs(inn - row(c + THIN + 9, c + THIN + 18)).mean(1)
    d = inn - out
    # where the two sides show different things, or something runs along the edge, the difference says nothing about tone
    weight = np.exp(-(np.abs(d).mean(1) / SAME) ** 2 - (slope / 16.0) ** 2)[:, None]
    total = _even(weight, 28)
    shift = (_even(d * weight, 28) / np.maximum(total, 1e-3) * np.minimum(1, 2 * total)).clip(-SHIFT, SHIFT)
    n = min(c, REACH)
    fade = 0.5 + 0.5 * np.cos(np.pi * np.arange(n - 1, -1, -1) / n)
    like = np.exp(-(np.abs(part[c - n:c] - out[None]).mean(2) / 60.0) ** 2)              # and only what has the edge's colour
    new = part.copy()
    new[c - n:c] += shift[None] * (fade[:, None] * like)[..., None]
    return new


def _thin_line(part, c):
    """The few rows at the join, a little greyer than both sides, brought back to the tone of the rows beyond them."""
    out, inn = part[max(0, c - THIN - 6):c - THIN].mean(0), part[c + THIN:c + THIN + 6].mean(0)
    for r in range(c - THIN, c + THIN):
        t = (r - (c - THIN) + 0.5) / (2 * THIN)
        off = (1 - t) * out + t * inn - part[r]
        weight = np.exp(-(np.abs(off).mean(1) / 30.0) ** 2)[:, None]
        part[r] += (_even(off * weight, 8) / np.maximum(_even(weight, 8), 1e-3)).clip(-30, 30)
    return part


def _plain(part, c):
    """A plain sky or backdrop that runs across the join: the painted part changes evenly from the picture's tone to its own
    at the far side, not in a dark or light band. Anything with detail, or that differs along the edge, is left alone."""
    if c < 60:
        return part
    near = part[:c + 24]
    soft = np.asarray(Image.fromarray(near.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(10)), np.float32)
    lap = _detail(near)
    if max(lap[:c - 8].mean(), lap[c + 8:].mean()) > 2.5 or np.percentile(soft.std(1).mean(1), 90) > 9:
        return part
    edge, far = np.median(near[c + 2:c + 14], 0).mean(0), near[:12].mean((0, 1))
    t = (np.arange(c - 1, -1, -1) / c)[:, None]
    part[:c] += (edge + (far - edge) * t - soft[:c].mean(1))[:, None]
    return part


def mend(img, box):
    """Take what is left of the join out of a painted cover: a difference in tone, the thin greyish line of the start picture,
    and a band across a plain sky. Only the painted side changes, and the picture's outermost THIN px a little. An edge it
    doesn't help stays as it was."""
    a = np.asarray(img.convert("RGB"), np.float32).copy()
    for _name, pos, lo, hi, axis, inward in _edges(box):
        v = a if axis == 0 else a.transpose(1, 0, 2)
        v = v if inward > 0 else v[::-1]
        c = pos if inward > 0 else v.shape[0] - pos
        part = v[:, lo:hi]
        new = _thin_line(_tone(part, c), c).clip(0, 255)
        if _step(new, c) < _step(part, c) and _line(new, c) <= _line(part, c):
            part[:c + THIN] = new[:c + THIN]                    # part is a view: this changes a
        part[:] = _plain(part.copy(), c).clip(0, 255)
    return Image.fromarray(a.round().astype(np.uint8))


def _score(line, inner, soft):
    """One number for how plain the join is. inner and soft count for less: art has lines 24 px inside its edge more often
    than exactly on it, and a plain sky beside a busy picture is soft without being a seam."""
    return max(line, 0.8 * inner, 0.5 * soft)


def _blank(a, box):
    l, t, r, b = box
    painted = np.ones(a.shape[:2], bool)
    painted[max(0, t - 8):b + 8, max(0, l - 8):r + 8] = False
    if not painted.any():
        return 0.0
    return float((np.abs(a - GREY).max(2) <= 4)[painted].mean())


def issues(m):
    """The review page's issue names for one measurement."""
    out = ["seam"] if m["score"] >= SEAM else []
    if m["soft"] >= 0.6 or m["blank"] > 0.15:
        out.append("low_quality")
    return out
