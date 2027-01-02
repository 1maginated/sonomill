"""Sonomill promo video, built as code from storyboard.md (second draft).

    python docs/launch/promo/render.py stills OUT_DIR 3.0 6.5 ...      # PNG stills at those seconds
    python docs/launch/promo/render.py events events.json                # the beat list the sound is placed on
    python docs/launch/promo/render.py video OUT.mp4 [--scale 2] [--fps 25] [--sub 4] [--from 0] [--to 72]

Everything is drawn in a 960 x 540 grid and scaled: --scale 1 is 960 x 540, 2 is 1080p, 4 is 4K.
Colours come only from design-system/tokens/tokens.json. Every beat time lives in BEATS below, so re-timing is a
one-line change. Needs Pillow, numpy, fontTools with brotli, cairosvg and ffmpeg (for video)."""
import functools, io, json, math, os, random, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[3]
UW, UH = 960, 540
S = 2                                   # pixels per unit; set by main()
FPS = 50

# ---- beats. Each shot is drawn on its own design clock (DESIGN: the storyboard's first timing). PACE then maps the
# ad's real time onto that clock, shot by shot: pairs of (real seconds, design seconds) from the shot's start, so the
# still holds are squeezed and the moves keep their speed. Re-pacing a shot is an edit to its PACE line.
DESIGN = [0, 7, 14, 24, 33, 44, 53, 63, 72]
PACE = [
    [(0, 0), (1.5, 2.0), (2.6, 4.15), (2.85, 5.0), (4.85, 7.0)],                                # 1 Messy
    [(0, 0), (1.5, 1.8), (2.4, 4.9), (4.5, 7.0)],                                                # 2 Square
    [(0, 0), (3.4, 3.8), (4.4, 7.9), (6.4, 9.9), (6.5, 10.0)],                                   # 3 Tagged
    [(0, 0), (0.8, 1.0), (1.4, 1.6), (2.4, 3.8), (3.0, 4.4), (4.0, 6.6), (4.6, 7.2), (4.9, 7.6), (6.3, 9.0)],  # 4 Synced
    [(0, 0), (4.4, 4.9), (5.2, 9.0), (7.2, 11.0)],                                               # 5 Mixed
    [(0, 0), (2.5, 2.6), (4.0, 7.0), (6.0, 9.0)],                                                # 6 Shared
    [(0, 0), (2.4, 2.6), (4.6, 7.8), (6.8, 10.0)],                                               # 7 Watched
    [(0, 0), (3.7, 3.7), (6.2, 9.0)],                                                            # 8 logo and CTA
]
BEATS = [0.0]
for _p in PACE:
    BEATS.append(round(BEATS[-1] + _p[-1][0], 3))
TOTAL = BEATS[-1]


def design_time(k, lt):
    """Real seconds into shot k -> the shot's design clock."""
    p = PACE[k]
    return float(_np_interp(lt, [a for a, _ in p], [b for _, b in p]))


def real_time(k, dlt):
    """The inverse: design seconds into shot k -> real seconds into the ad."""
    p = PACE[k]
    return BEATS[k] + float(_np_interp(dlt, [b for _, b in p], [a for a, _ in p]))


def _np_interp(x, xs, ys):
    if x <= xs[0]:
        return ys[0]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1])
    return ys[-1]

_COL = json.loads((ROOT / "design-system/tokens/tokens.json").read_text(encoding="utf-8"))["color"]
C = {k: v["$value"] for g in _COL.values() if isinstance(g, dict) for k, v in g.items() if isinstance(v, dict) and "$value" in v}


def rgb(v):
    v = v.lstrip("#")
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))


NIGHT, SEAL, SALT, PAPER = (rgb(C[k]) for k in ("brand-night", "brand-seal", "brand-salt", "brand-paper-100"))
INK, INK2, SURF, DIM, MUTED, OK = (rgb(C[k]) for k in ("ink", "text-2", "surface", "text-2", "on-ink-2", "sig-ok"))
DARKDIM = rgb(C["chart-3"])


