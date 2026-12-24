r"""sonomill/covers/panel.py (24 Dec 2026): the sharp picture inside a thumbnail that lies on a blurred copy of itself.

Many uploads are a square picture on an enlarged, blurred copy. router.classify() finds most of them by sharpness alone, but
it can miss one, or cut it a little too wide. For an AI cover that matters: with a strip of the uploader's blur still
beside the picture, the model carries on the blur. find() looks for the rectangle itself: straight edges the picture ends
on, detail inside, hardly any outside. Only numpy and Pillow, about 0.1 s. Used by ai.place(); the CPU covers are as before.

24 Dec 2026, after 8 of 60 cuts on real covers were wrong. Cutting too much loses a title for good, while not cutting only
leaves the uploader's blur in, so every doubt keeps the whole picture:
  * a panel goes on as far as its left and right edges do. A line of lettering across it isn't its top or bottom.
  * beside a real panel the picture is much softer than in it. Where it isn't, both edges have to be almost unbroken.
  * lettering or anything else sharp outside the panel, or running over its edge, keeps the whole picture. The text detector
    (text.py) is asked too where it is installed.
holds() asks the same of a box router.find_inset() found by sharpness alone, which also takes a dark half of a scene for blur.
"""
import numpy as np
from PIL import Image, ImageFilter

WIDTH = 640                 # px the search works at
PIECE = 8                   # px of an edge judged together
STEP = 5.0                  # grey levels an edge must jump there
COVER = 0.5                 # share of a side that must show the edge
BLUR = 0.5                  # detail outside, compared with inside, at most
SIDE = 0.05                 # the picture beside the panel is at least this wide on both sides, else it is only a frame
BESIDE = 0.55               # detail just outside an edge, compared with just inside: more than this on both sides is no blur ...
CLEAN = 0.88                # ... and then this much of the left and right edges must show
GOES_ON = 0.5               # a panel goes on past its top or bottom while this share of both side edges does
SHARP = 2.5                 # a spot outside with this many times the panel's detail is sharp,
SHARP_MIN, SHARP_MAX = 14.0, 22.0       # within these grey levels
SPOTS = 5                   # this many sharp spots (8 px each) outside are a title or a logo
COPY = 0.9                  # the outside matches an enlarged copy of the panel this well (correlation): nothing is lost with it,
OTHER = 30.0                # except where it differs from that copy by more grey levels than this
WORD = 0.2                  # share of a word's box that must lie outside the panel to count as cut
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


def _detail(a):
    """Detail per pixel, and a function for its sum over a box."""
    g = np.pad(a.mean(2), 1, mode="edge")
    lap = np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:])
    lap = np.minimum(lap, 40)
    total = np.pad(np.cumsum(np.cumsum(lap, 0), 1), ((1, 0), (1, 0)))

    def mean(l, t, r, b):
        return (total[b, r] - total[t, r] - total[b, l] + total[t, l]) / max(1, (r - l) * (b - t))
    return lap, mean


def _small(img):
    """(the picture at WIDTH px as an array, its scale)"""
    W, H = img.size
    k = min(1.0, WIDTH / W)
    im = img.convert("RGB")
    return np.asarray(im.resize((max(1, round(W * k)), max(1, round(H * k))), Image.BILINEAR) if k < 1 else im, np.float32), k


def _softer_beside(mean, sides, l, t, r, b, w):
    """Is the picture softer right beside the panel than in it? sides: how much of the left and right edge shows."""
    y0, y1 = t + 6, b - 6
    left = mean(max(0, l - 46), y0, l - 6, y1) / max(0.1, mean(l + 6, y0, l + 46, y1))
    right = mean(r + 6, y0, min(w, r + 46), y1) / max(0.1, mean(r - 46, y0, r - 6, y1))
    return min(left, right) <= BESIDE or sum(sides) / 2 >= CLEAN


