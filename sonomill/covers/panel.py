r"""sonomill/covers/panel.py (24 Dec 2026): the sharp picture inside a thumbnail that lies on a blurred copy of itself.

Many uploads are a square picture on an enlarged, blurred copy. router.classify() finds most of them by sharpness alone, but
it can miss one, or cut it a little too wide. For an AI cover that matters: with a strip of the uploader's blur still
beside the picture, the model carries on the blur. find() looks for the rectangle itself: straight edges the picture ends
on, detail inside, hardly any outside. Only numpy and Pillow, about 0.1 s. Used by ai.place(); the CPU covers are as before.
"""
import numpy as np
from PIL import Image

WIDTH = 640                 # px the search works at
PIECE = 8                   # px of an edge judged together
STEP = 5.0                  # grey levels an edge must jump there
COVER = 0.5                 # share of a side that must show the edge
BLUR = 0.5                  # detail outside, compared with inside, at most
SHARP = 4.0                 # no part outside may have more than this many times the panel's detail
MIN_W, MIN_H = 0.22, 0.45   # smallest panel, as a share of the picture
OFF = 0.05                  # how far from the middle the panel may sit, as a share of the width
TRIM = 0.006                # cut this much further in, for a thin frame line and soft edge pixels


def _jumps(a):
    """For every column x and piece of rows: is there a colour jump at x that stands out from the columns beside it?
    a: (h, w, 3). -> bool (pieces, w)"""
    h, w, _ = a.shape
    n = h // PIECE
    p = a[:n * PIECE].reshape(n, PIECE, w, 3).mean(1)
    c = np.concatenate([np.zeros((n, 1, 3)), np.cumsum(p, 1)], 1)
    s = np.zeros((n, w))
    x = np.arange(3, w - 3)
    s[:, x] = np.abs((c[:, x] - c[:, x - 3]) - (c[:, x + 3] - c[:, x])).mean(2) / 3
    near = np.zeros_like(s)
    for d in (6, 9, 12, 15):
        near[:, d:] = np.maximum(near[:, d:], s[:, :-d])
        near[:, :-d] = np.maximum(near[:, :-d], s[:, d:])
    top = np.maximum(s, np.maximum(np.roll(s, 1, 1), np.roll(s, -1, 1)))        # an edge isn't always on the same pixel
    return (top >= STEP) & (top >= 1.5 * near)


def _lines(j, most=14):
    """The columns with the longest edges, at most `most`, at least 5 px apart."""
    share, out = j.mean(0), []
    for x in np.argsort(-share, kind="stable"):
        if share[x] < COVER * MIN_H or len(out) >= most:
            break
        if all(abs(int(x) - o) >= 5 for o in out):
            out.append(int(x))
    return out


def find(img):
    """(l, t, r, b) of the panel in img's own pixels, or None."""
    W, H = img.size
    k = min(1.0, WIDTH / W)
    im = img.convert("RGB").resize((max(1, round(W * k)), max(1, round(H * k))), Image.BILINEAR) if k < 1 else img.convert("RGB")
    a = np.asarray(im, np.float32)
    h, w, _ = a.shape
    if w < 80 or h < 80:
        return None
    jx, jy = _jumps(a), _jumps(a.transpose(1, 0, 2))
    xs, ys = [0] + sorted(_lines(jx)) + [w], [0] + sorted(_lines(jy)) + [h]
    g = np.pad(a.mean(2), 1, mode="edge")
    lap = np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:])
    lap = np.minimum(lap, 40)
    total = np.pad(np.cumsum(np.cumsum(lap, 0), 1), ((1, 0), (1, 0)))
    area = lambda l, t, r, b: total[b, r] - total[t, r] - total[b, l] + total[t, l]
    best, got = 0.0, None
    for i, l in enumerate(xs):
        for r in xs[i + 1:]:
            # the blurred copy shows on the left and on the right, with the panel in the middle
            if r - l < MIN_W * w or l == 0 or r == w or abs(l + r - w) > 2 * OFF * w:
                continue
            for u, t in enumerate(ys):
                for b in ys[u + 1:]:
                    if b - t < MIN_H * h:
                        continue
                    pt, pb, pl, pr = t // PIECE, max(t // PIECE + 1, b // PIECE), l // PIECE, max(l // PIECE + 1, r // PIECE)
                    sides = [jx[pt:pb, x].mean() for x in (l, r)] + [jy[pl:pr, y].mean() for y in (t, b) if 0 < y < h]
                    if min(sides) < COVER:
                        continue
                    m = 4                                       # leave the edge itself out of both sums
                    il, it, ir, ib = l + m, t + m * (t > 0), r - m, b - m * (b < h)
                    ol, ot, or_, ob = max(0, l - m), max(0, t - m), min(w, r + m), min(h, b + m)
                    outside = w * h - (or_ - ol) * (ob - ot)
                    inside = area(il, it, ir, ib) / ((ir - il) * (ib - it))
                    around = (total[h, w] - area(ol, ot, or_, ob)) / max(1, outside)
                    if outside < 0.08 * w * h or inside < 1.5 or around > BLUR * inside:
                        continue
                    s = float(np.mean(sides)) + 0.05 * len(sides) - 0.3 * around / inside
                    if s > best:
                        best, got = s, (l, t, r, b)
    if got is None:
        return None
    l, t, r, b = got
    n, tiles = 16, np.ones((h, w), bool)
    tiles[max(0, t - 4):b + 4, max(0, l - 4):r + 4] = False
    tiles = tiles[:h // n * n, :w // n * n].reshape(h // n, n, w // n, n).all((1, 3))
    sharp = lap[:h // n * n, :w // n * n].reshape(h // n, n, w // n, n).mean((1, 3))[tiles]
    if len(sharp) and np.percentile(sharp, 98) > SHARP * lap[t:b, l:r].mean():      # a title or logo outside: keep it all
        return None
    cut = max(2, round(TRIM * max(w, h)))
    l, t, r, b = l + cut, t + cut * (t > 0), r - cut, b - cut * (b < h)
    return round(l / k), round(t / k), round(r / k), round(b / k)