# ---- easing and time helpers
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def seg(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def eo(x):                      # fast, then slow for longer
    return 1 - (1 - x) ** 4


def eio(x):
    return x * x * (3 - 2 * x)


def lerp(a, b, p):
    return a + (b - a) * p


def mix(c1, c2, p):
    return tuple(int(round(lerp(a, b, p))) for a, b in zip(c1, c2))


def P(u):
    return int(round(u * S))


# ---- fonts
FONTS = ROOT / "site/fonts"


@functools.lru_cache(None)
def _font_bytes(name, weight):
    from fontTools.ttLib import TTFont
    f = TTFont(str(FONTS / name)); f.flavor = None
    if weight and "fvar" in f:
        from fontTools.varLib.instancer import instantiateVariableFont
        f = instantiateVariableFont(f, {"wght": weight})
    b = io.BytesIO(); f.save(b)
    return b.getvalue()


@functools.lru_cache(None)
def font(kind, size_u, weight=None):
    name = {"manrope": "Manrope-var.woff2", "oswald": "Oswald-var.woff2", "mono": "PlexMono-400.woff2"}[kind]
    if weight:
        weight = int(round(weight / 100.0) * 100)
    return ImageFont.truetype(io.BytesIO(_font_bytes(name, weight if kind != "mono" else None)), max(4, int(round(size_u * S))))


# ---- images
@functools.lru_cache(None)
def asset(rel):
    return Image.open(ROOT / rel).convert("RGBA")


@functools.lru_cache(256)
def cover_img(name, wpx, hpx):
    """An invented cover, centre-cropped to the box's aspect (so a 16:9 box and a square box show the same art)."""
    im = asset("design-system/brand/invented-covers/%s.webp" % name)
    sw, sh = im.size; ar = wpx / max(1, hpx)
    if ar >= sw / sh:
        ch = sw / ar; box = (0, (sh - ch) / 2, sw, (sh + ch) / 2)
    else:
        cw = sh * ar; box = ((sw - cw) / 2, 0, (sw + cw) / 2, sh)
    return im.resize((max(1, wpx), max(1, hpx)), Image.LANCZOS, box=box)


@functools.lru_cache(None)
def logo_img(width_u):
    import cairosvg
    png = cairosvg.svg2png(url=str(ROOT / "design-system/brand/logo-mono-white.svg"), output_width=P(width_u))
    return Image.open(io.BytesIO(png)).convert("RGBA")


@functools.lru_cache(64)
def round_mask(w, h, r):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
    return m


# ---- drawing on an RGBA canvas
class Canvas:
    def __init__(self, bg):
        self.im = Image.new("RGBA", (P(UW), P(UH)), bg + (255,))

    def put(self, layer, x, y, alpha=1.0, blur=0.0):
        """Paste an RGBA layer with its top-left at pixel (x, y), faded and blurred."""
        if alpha <= 0.003:
            return
        if blur > 0.05:
            pad = int(blur * 3) + 2
            big = Image.new("RGBA", (layer.width + 2 * pad, layer.height + 2 * pad), (0, 0, 0, 0))
            big.paste(layer, (pad, pad)); layer = big.filter(ImageFilter.GaussianBlur(blur)); x -= pad; y -= pad
        if alpha < 0.997:
            layer = layer.copy(); layer.putalpha(layer.getchannel("A").point(lambda a: int(a * alpha)))
        self.im.alpha_composite(layer, (int(round(x)), int(round(y)))) if 0 <= x and 0 <= y else self._paste_clip(layer, x, y)

    def _paste_clip(self, layer, x, y):
        x, y = int(round(x)), int(round(y))
        l, t = max(0, -x), max(0, -y)
        if l >= layer.width or t >= layer.height:
            return
        self.im.alpha_composite(layer.crop((l, t, layer.width, layer.height)), (x + l, y + t))

    def flood(self, colour, shape, box_u, r_u=0):
        """Fill a shape (in units) with a colour: the next shot's field growing from the moving object."""
        d = ImageDraw.Draw(self.im)
        b = [P(v) for v in box_u]
        if shape == "circle":
            d.ellipse(b, fill=colour)
        else:
            d.rounded_rectangle(b, P(r_u), fill=colour)

    def flood_outside(self, colour, box_u, r_u=0):
        m = Image.new("L", self.im.size, 255)
        ImageDraw.Draw(m).rounded_rectangle([P(v) for v in box_u], P(r_u), fill=0)
        self.im.paste(Image.new("RGBA", self.im.size, colour + (255,)), (0, 0), m)


def text_layer(s, f, colour, grad=None):
    asc, desc = f.getmetrics()
    w = int(math.ceil(f.getlength(s))) + 4
    im = Image.new("RGBA", (w, asc + desc + 4), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((2, 2 + asc), s, font=f, fill=colour, anchor="ls")
    if grad:   # the skill's polish: solid in the top half of the letters, fading to a mid grey at the baseline
        top, base = 2 + asc * 0.35, 2 + asc
        g = Image.new("RGBA", im.size, colour + (255,)); d = ImageDraw.Draw(g)
        for y in range(int(top), im.height):
            d.line([(0, y), (w, y)], fill=mix(colour, grad, clamp((y - top) / (base - top)) * 0.75) + (255,))
        g.putalpha(im.getchannel("A")); im = g
    return im


def words(c, text, f, colour, x_u, y_u, lt, t0, align="left", out=None, stagger=0.075, dur=0.6, colours=None):
    """Each word fades up from blurred to sharp with a small rise, and leaves the same way."""
    parts = text.split(" "); sp = f.getlength(" ")
    widths = [f.getlength(w) for w in parts]
    total = sum(widths) + sp * (len(parts) - 1)
    x = P(x_u) - (total / 2 if align == "center" else 0)
    for i, (w, wd) in enumerate(zip(parts, widths)):
        p = eo(seg(lt, t0 + i * stagger, t0 + i * stagger + dur))
        q = eio(seg(lt, out + i * stagger * 0.5, out + i * stagger * 0.5 + 0.45)) if out is not None else 0
        a = p * (1 - q)
        if a > 0.003:
            col = colours[i] if colours else colour
            c.put(text_layer(w, f, col), x - 2, P(y_u) - 2 + P((1 - p) * 10 - q * 6), a, P((1 - p) * 6 + q * 5))
        x += wd + sp
    return total


def big_word(c, w, lt, t0, out, dark):
    """The shot's one word, top left, with the press red full stop that carries the eye."""
    f = font("oswald", 58, 600)
    p = eo(seg(lt, t0, t0 + 0.7)); q = eio(seg(lt, out, out + 0.45)) if out is not None else 0
    col = SALT if dark else INK
    c.put(text_layer(w, f, col, MUTED if dark else None), P(52) - 2, P(46) - 2 + P((1 - p) * 14 - q * 8), p * (1 - q), P((1 - p) * 8 + q * 6))
    p2 = eo(seg(lt, t0 + 0.25, t0 + 0.9))
    c.put(text_layer(".", f, SEAL), P(52) + f.getlength(w) - 2, P(46) - 2 + P((1 - p2) * 14 - q * 8), p2 * (1 - q), P((1 - p2) * 8 + q * 6))
    return 52 + f.getlength(w) / S, 46        # where the full stop sits, in units


def line(c, text, lt, t0, out, dark, y=448):
    words(c, text, font("manrope", 28, 600), SALT if dark else INK, UW / 2, y, lt, t0, "center", out)


@functools.lru_cache(64)
def shadow_layer(w, h, r):
    pad = P(30)
    im = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([pad, pad + P(10), pad + w, pad + h + P(8)], r, fill=INK + (40,))
    return im.filter(ImageFilter.GaussianBlur(P(12))), pad


def card(c, box_u, r_u=16, alpha=1.0, fill=SURF, shadow=True):
    x0, y0, x1, y1 = (P(v) for v in box_u)
    w, h = max(2, x1 - x0), max(2, y1 - y0); r = min(P(r_u), w // 2, h // 2)
    if shadow:
        sh, pad = shadow_layer(w, h, r)
        c.put(sh, x0 - pad, y0 - pad, alpha)
    layer = Image.new("RGBA", (w, h), fill + (255,)); layer.putalpha(round_mask(w, h, r))
    c.put(layer, x0, y0, alpha)


def picture(c, im, box_u, r_u, alpha=1.0, blur_u=0.0):
    x0, y0, x1, y1 = (P(v) for v in box_u)
    w, h = max(2, x1 - x0), max(2, y1 - y0)
    if im.size != (w, h):
        im = im.resize((w, h), Image.LANCZOS)
    im = im.copy(); a = im.getchannel("A")
    from PIL import ImageChops
    im.putalpha(ImageChops.multiply(a, round_mask(w, h, min(P(r_u), w // 2, h // 2))))
    c.put(im, x0, y0, alpha, P(blur_u))


def dot(c, x_u, y_u, r_u=7, colour=SEAL, alpha=1.0):
    if alpha <= 0 or r_u <= 0:
        return
    r = max(1, P(r_u)); layer = Image.new("RGBA", (2 * r + 2, 2 * r + 2), (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse([1, 1, 2 * r + 1, 2 * r + 1], fill=colour + (255,))
    c.put(layer, P(x_u) - r - 1, P(y_u) - r - 1, alpha)


@functools.lru_cache(16)
def glow_layer(colour, r_u, a):
    r = P(r_u); im = Image.new("RGBA", (4 * r, 4 * r), colour + (0,))
    ImageDraw.Draw(im).ellipse([r, r, 3 * r, 3 * r], fill=colour + (a,))
    return im.filter(ImageFilter.GaussianBlur(r * 0.55))


def glow(c, x_u, y_u, r_u, colour, a, alpha=1.0):
    g = glow_layer(colour, r_u, a); c.put(g, P(x_u) - g.width // 2, P(y_u) - g.height // 2, alpha)


def squash(lt, a, b):
    return 1 - 0.08 * math.sin(math.pi * seg(lt, a, b))


def bez(p0, p1, p2, t):
    return tuple((1 - t) ** 2 * a + 2 * (1 - t) * t * b + t * t * cc for a, b, cc in zip(p0, p1, p2))


# ---- shot 1: Messy. (night)
def shot1(c, lt):
    glow(c, 480, 255, 260, SALT, 18)
    sq = seg(lt, 5.9, 6.9); e = eo(sq)
    w, h = lerp(480, 290, e), lerp(270, 290, e); cx, cy = 480, 255
    fl = eo(seg(lt, 6.2, 7.0))
    if fl > 0:
        c.flood(SALT, "rect", (cx - w / 2 - fl * 700, cy - h / 2 - fl * 450, cx + w / 2 + fl * 700, cy + h / 2 + fl * 450), 16 + fl * 80)
    pin = eo(seg(lt, 0.15, 1.2)); s = lerp(0.94, 1.0, pin)
    picture(c, cover_img("glass-rain", P(w * s), P(h * s)), (cx - w * s / 2, cy - h * s / 2, cx + w * s / 2, cy + h * s / 2),
            lerp(14, 16, e), pin, (1 - pin) * 8)
    junk = ["(Official", "Video)", "[4K]", "ft.", "lyrics", "HQ"]
    cols = [PAPER] + [mix(PAPER, DIM, eio(seg(lt, 2.0 + i * 0.35, 2.4 + i * 0.35))) for i in range(len(junk))]
    words(c, "song_title " + " ".join(junk), font("mono", 19), PAPER, 480, 404, lt, 0.9, "center", out=5.1, colours=cols)
    px, py = big_word(c, "Messy", lt, 0.35, 5.5, True)
    # the full stop leaves the word and lands on the thumbnail's right edge, then pushes it square
    if lt >= 5.0:
        m = eo(seg(lt, 5.0, 5.85)); sx, sy = px + 7, py + 50
        x, y = (lerp(sx, cx + 240 + 2, m), lerp(sy, cy, m)) if lt < 5.9 else (cx + w / 2 + 2, cy)
        y -= math.sin(m * math.pi) * 30 if lt < 5.9 else 0
        dot(c, x, y, 7)
    return "night" if fl < 0.5 else "salt"


# ---- shot 2: Square. (salt)
def shot2(c, lt):
    gin = eo(seg(lt, 0.0, 0.6)) * (1 - eio(seg(lt, 2.5, 4.5)))
    if gin > 0:
        layer = Image.new("RGBA", (P(480), P(270)), (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle([0, 0, P(480) - 1, P(270) - 1], P(14), outline=INK + (36,), width=max(1, P(1.5)))
        c.put(layer, P(240), P(120), gin)
    m = eo(seg(lt, 5.8, 7.0))
    cx, cy, s = lerp(480, 330, m), lerp(255, 260, m), lerp(290, 250, m) * squash(lt, 5.5, 5.8)
    box = (cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2)
    card(c, box, 16, eo(seg(lt, 0.0, 0.8)), shadow=True)
    picture(c, cover_img("glass-rain", P(s), P(s)), box, 16)
    u = eo(seg(lt, 6.1, 7.0))
    if u > 0:
        card(c, (490, 135, 490 + 280 * u, 385), 16, min(1, u * 3))
    big_word(c, "Square", lt, 0.2, 5.5, False)
    line(c, "A clean square cover.", lt, 1.0, 5.4, False)
    k = eo(seg(lt, 0.0, 1.0))
    dot(c, lerp(480 + 145 + 2, box[2], k), lerp(255, box[1], k), 7)
    return "salt"


# ---- shot 3: Tagged. (salt)
ROWS = [("TITLE", "Glass Rain"), ("ARTIST", "Example Artist"), ("ALBUM", "Example Album"), ("YEAR", "2024")]


def shot3(c, lt):
    out = eio(seg(lt, 8.2, 8.8))
    a = 1 - out
    card(c, (205, 135, 455, 385), 16, a)
    picture(c, cover_img("glass-rain", P(250), P(250)), (205, 135, 455, 385), 16, a, out * 8)
    card(c, (490, 135, 770, 385), 16, a)
    for i, (k, v) in enumerate(ROWS):
        y = 155 + i * 44; t0 = 0.3 + i * 0.35
        words(c, k, font("mono", 12), INK2, 512, y + 6, lt, t0, out=8.2)
        words(c, v, font("manrope", 21, 600), INK, 600, y, lt, t0 + 0.05, out=8.2)
    words(c, "GENRE", font("mono", 12), INK2, 512, 337, lt, 1.8, out=8.2)
    big_word(c, "Tagged", lt, 0.2, 8.0, False)
    line(c, "Tagged properly.", lt, 1.0, 8.0, False)
    # the red dot travels from the cover's corner and opens into the Genre pill
    f = font("manrope", 19, 700); tw = f.getlength("Electronic") / S
    pill_w, pill_x, pill_cy = tw + 24, 596, 343
    if lt < 2.0:
        dot(c, 455, 135, 7)
    elif lt < 2.8:
        m = eo(seg(lt, 2.0, 2.8)); x, y = bez((455, 135), (560, 150), (pill_x + 16, pill_cy), m)
        dot(c, x, y, 7)
    else:
        o = eo(seg(lt, 2.8, 3.4)); mv = eio(seg(lt, 8.6, 9.6)); fl = eo(seg(lt, 8.9, 9.9))
        if fl > 0:
            c.flood_outside(NIGHT, (480 - lerp(480, 0, fl) - 1, 288 - lerp(270, 0, fl) - 1, 480 + lerp(480, 0, fl) + 1, 288 + lerp(270, 0, fl) + 1), 20 * (1 - fl))
        sq = squash(lt, 8.3, 8.6)
        w = lerp(lerp(14, pill_w, o), BAR_W, mv) * sq; h = lerp(lerp(14, 32, o), 5, mv) * sq
        x0 = lerp(pill_x + 16 - 7 + (pill_x - (pill_x + 9)) * o, 480 - BAR_W / 2, mv)
        cy = lerp(pill_cy, 288.5, mv)
        layer = Image.new("RGBA", (max(2, P(w)), max(2, P(h))), SEAL + (255,)); layer.putalpha(round_mask(layer.width, layer.height, layer.height // 2))
        c.put(layer, P(x0), P(cy - h / 2))
        ta = eo(seg(lt, 3.2, 3.8)) * (1 - seg(lt, 8.6, 8.9))
        if ta > 0:
            c.put(text_layer("Electronic", f, SALT), P(pill_x + 12) - 2, P(pill_cy - 13) - 2, ta, P((1 - ta) * 4))
    return "salt" if lt < 9.4 else "night"


# ---- shot 4: Synced. (night)
LYRICS = ["we drove out past the harbour lights", "the radio found our song again", "every word arrived right on time",
          "and the night kept singing back", "low tide, slow tide, take us home"]
STEPS = [1.0, 3.8, 6.6]
SLOT0, GAP = 228, 72
BAR_W = 520


def shot4(c, lt):
    glow(c, 480, 250, 230, SEAL, 40, eo(seg(lt, 0, 1.2)) * (1 - seg(lt, 7.6, 8.8)))
    glow(c, 480, 215, 170, SALT, 16, eo(seg(lt, 8.2, 9.0)))
    o = sum(eio(seg(lt, s, s + 0.6)) for s in STEPS)
    fade_all = eio(seg(lt, 7.4, 7.9)); shrink = eio(seg(lt, 7.6, 8.3))
    for j, txt in enumerate(LYRICS):
        r = j - o
        if abs(r) > 1.9:
            continue
        k = clamp(abs(r)); size = lerp(40, 26, k); wt = lerp(800, 400, k)
        col = mix(SALT, DARKDIM, k); a = clamp(1.9 - abs(r)) * eo(seg(lt, 0.0, 0.6))
        f = font("manrope", round(size), wt)
        y = SLOT0 + r * GAP + (6 if r > 0 else 0) * k
        cur = j == len(STEPS)
        if cur:
            if shrink > 0:
                s2 = 1 - shrink
                if s2 <= 0.05:
                    a = 0
                else:
                    f = font("manrope", max(4, round(size * s2)), wt)
                    a *= 1 - shrink ** 2
        else:
            a *= 1 - fade_all
        if a > 0.01:
            tw = f.getlength(txt) / S
            layer = text_layer(txt, f, col)
            c.put(layer, P(480 - tw / 2) - 2, P(y - (f.getmetrics()[0] / S) * 0.15) - 2 + P((1 - eo(seg(lt, 0, 0.6))) * 10), a)
        # the bar under the lit line: the old line's full bar rises away, the new one fills
        ba = clamp(1 - abs(r) * 1.6) * eo(seg(lt, 0.0, 0.2))
        if j == 0:
            fill = 1.0
        else:
            st = STEPS[j - 1] + 0.6 if j - 1 < len(STEPS) else 99
            en = STEPS[j] if j < len(STEPS) else 7.6
            fill = seg(lt, st, en)
        if cur and shrink > 0:
            ba *= 1 - shrink
        if not cur:
            ba *= 1 - fade_all
        if ba > 0.01:
            bw = BAR_W if j == 0 else min(BAR_W, font("manrope", 40, 800).getlength(txt) / S + 10)
            if cur and shrink > 0:
                bw *= max(0.02, 1 - shrink)
            by = y + 60
            track = Image.new("RGBA", (P(bw), max(2, P(5))), DARKDIM + (255,)); track.putalpha(round_mask(track.width, track.height, track.height // 2))
            c.put(track, P(480 - bw / 2), P(by), ba * 0.5)
            if fill > 0:
                fw = max(2, P(bw * fill)); bar = Image.new("RGBA", (fw, max(2, P(5))), SEAL + (255,))
                bar.putalpha(round_mask(fw, bar.height, bar.height // 2)); c.put(bar, P(480 - bw / 2), P(by), ba)
    # the lit line shrinks into one red dot, which falls into the sphere of songs
    g = eo(seg(lt, 7.9, 8.3)); mv = eo(seg(lt, 8.3, 8.9))
    if g > 0:
        x, y = bez((480, SLOT0 + 20), (520, 150), (SPHERE_DOT[0], SPHERE_DOT[1]), mv)
        dot(c, x, y, 7 * g if mv < 1 else lerp(7, 5, seg(lt, 8.9, 9.0)))
    sp = eo(seg(lt, 8.3, 9.0))
    if sp > 0:
        sphere(c, DESIGN[3] + lt, lerp(0.6, 1.0, sp), sp)
    big_word(c, "Synced", lt, 0.2, 7.3, True)
    line(c, "Synced lyrics.", lt, 1.0, 7.3, True)
    return "night"


# ---- shot 5: Mixed. (night)
SPHERE_C, SPHERE_R = (480, 215), 92
SPHERE_DOT = (510, 196)
_PTS = []
for _i in range(420):
    _y = 1 - 2 * (_i + .5) / 420; _r = math.sqrt(1 - _y * _y); _th = _i * 2.39996
    _PTS.append((_r * math.cos(_th), _y, _r * math.sin(_th)))
MIXNAMES = ["midnight-drive", "night-arcade", "glass-rain", "harbour-lights", "low-tide"]


def sphere(c, gt, scale=1.0, alpha=1.0, blur=0.0):
    """One dot per song, turning at an even speed."""
    a = gt * 0.35; ca, sa = math.cos(a), math.sin(a); tl = 0.35; ct, st = math.cos(tl), math.sin(tl)
    layer = Image.new("RGBA", (P(2 * SPHERE_R + 20), P(2 * SPHERE_R + 20)), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    o = P(SPHERE_R + 10); R = SPHERE_R * scale
    pts = []
    for x, y, z in _PTS:
        x, z = x * ca + z * sa, -x * sa + z * ca
        y, z = y * ct - z * st, y * st + z * ct
        pts.append((z, x, y))
    for z, x, y in sorted(pts):
        k = (z + 1) / 2; s = P(1.1 + 1.1 * k)
        d.ellipse([o + P(x * R) - s, o + P(y * R) - s, o + P(x * R) + s, o + P(y * R) + s], fill=SALT + (int(50 + 170 * k),))
    c.put(layer, P(SPHERE_C[0]) - o, P(SPHERE_C[1]) - o, alpha, blur)


def cover_box(i, s=None):
    s = s or (96 if i == 2 else 70); x = 480 + (i - 2) * 112
    return (x - s / 2, 388 - s / 2, x + s / 2, 388 + s / 2)


def shot5(c, lt):
    gt = DESIGN[4] + lt
    out = eio(seg(lt, 9.4, 9.9))
    glow(c, 480, 215, 170, SALT, 16, 1 - out)
    fl = eo(seg(lt, 10.2, 11.0))
    if fl > 0:
        c.flood(PAPER, "circle", (480 - 650 * fl, 240 - 650 * fl, 480 + 650 * fl, 240 + 650 * fl))
    sphere(c, gt, 1.0, 1 - out, P(out * 6))
    rnd = random.Random(3)
    for i in range(5):
        p0 = (SPHERE_C[0] + (i - 2) * 22, SPHERE_C[1] + SPHERE_R - 6); bx = cover_box(i)
        p2 = ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2); p1 = (lerp(p0[0], p2[0], 0.3) + (i - 2) * 25, 330)
        for k in range(14):
            e = 1.2 + i * 0.25 + k * 0.12; m = seg(lt, e, e + 1.1)
            if 0 < m < 1:
                x, y = bez(p0, p1, p2, eio(m)); jx = rnd.uniform(-2, 2)
                dot(c, x + jx, y, 1.5, SALT, 0.8 * (1 - m * 0.6))
            else:
                rnd.uniform(-2, 2)
        ca = eo(seg(lt, 2.1 + i * 0.25, 3.5 + i * 0.25))
        if i != 2:
            ca *= 0.55 * (1 - out)
        if i == 2:
            mv = eo(seg(lt, 9.6, 10.6))
            s = lerp(96, 172, mv) * squash(lt, 9.3, 9.6); cx, cy = 480, lerp(388, 240, mv)
            bx = (cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2)
            ph = eo(seg(lt, 9.8, 10.8))
            if ph > 0:   # the phone closes around the cover
                hw, hh = lerp(420, 90, ph), lerp(320, 180, ph)
                phone_body(c, (480 - hw, 240 - hh, 480 + hw, 240 + hh), ph)
            picture(c, cover_img("glass-rain", P(bx[2] - bx[0]), P(bx[3] - bx[1])), bx, lerp(10, 4, mv), ca, (1 - ca) * 6)
        else:
            picture(c, cover_img(MIXNAMES[i], P(70), P(70)), bx, 10, ca, (1 - min(1, ca / 0.55)) * 6)
    # the red dot rides the sphere, then lands on the middle cover's corner
    m = eo(seg(lt, 3.6, 4.6)); mv = eo(seg(lt, 9.6, 10.6))
    s = lerp(96, 172, mv); cy = lerp(388, 240, mv)
    corner = (480 + s / 2, cy - s / 2)
    x, y = bez(SPHERE_DOT, (600, 260), corner, m) if lt < 4.6 else corner
    dot(c, x, y, 5 + 2 * m)
    words(c, "Daily mix 1", font("mono", 12), SALT, 480, 442, lt, 4.4, "center", out=9.3)
    big_word(c, "Mixed", lt, 0.2, 9.3, True)
    line(c, "Daily mixes from what you play.", lt, 1.4, 9.2, True, y=466)
    return "night" if fl < 0.5 else "paper"


# ---- shot 6: Shared. (paper)
PHONE = (390, 60, 570, 420)


def phone_body(c, box_u, alpha=1.0):
    """A built phone: black glass body with a thin bezel."""
    card(c, box_u, 26, alpha, fill=INK, shadow=True)


def phone_screen(c, box_u, scroll, alpha=1.0, blur=0.0):
    im = asset("site/img/listener-home.webp")
    x0, y0, x1, y1 = box_u; iw = x1 - x0 - 12; ih = y1 - y0 - 12
    sw, sh = im.size; vis = sh / 1.15; top = (sh - vis) * scroll
    crop = im.resize((max(2, P(iw)), max(2, P(ih))), Image.LANCZOS, box=(0, top, sw, top + vis))
    picture(c, crop, (x0 + 6, y0 + 6, x1 - 6, y1 - 6), 21, alpha, blur)
    iw2 = min(46, (x1 - x0) * 0.26) / 2; cx = (x0 + x1) / 2
    isl = Image.new("RGBA", (max(2, P(2 * iw2)), max(2, P(12))), INK + (255,)); isl.putalpha(round_mask(isl.width, isl.height, isl.height // 2))
    c.put(isl, P(cx - iw2), P(y0 + 12), alpha)


def float_card(c, box, label, value, cover, alpha):
    card(c, box, 14, alpha)
    x0, y0 = box[0], box[1]
    if alpha > 0.05:
        picture(c, cover_img(cover, P(44), P(44)), (x0 + 10, y0 + 10, x0 + 54, y0 + 54), 8, alpha)
        c.put(text_layer(label, font("mono", 10), INK2), P(x0 + 64) - 2, P(y0 + 13) - 2, alpha)
        c.put(text_layer(value, font("manrope", 16, 700), INK), P(x0 + 64) - 2, P(y0 + 30) - 2, alpha)


def shot6(c, lt):
    mv = eio(seg(lt, 7.4, 8.6))
    # the phone becomes the jobs ring card; the floating cards become the dashboard's other cards
    sq = squash(lt, 7.1, 7.4); pcx, pcy = (PHONE[0] + PHONE[2]) / 2, (PHONE[1] + PHONE[3]) / 2
    ph = (pcx + (PHONE[0] - pcx) * sq, pcy + (PHONE[1] - pcy) * sq, pcx + (PHONE[2] - pcx) * sq, pcy + (PHONE[3] - pcy) * sq)
    pb = tuple(lerp(a, b, mv) for a, b in zip(ph, RING_CARD))
    fl = eo(seg(lt, 7.8, 8.8))
    if fl > 0:
        c.flood(SALT, "circle", (480 - 650 * fl, 240 - 650 * fl, 480 + 650 * fl, 240 + 650 * fl))
    if mv > 0:
        card(c, pb, lerp(26, 16, mv), 1, fill=mix(INK, SURF, eio(seg(lt, 7.6, 8.4))))
    else:
        phone_body(c, ph)
    phone_screen(c, pb, eio(seg(lt, 1.5, 7.0)), 1 - eio(seg(lt, 7.4, 7.9)))
    drift = lt * 1.2
    ina = eo(seg(lt, 1.0, 1.8)); inb = eo(seg(lt, 1.5, 2.3))
    la = (PHONE[0] - 230 - drift - (1 - ina) * -40, 150, PHONE[0] - 30 - drift - (1 - ina) * -40, 214)
    ra = (PHONE[2] + 30 + drift + (1 - inb) * -40, 250, PHONE[2] + 230 + drift + (1 - inb) * -40, 314)
    la = tuple(lerp(a, b, mv) for a, b in zip(la, PLAYS_CARD)); ra = tuple(lerp(a, b, mv) for a, b in zip(ra, BACKUP_CARD))
    ca = 1 - eio(seg(lt, 7.3, 7.7))
    card(c, la, 14, ina); card(c, ra, 14, inb)
    if ca > 0:
        float_card(c, la, "NOW PLAYING", "Glass Rain", "glass-rain", ina * ca)
        float_card(c, ra, "DAILY MIX 1", "25 songs", "night-arcade", inb * ca)
    # the red dot: phone corner -> Now playing card -> top of the jobs ring
    m = eo(seg(lt, 1.6, 2.4)); n = eo(seg(lt, 8.0, 9.0))
    start = (PHONE[2], PHONE[1]); tgt = (la[2] - 16, (la[1] + la[3]) / 2)
    if lt < 8.0:
        x, y = bez(start, (430, 110), tgt, m) if lt < 2.4 else tgt
    else:
        x, y = bez(tgt, (420, 140), (480, RING_C[1] - RING_R), n)
    dot(c, x, y, 7 if lt < 8.0 else lerp(7, 6, n))
    big_word(c, "Shared", lt, 0.2, 7.2, False)
    line(c, "A page for everyone you share with.", lt, 1.2, 7.2, False, y=456)
    return "paper" if fl < 0.5 else "salt"


# ---- shot 7: Watched. (salt)
RING_CARD = (365, 100, 595, 360)
PLAYS_CARD = (135, 150, 335, 320)
BACKUP_CARD = (625, 190, 825, 280)
RING_C, RING_R = (480, 238), 70
BARS = [40, 62, 50, 80, 58, 96, 74]


def ring_value(lt):
    return lerp(6, 11, eio(seg(lt, 0.5, 7.6))) + eio(seg(lt, 8.0, 8.6))


def shot7(c, lt):
    out = eio(seg(lt, 8.4, 9.0)); ra = 1 - eio(seg(lt, 8.6, 9.0))
    card(c, PLAYS_CARD, 16, 1 - out); card(c, BACKUP_CARD, 16, 1 - out); card(c, RING_CARD, 16, ra)
    ci = eo(seg(lt, 0.2, 1.0))
    words(c, "PLAYS THIS WEEK", font("mono", 11), INK2, 153, 166, lt, 0.2, out=8.4)
    words(c, "JOBS TODAY", font("mono", 11), INK2, 385, 116, lt, 0.2, out=8.4)
    words(c, "LAST BACKUP", font("mono", 11), INK2, 643, 206, lt, 0.4, out=8.4)
    for i, h in enumerate(BARS):
        g = eo(seg(lt, 0.8 + i * 0.12, 1.6 + i * 0.12))
        if g > 0.02 and out < 0.98:
            x = 157 + i * 24; hh = h * g
            b = Image.new("RGBA", (P(14), max(2, P(hh))), (SEAL if i == 6 else INK2) + (255,)); b.putalpha(round_mask(b.width, b.height, P(3)))
            c.put(b, P(x), P(300 - hh), 1 - out)
    dot(c, 649, 246, 6, OK, eo(seg(lt, 0.6, 1.2)) * (1 - out))
    words(c, "03:00, ok", font("manrope", 18, 700), INK, 666, 234, lt, 0.7, out=8.4)
    # the ring: counts up, fills, then grows into the press red field
    v = ring_value(lt) / 12; grow = eo(seg(lt, 9.0, 10.0))
    R = lerp(RING_R, 640, grow) * squash(lt, 8.7, 9.0); wdt = 10
    layer = Image.new("RGBA", (P(2 * R + 24), P(2 * R + 24)), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    o = P(R + 12); bb = [o - P(R), o - P(R), o + P(R), o + P(R)]
    if grow > 0:
        d.ellipse(bb, fill=SEAL + (255,))
    else:
        d.arc(bb, 0, 360, fill=INK + (36,), width=P(wdt))
        d.arc(bb, -90, -90 + 360 * v, fill=SEAL + (255,), width=P(wdt))
    c.put(layer, P(RING_C[0]) - o, P(RING_C[1]) - o, 1.0 if grow > 0 else ci)
    if grow == 0:
        a = math.radians(-90 + 360 * v)
        dot(c, RING_C[0] + RING_R * math.cos(a) - (wdt / 2 - 5) * 0, RING_C[1] + RING_R * math.sin(a), 7)
    n = min(12, int(ring_value(lt) + 1e-6))
    ta = ci * (1 - eio(seg(lt, 8.7, 9.0)))
    if ta > 0:
        f = font("manrope", 24, 800); s = "%d of 12" % n
        c.put(text_layer(s, f, INK), P(RING_C[0]) - f.getlength(s) / 2 - 2, P(RING_C[1] - 16) - 2, ta)
    if grow > 0.15:
        dot(c, RING_C[0], RING_C[1], 4 * eo(seg(lt, 9.2, 9.8)), SALT)
    big_word(c, "Watched", lt, 0.2, 8.2, False)
    line(c, "Every job, play and backup at a glance.", lt, 1.2, 8.2, False, y=456)
    return "salt" if grow < 0.5 else "seal"


# ---- shot 8: logo and call to action (press red)
URL = "1maginated.github.io/sonomill"


def shot8(c, lt):
    lg = logo_img(380); lw, lh = lg.width / S, lg.height / S
    lx, ly = (UW - lw) / 2, 150
    mx, my = lx + lh / 2 + 4, ly + lh / 2
    ga = eo(seg(lt, 0.3, 1.5)) * lerp(1, 0.4, eio(seg(lt, 3.0, 4.5)))
    if ga > 0:   # the mark's construction circle and guides
        layer = Image.new("RGBA", (P(UW), P(UH)), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
        sweep = 360 * eo(seg(lt, 0.3, 1.6)); R = 66
        d.arc([P(mx - R), P(my - R), P(mx + R), P(my + R)], -90, -90 + sweep, fill=SALT + (110,), width=max(1, P(0.8)))
        gl = eo(seg(lt, 0.5, 1.5))
        d.line([P(mx - 110 * gl), P(my), P(mx + 110 * gl), P(my)], fill=SALT + (70,), width=max(1, P(0.6)))
        d.line([P(mx), P(my - 80 * gl), P(mx), P(my + 52 * gl)], fill=SALT + (70,), width=max(1, P(0.6)))
        c.put(layer, 0, 0, ga)
    glow(c, UW / 2, ly + lh / 2, 150, SALT, 70, math.sin(math.pi * seg(lt, 1.6, 3.0)) * 0.6)
    p = eo(seg(lt, 1.2, 2.2)); s = lerp(0.97, 1.0, p)
    if p > 0:
        im = lg.resize((max(2, int(lg.width * s)), max(2, int(lg.height * s))), Image.LANCZOS) if s < 0.999 else lg
        c.put(im, P(UW / 2) - im.width / 2, P(ly + lh / 2) - im.height / 2, p, P((1 - p) * 8))
    words(c, "Free and self-hosted, for Navidrome.", font("manrope", 28, 600), SALT, UW / 2, 270, lt, 2.0, "center")
    # the ring's centre becomes the website button
    f = font("mono", 18); uw = f.getlength(URL) / S
    mvd = eo(seg(lt, 0.2, 1.0)); ex = eo(seg(lt, 1.0, 1.8))
    cy = lerp(RING_C[1], 353, mvd)
    hw, hh = lerp(4, uw / 2 + 22, ex), lerp(4, 23, ex)
    b = Image.new("RGBA", (max(2, P(2 * hw)), max(2, P(2 * hh))), SALT + (255,)); b.putalpha(round_mask(b.width, b.height, b.height // 2))
    c.put(b, P(UW / 2 - hw), P(cy - hh))
    n = int(round(len(URL) * seg(lt, 2.1, 3.7)))
    x0 = UW / 2 - uw / 2
    if n:
        c.put(text_layer(URL[:n], f, NIGHT), P(x0) - 2, P(342) - 2)
    if lt >= 1.9 and (lt < 3.7 or (lt - 3.7) % 2.1 < 1.05):   # caret: steady while typing, then blinks
        cx = x0 + f.getlength(URL[:n]) / S + 2
        car = Image.new("RGBA", (max(2, P(2)), P(22)), SEAL + (255,)); c.put(car, P(cx), P(342))
    return "seal"


def events():
    """The beat list the sound is placed on, from the same timings the shots above use (seconds into the ad)."""
    B = DESIGN; ev = []

    def add(name, t):   # t is on the design clock; store it in real seconds
        k = max(i for i in range(8) if B[i] <= t + 1e-9) if t < B[8] else 7
        ev.append({"name": name, "t": round(real_time(k, t - B[k]) if t < B[8] else TOTAL, 3)})
    add("s1.thumb", B[0] + 0.15); add("s1.word", B[0] + 0.35)
    for i in range(6):
        add("s1.junk%d" % i, B[0] + 2.0 + i * 0.35)
    add("s1.dot.leave", B[0] + 5.0); add("s1.dot.land", B[0] + 5.85); add("s1.square", B[0] + 6.9); add("s1.flood", B[0] + 7.0)
    add("s2.word", B[1] + 0.2); add("s2.squash", B[1] + 5.5); add("s2.slide", B[1] + 5.8); add("s2.card", B[1] + 6.3)
    for i in range(4):
        add("s3.row%d" % i, B[2] + 0.3 + i * 0.35)
    add("s3.dot.fly", B[2] + 2.0); add("s3.pill", B[2] + 2.8); add("s3.squash", B[2] + 8.3); add("s3.stretch", B[2] + 8.6)
    add("s3.night", B[2] + 9.9)
    for i, st in enumerate(STEPS):
        add("s4.step%d" % i, B[3] + st)
    add("s4.shrink", B[3] + 7.6); add("s4.dot.fall", B[3] + 8.3); add("s4.dot.land", B[3] + 8.9)
    for i in range(5):
        add("s5.cover%d" % i, B[4] + 2.6 + i * 0.25)
    add("s5.dot.land", B[4] + 4.6); add("s5.squash", B[4] + 9.3); add("s5.cover.move", B[4] + 9.6)
    add("s5.phone", B[4] + 10.8); add("s5.flood", B[4] + 11.0)
    add("s6.card.a", B[5] + 1.0); add("s6.card.b", B[5] + 1.5); add("s6.scroll", B[5] + 1.5); add("s6.dot.land", B[5] + 2.4)
    add("s6.squash", B[5] + 7.1); add("s6.morph", B[5] + 7.4); add("s6.flood", B[5] + 8.8)
    add("s7.ok", B[6] + 0.6)
    for i in range(len(BARS)):
        add("s7.bar%d" % i, B[6] + 0.8 + i * 0.12)
    lt, n = 0.0, int(ring_value(0.0))
    while lt < 8.7:   # one event each time the jobs ring counts up
        if int(ring_value(lt) + 1e-6) > n:
            n = int(ring_value(lt) + 1e-6); add("s7.count%d" % n, B[6] + lt)
        lt += 0.01
    add("s7.squash", B[6] + 8.7); add("s7.grow", B[6] + 9.0); add("reveal", B[7])
    add("s8.circle", B[7] + 0.3); add("s8.button", B[7] + 1.8); add("s8.logo", B[7] + 2.0); add("s8.tagline", B[7] + 2.0)
    add("end", B[8])
    return sorted(ev, key=lambda e: e["t"])


SHOTS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, shot8]
FIELD = {"night": NIGHT, "salt": SALT, "paper": PAPER, "seal": SEAL}
HUD = {"night": (MUTED, SEAL), "salt": (INK2, SEAL), "paper": (INK2, SEAL), "seal": (SALT, SALT)}


def hud(c, t, field):
    """The broadcast frame: it never moves while everything inside it does."""
    fg, fill = HUD[field]; a = eo(seg(t, 0.0, 0.5))
    layer = Image.new("RGBA", (P(UW), P(UH)), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    m, L, w = 22, 16, max(1, P(0.7))
    for x, y, sx, sy in [(m, m, 1, 1), (UW - m, m, -1, 1), (m, UH - m, 1, -1), (UW - m, UH - m, -1, -1)]:
        d.line([P(x), P(y), P(x + sx * L), P(y)], fill=fg + (255,), width=w)
        d.line([P(x), P(y), P(x), P(y + sy * L)], fill=fg + (255,), width=w)
    f = font("mono", 11)
    n = next(i for i in range(8) if t < BEATS[i + 1] or i == 7) + 1
    d.text((P(m + 24), P(m + 2)), "sonomill / promo", font=f, fill=fg + (255,))
    lab = "%02d / 08" % n
    d.text((P(UW - m - 24) - f.getlength(lab), P(m + 2)), lab, font=f, fill=fg + (255,))
    secs = int(t); fr = int((t - secs) * FPS)
    tc = "00:%02d:%02d:%02d" % (secs // 60, secs % 60, fr)
    d.text((P(m + 24), P(UH - m - 14)), tc, font=f, fill=fg + (255,))
    spec = "1920 x 1080 / %d fps" % FPS
    d.text((P(UW - m - 24) - f.getlength(spec), P(UH - m - 14)), spec, font=f, fill=fg + (255,))
    y = P(UH - m - 14) + P(6); x0 = P(m + 24) + f.getlength("00:00:00:00") + P(16); x1 = P(UW - m - 24) - f.getlength(spec) - P(16)
    d.line([x0, y, x1, y], fill=fg + (110,), width=w)
    d.line([x0, y, x0 + (x1 - x0) * clamp(t / TOTAL), y], fill=fill + (255,), width=max(1, P(1.4)))
    c.put(layer, 0, 0, a)


START_FIELD = ["night", "salt", "salt", "night", "night", "paper", "salt", "seal"]


def render_at(t):
    t = clamp(t, 0, TOTAL - 1e-4)
    k = next(i for i in range(8) if t < BEATS[i + 1])
    c = Canvas(FIELD[START_FIELD[k]])
    field = SHOTS[k](c, design_time(k, t - BEATS[k]))
    # one slow camera push through the whole ad, easing to a stop before the end card
    z = 1 + 0.05 * eo(clamp(t / (BEATS[7] + 0.7)))
    im = c.im
    if z > 1.0005:
        W, H = im.size; w, h = W / z, H / z
        im = im.resize((W, H), Image.BICUBIC, box=((W - w) / 2, (H - h) / 2, (W + w) / 2, (H + h) / 2))
    c.im = im
    hud(c, t, field)
    return c.im.convert("RGB")


SUB = 1


def render_blur(t):
    if SUB <= 1:
        return render_at(t)
    import numpy as np
    acc = None
    for k in range(SUB):
        a = np.asarray(render_at(t + (k / SUB - 0.25) * 0.5 / FPS), dtype=np.float32)
        acc = a if acc is None else acc + a
    return Image.fromarray((acc / SUB + 0.5).astype("uint8"))


def _frame(i):
    return render_blur(i / FPS).tobytes()


def main(argv):
    global S, FPS, SUB
    if "--sub" in argv:
        SUB = int(argv[argv.index("--sub") + 1])
    if "--scale" in argv:
        S = float(argv[argv.index("--scale") + 1])
    if "--fps" in argv:
        FPS = int(argv[argv.index("--fps") + 1])
    if argv[0] == "events":
        Path(argv[1]).write_text(json.dumps(events(), indent=1))
        return
    if argv[0] == "stills":
        out = Path(argv[1]); out.mkdir(parents=True, exist_ok=True)
        rest = argv[2:]
        for j, a in enumerate(rest):
            if a.startswith("--") or (j and rest[j - 1].startswith("--")):
                continue
            try:
                t = float(a)
            except ValueError:
                continue
            render_blur(t).save(out / ("t%05.2f.png" % t))
        return
    if argv[0] == "video":
        dst = argv[1]
        t0 = float(argv[argv.index("--from") + 1]) if "--from" in argv else 0
        t1 = float(argv[argv.index("--to") + 1]) if "--to" in argv else TOTAL
        W, H = P(UW), P(UH)
        cmd = [os.environ.get("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "16",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst]
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        frames = range(int(t0 * FPS), int(t1 * FPS))
        from multiprocessing import Pool
        with Pool(os.cpu_count(), initializer=_init, initargs=(S, FPS, SUB)) as pool:
            for i, b in enumerate(pool.imap(_frame, frames, chunksize=4)):
                ff.stdin.write(b)
                if i % 100 == 0:
                    print("frame %d / %d" % (i, len(frames)), flush=True)
        ff.stdin.close(); ff.wait()
        print("wrote", dst)


def _init(s, fps, sub):
    global S, FPS, SUB
    S, FPS, SUB = s, fps, sub


if __name__ == "__main__":
    main(sys.argv[1:])