def _grow(jx, ys, l, t, r, b):
    """The panel's top and bottom moved out, line by line, for as long as both side edges go on."""
    def goes_on(lo, hi):
        lo, hi = -(-lo // PIECE), hi // PIECE
        return hi > lo and min(jx[lo:hi, l].mean(), jx[lo:hi, r].mean()) >= GOES_ON
    for y in sorted((y for y in ys if y < t), reverse=True):
        t = y if goes_on(y, t) else t
    for y in sorted(y for y in ys if y > b):
        b = y if goes_on(b, y) else b
    return t, b


def words(img):
    """Boxes of the lettering in the picture, or [] where the text detector isn't there. Painting a cover never downloads it;
    the router does that for new songs."""
    try:
        from sonomill.covers import text
        if text._model is None and text.resolve_model(allow_download=False) is None:
            return []
        return text.text_boxes(img) or []
    except Exception:
        return []


def _outside(h, w, l, t, r, b):
    """Everything but the panel and the picture's own border."""
    out = np.zeros((h, w), bool)
    out[3:-3, 3:-3] = True
    out[max(0, t - 6):b + 6, max(0, l - 6):r + 6] = False
    return out


def _new_on_copy(a, l, t, r, b):
    """Where the outside shows something that an enlarged, centred copy of the panel, the usual backdrop, doesn't have.
    None when the outside isn't such a copy. How blurred the copy is doesn't matter; it may be darker or paler too."""
    h, w, _ = a.shape
    out = _outside(h, w, l, t, r, b)
    k = max(w / (r - l), h / (b - t))
    pic = Image.fromarray(a[t:b, l:r].astype(np.uint8)).convert("L")
    pic = pic.resize((max(w, round((r - l) * k)), max(h, round((b - t) * k))), Image.BILINEAR)
    x, y = (pic.size[0] - w) // 2, (pic.size[1] - h) // 2
    pic, im = pic.crop((x, y, x + w, y + h)), Image.fromarray(a.astype(np.uint8)).convert("L")
    soft = lambda v, px: np.asarray(v.filter(ImageFilter.GaussianBlur(px)), np.float32)
    alike = lambda c, o: len(c) > 100 and min(c.std(), o.std()) >= 2 and np.corrcoef(c, o)[0, 1]
    c, o = soft(pic, 8), soft(im, 8)
    if alike(c[out], o[out]) < COPY:
        return None
    n = np.maximum(out.sum(1, keepdims=True), 1)            # and along each row too: any two parts of one sky over one sea are alike
    if alike((c - (c * out).sum(1, keepdims=True) / n)[out], (o - (o * out).sum(1, keepdims=True) / n)[out]) < COPY - 0.1:
        return None
    c, o = c[out], o[out]
    gain = ((c - c.mean()) * (o - o.mean())).mean() / c.var()
    other = np.abs(soft(im, 4) - (soft(pic, 4) - c.mean()) * gain - o.mean()) > OTHER
    drawn = np.asarray(pic, np.float32)                     # a sharp copy a few px off differs along its own outlines only
    drawn = np.asarray(Image.fromarray((_detail(drawn[..., None])[0] > 8).astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(9)))
    return other & (drawn == 0)


def _cuts_lettering(img, a, lap, k, l, t, r, b):
    """Is there something sharp outside the panel, or a word across its edge? The uploader's blurred copy of a title isn't
    sharp, so it doesn't count, and neither does a sharp enlarged copy of the panel itself. l, t, r, b in the small
    picture's px; k: its scale."""
    h, w = lap.shape
    n, inside = PIECE, lap[t:b, l:r].mean()
    limit = min(SHARP_MAX, max(SHARP_MIN, SHARP * inside))
    out, new = _outside(h, w, l, t, r, b), _new_on_copy(a, l, t, r, b)
    new = out if new is None else new
    spots = lambda v: v[:h // n * n, :w // n * n].reshape(h // n, n, w // n, n)
    sharp = (spots(lap).mean((1, 3)) >= limit) & spots(out).all((1, 3)) & (spots(new).mean((1, 3)) > 0.5)
    if int(sharp.sum()) >= SPOTS:
        return True
    for x, y, bw, bh in words(img):
        box = slice(int(y * k), int((y + bh) * k) + 1), slice(int(x * k), int((x + bw) * k) + 1)
        part = out[box]
        if part.size and part.mean() > WORD and lap[box][part].mean() >= max(6.0, inside) and new[box][part].mean() > 0.3:
            return True
    return False


def holds(img, box):
    """Is box really a sharp picture on something softer? Its edges must show, and nothing sharp may lie outside it."""
    a, k = _small(img)
    h, w, _ = a.shape
    if w < 80 or h < 80:
        return False
    l, t, r, b = (round(v * k) for v in box)
    jx, jy = _jumps(a), _jumps(a.transpose(1, 0, 2))

    def shows(j, at, lo, hi):                          # find_inset() is up to 8 px off
        lo, hi = lo // PIECE, max(lo // PIECE + 1, hi // PIECE)
        return j[lo:hi, max(0, at - 8):at + 9].mean(0).max()
    edges = [shows(jx, x, t, b) for x in (l, r) if 4 < x < w - 4] + [shows(jy, y, l, r) for y in (t, b) if 4 < y < h - 4]
    return bool(edges) and min(edges) >= COVER and not _cuts_lettering(img, a, _detail(a)[0], k, l, t, r, b)


def find(img):
    """(l, t, r, b) of the panel in img's own pixels, or None."""
    W, H = img.size
    a, k = _small(img)
    h, w, _ = a.shape
    if w < 80 or h < 80:
        return None
    jx, jy = _jumps(a), _jumps(a.transpose(1, 0, 2))
    xs, ys = [0] + sorted(_lines(jx)) + [w], [0] + sorted(_lines(jy)) + [h]
    lap, mean = _detail(a)
    whole = mean(0, 0, w, h) * w * h
    best, got = 0.0, None
    for i, l in enumerate(xs):
        for r in xs[i + 1:]:
            # the blurred copy shows on the left and on the right, with the panel in the middle
            if r - l < MIN_W * w or min(l, w - r) < SIDE * w or abs(l + r - w) > 2 * OFF * w:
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
                    ol, ot, or_, ob = l - m, max(0, t - m), r + m, min(h, b + m)
                    outside = w * h - (or_ - ol) * (ob - ot)
                    inside = mean(l + m, t + m * (t > 0), r - m, b - m * (b < h))
                    around = (whole - mean(ol, ot, or_, ob) * (or_ - ol) * (ob - ot)) / max(1, outside)
                    if outside < 0.08 * w * h or inside < 1.5 or around > BLUR * inside:
                        continue
                    s = float(np.mean(sides)) + 0.05 * len(sides) - 0.3 * around / inside
                    if s > best and (_softer_beside(mean, sides[:2], l, t, r, b, w) or _new_on_copy(a, l, t, r, b) is not None):
                        best, got = s, (l, t, r, b)
    if got is None:
        return None
    l, t, r, b = got
    t, b = _grow(jx, ys, l, t, r, b)
    if _cuts_lettering(img, a, lap, k, l, t, r, b):
        return None
    cut = max(2, round(TRIM * max(w, h)))
    l, t, r, b = l + cut, t + cut * (t > 0), r - cut, b - cut * (b < h)
    return round(l / k), round(t / k), round(r / k), round(b / k)
