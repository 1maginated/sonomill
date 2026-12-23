r"""Draw the listener page's built-in wallpapers (roadmap 59 part 2, 21 Dec 2026).

Five drawings in Sonomill's own style (design-system/docs/BRAND.md: flat shapes, halftone, fine lines, the mark's tilted
planet ring), so the wallpaper-colour tokens (26) have something designed to take from. Two come in two colourways:

  orbit-night, orbit-paper   ink or paper: a tilted ring (-18 degrees, thicker at the front like the mark's) round a sun disc, with a
                             halftone field fading across the corner
  groove-kiln, groove-rose   warm red or pink: a record's grooves running off the edge, a halftone sun and the label's small disc

Three replaced the first built-in pictures on 22 Dec 2026 and keep their names and colours:

  dusk    the sun going down in steps, over a sea drawn as one line screen
  fern    a great frond with its rows of spore dots, another behind it against the light
  city    a city's streets, windows and river from straight above at night; the halftone is the lights

A phone shows only the middle third or so of the width, so each has its subject there.

Everything is drawn from distance fields with numpy, so edges are smooth at any size and the same script always gives
the same pictures. Orbit and Groove use the brand palette (design-system/DESIGN.md), as illustration, not app chrome.

    python tools/wallpapers.py                 writes sonoweb/static/wall/<name>.jpg (1920 x 1200) and the small copy
                                               the picker shows, wall/thumb/<name>.jpg (384 x 240)
    python tools/wallpapers.py --size 640x400 --out /tmp/walls   smaller copies somewhere else, for a quick look
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sonoweb" / "static" / "wall"
W, H = 1920, 1200
THUMB = (384, 240)


# ---- colour --------------------------------------------------------------------------------------------------------
def oklch(L, C, h):
    """sRGB (0-1 floats) for an oklch colour, as written in design-system/DESIGN.md (L in %)."""
    L = L / 100.0
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    lin = (4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
           -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
           -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_)
    enc = [12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in lin]
    return np.array([min(1.0, max(0.0, c)) for c in enc], dtype=np.float32)


PAL = {
    "night": oklch(18.2, 0.000, 0), "clay": oklch(27.0, 0.093, 16), "kiln": oklch(49.1, 0.189, 21),
    "seal": oklch(64.7, 0.240, 20), "rose3": oklch(70.4, 0.191, 14), "rose2": oklch(79.4, 0.122, 11),
    "paper": oklch(86.7, 0.059, 12), "salt": oklch(94.6, 0.007, 89), "ink": oklch(20.4, 0.003, 17),
}


def hexc(s):
    return np.array([int(s[i:i + 2], 16) / 255 for i in (1, 3, 5)], dtype=np.float32)


# Dusk, Fern and Night city keep the colours of the pictures they replaced (22 Dec 2026), read from those pictures.
DUSK = {"navy": hexc("#1c1f38"), "indigo": hexc("#30316a"), "mauve": hexc("#6d4c69"), "clay": hexc("#a96a63"),
        "coral": hexc("#ee7f70"), "amber": hexc("#e79a72")}
FERN = {"deep": hexc("#1d352b"), "pine": hexc("#2f5443"), "moss": hexc("#557a62"), "sage": hexc("#8fae90"),
        "mist": hexc("#c3d6bf"), "pale": hexc("#dde8d6")}
CITY = {"night": hexc("#120f20"), "plum": hexc("#26122e"), "amber": hexc("#dc9440"), "magenta": hexc("#e0399b"),
        "blue": hexc("#3f6fe3"), "violet": hexc("#6f45cf"), "lamp": hexc("#f6cf97")}


# ---- drawing helpers (pixel units; coverage from signed distance, 1 px soft edge) ----------------------------------
class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.s = min(w, h) / 1600.0                        # design units: 1600 = the short side
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        self.x, self.y = x + 0.5, y + 0.5
        self.img = np.zeros((h, w, 3), dtype=np.float32)

    def u(self, v):
        return v * self.s

    def pt(self, fx, fy):
        """A point given as fractions of the width and height."""
        return fx * self.w, fy * self.h

    def fill(self, colour):
        self.img[:] = colour

    def mix(self, colour, cover):
        cover = np.clip(cover, 0, 1)[..., None]
        self.img = self.img * (1 - cover) + np.asarray(colour, dtype=np.float32) * cover

    def gradient(self, c0, c1, angle_deg, a0=0.0, a1=1.0):
        """Linear gradient across the picture along angle_deg (0 = left to right)."""
        t = math.radians(angle_deg)
        dx, dy = math.cos(t), math.sin(t)
        proj = (self.x - self.w / 2) * dx + (self.y - self.h / 2) * dy
        half = abs(self.w / 2 * dx) + abs(self.h / 2 * dy)
        k = np.clip((proj / half + 1) / 2, 0, 1)
        k = np.clip((k - a0) / max(1e-6, a1 - a0), 0, 1)
        k = k * k * (3 - 2 * k)
        self.img = np.asarray(c0)[None, None, :] * (1 - k[..., None]) + np.asarray(c1)[None, None, :] * k[..., None]

    def glow(self, colour, cx, cy, r, strength):
        d = np.hypot(self.x - cx, self.y - cy) / r
        self.mix(colour, strength * np.exp(-d * d))

    def disc(self, cx, cy, r):
        return np.clip(r - np.hypot(self.x - cx, self.y - cy) + 0.5, 0, 1)

    def ring(self, cx, cy, a, b, tilt_deg, front, back):
        """A tilted elliptical ring, `front` px thick at its lower edge and `back` px at its upper edge (the mark's
        depth cue). Distance to the ellipse is the usual first-order estimate (q - 1) / |grad q|."""
        t = math.radians(tilt_deg)
        dx, dy = self.x - cx, self.y - cy
        xr = dx * math.cos(t) + dy * math.sin(t)
        yr = -dx * math.sin(t) + dy * math.cos(t)
        q = np.sqrt((xr / a) ** 2 + (yr / b) ** 2) + 1e-6
        g = np.sqrt((xr / a ** 2) ** 2 + (yr / b ** 2) ** 2) / q + 1e-9
        dist = np.abs(q - 1) / g
        side = np.clip(yr / b, -1, 1)                        # -1 top (behind), +1 bottom (front)
        width = back + (front - back) * (side + 1) / 2
        return np.clip(width / 2 - dist + 0.5, 0, 1)

    def halftone(self, density, pitch, angle_deg=15, rmax=0.48):
        """Coverage of round halftone dots on a grid turned angle_deg; density (0-1 per pixel) sets each dot's area."""
        t = math.radians(angle_deg)
        u = self.x * math.cos(t) + self.y * math.sin(t)
        v = -self.x * math.sin(t) + self.y * math.cos(t)
        cu = (np.floor(u / pitch) + 0.5) * pitch
        cv = (np.floor(v / pitch) + 0.5) * pitch
        d = np.hypot(u - cu, v - cv)
        r = rmax * pitch * np.sqrt(np.clip(density, 0, 1))
        return np.clip(r - d + 0.5, 0, 1)

    def grooves(self, cx, cy, r0, r1, gap, line):
        """Concentric record grooves from radius r0 to r1."""
        r = np.hypot(self.x - cx, self.y - cy)
        m = np.mod(r - r0, gap)
        d = np.minimum(m, gap - m)
        inside = np.clip(r - r0 + 0.5, 0, 1) * np.clip(r1 - r + 0.5, 0, 1)
        return np.clip(line / 2 - d + 0.5, 0, 1) * inside

    def screen(self, density, pitch, angle_deg, rmax):
        """halftone() that leaves the paper clean where density is 0 (no speck in the middle of an empty cell)."""
        return self.halftone(density, pitch, angle_deg, rmax) * np.clip(density * 60, 0, 1)

    def dot(self, colour, cx, cy, r):
        """A small disc, painted only where it is (hundreds of them on one drawing)."""
        xa, xb = int(max(0, cx - r - 1)), int(min(self.w, cx + r + 2))
        ya, yb = int(max(0, cy - r - 1)), int(min(self.h, cy + r + 2))
        if xa < xb and ya < yb:
            k = np.clip(r - np.hypot(self.x[ya:yb, xa:xb] - cx, self.y[ya:yb, xa:xb] - cy) + 0.5, 0, 1)[..., None]
            self.img[ya:yb, xa:xb] = self.img[ya:yb, xa:xb] * (1 - k) + colour * k

    def stroke(self, pts, radii):
        """Coverage of a line through pts (pixels) whose half-width runs through radii: stems, leaves, fine lines."""
        cover = np.zeros((self.h, self.w), dtype=np.float32)
        for (x0, y0), (x1, y1), r0, r1 in zip(pts[:-1], pts[1:], radii[:-1], radii[1:]):
            pad = max(r0, r1) + 1.5
            xa, xb = int(max(0, min(x0, x1) - pad)), int(min(self.w, max(x0, x1) + pad + 1))
            ya, yb = int(max(0, min(y0, y1) - pad)), int(min(self.h, max(y0, y1) + pad + 1))
            if xa >= xb or ya >= yb:
                continue
            x, y = self.x[ya:yb, xa:xb], self.y[ya:yb, xa:xb]
            dx, dy = x1 - x0, y1 - y0
            k = np.clip(((x - x0) * dx + (y - y0) * dy) / max(1e-6, dx * dx + dy * dy), 0, 1)
            d = np.hypot(x - x0 - k * dx, y - y0 - k * dy)
            part = np.clip(r0 + (r1 - r0) * k - d + 0.5, 0, 1)
            cover[ya:yb, xa:xb] = np.maximum(cover[ya:yb, xa:xb], part)
        return cover

    def save(self, path):
        rgb = np.clip(self.img * 255 + 0.5, 0, 255).astype(np.uint8)
        Image.fromarray(rgb, "RGB").save(path, "JPEG", quality=82, optimize=True, progressive=True)


# ---- the drawings --------------------------------------------------------------------------------------------------
def orbit(c, ground0, ground1, ring, sun, dots, glow):
    c.gradient(ground0, ground1, 115)
    sx, sy = c.pt(0.62, 0.44)
    c.glow(glow, sx, sy, c.u(900), 0.55)
    # halftone field fading in from the lower left corner
    fx, fy = c.pt(0.0, 1.0)
    dens = np.clip(1.15 - np.hypot(c.x - fx, c.y - fy) / c.u(1500), 0, 1) ** 1.6
    c.mix(dots, 0.85 * c.halftone(dens, c.u(22)))
    # the sun disc, then the ring passing behind it at the top and in front at the bottom
    r = c.u(260)
    back = c.ring(sx, sy, c.u(780), c.u(250), -18, c.u(34), c.u(12))
    t = math.radians(-18)
    yr = -(c.x - sx) * math.sin(t) + (c.y - sy) * math.cos(t)
    c.mix(ring, back * (yr < 0))
    c.mix(sun, c.disc(sx, sy, r))
    c.mix(ring, back * (yr >= 0))
    # a second, fainter orbit further out
    c.mix(ring, 0.35 * c.ring(sx, sy, c.u(1250), c.u(420), -18, c.u(8), c.u(3)))


def groove(c, ground0, ground1, lines, sun, dots, label):
    c.gradient(ground0, ground1, 70)
    gx, gy = c.pt(0.08, 0.92)                            # the record's centre sits off the lower-left corner
    reach = math.hypot(c.w, c.h)
    c.mix(lines, 0.55 * c.grooves(gx, gy, c.u(420), reach, c.u(38), c.u(3.0)))
    c.mix(lines, 0.9 * c.grooves(gx, gy, c.u(380), c.u(395), c.u(30), c.u(9)))
    c.mix(label, c.disc(gx, gy, c.u(300)))
    c.mix(ground0, c.disc(gx, gy, c.u(26)))               # the spindle hole
    sx, sy = c.pt(0.74, 0.30)
    d = np.hypot(c.x - sx, c.y - sy) / c.u(420)
    c.mix(dots, 0.9 * c.halftone(np.clip(1.25 - d, 0, 1) ** 0.9, c.u(20), angle_deg=45))
    c.mix(sun, c.disc(sx, sy, c.u(170)))


def dusk(c, p):
    """The sun going down, photographed again and again on one plate: each earlier sun a flat disc in the colour the sky
    had then, the last one half under. The sea is one line screen that swells where the light falls on it."""
    hy = 0.655 * c.h
    c.gradient(p["indigo"], p["mauve"], 90, 0.05, 0.75)
    sx, r = 0.575 * c.w, c.u(390)
    sky = np.clip(hy - c.y + 0.5, 0, 1)
    d = np.hypot((c.x - sx) / 1.9, c.y - hy) / c.u(760)      # the glow is printed, not blurred: dots growing to the sun
    c.mix(p["clay"], sky * c.screen(np.clip(1.13 - d, 0, 1) ** 1.4 - 0.03, c.u(20), 45, 0.66))
    steps = 6
    for i in range(steps):                                 # earlier to later, up on the left to down on the right
        k = i / (steps - 1)
        x, y = sx - c.u(1150) * (1 - k), hy - c.u(900) * (1 - k ** 1.7)
        disc = sky * c.disc(x, y, r)
        tone = p["mauve"] * (1 - k) + p["coral"] * k
        c.mix(tone, disc * (0.30 + 0.70 * k ** 1.5))
        edge = np.clip(c.u(3) / 2 - np.abs(np.hypot(c.x - x, c.y - y) - r) + 0.5, 0, 1)
        c.mix(p["amber"], sky * edge * (0.35 + 0.4 * k) * (k < 1))
    c.mix(p["navy"], 1 - sky)
    y, i = hy + c.u(16), 0
    while y < c.h + c.u(40):
        k = (y - hy) / (c.h - hy)
        sway = c.u(46) * math.sin(i * 1.9) * (0.3 + k)
        light = np.exp(-(((c.x - sx - sway) / (r * (0.60 + 0.45 * k))) ** 2)) * (1 - 0.45 * k)
        gap = c.u(17 + 25 * k)
        dist = np.abs(c.y - y - c.u(5) * k * np.sin(c.x / c.u(170) + i * 1.3))
        half = c.u(1.1) + gap * 0.32 * light
        cover = np.clip(half - dist + 0.5, 0, 1)
        k3 = np.clip(light * 1.6, 0, 1)[..., None]
        tone = (p["indigo"] * 1.25) * (1 - k3) + p["coral"] * k3
        c.img = c.img * (1 - cover[..., None]) + tone * cover[..., None]
        y += gap
        i += 1


def frond(c, spine, leaf, count, fill, vein, sori=None, first=0.10, lean=62):
    """A fern frond: leaves in pairs along spine (a function of 0-1 giving a point in pixels), longest a third of the way
    up. sori: colour of the two rows of spore dots a fern carries under each leaf (the halftone of this drawing)."""
    n = 60
    stem = [spine(j / n) for j in range(n + 1)]
    for i in range(count):
        t = first + (1 - first) * (i / count) ** 0.92
        x, y = spine(t)
        x2, y2 = spine(min(1.0, t + 0.01))
        x1, y1 = spine(t - 0.01)
        along = math.atan2(y2 - y1, x2 - x1)
        k = (t - first) / (1 - first)
        size = leaf * min(1.0, 0.55 + 1.6 * k) * (1 - k ** 1.6) ** 0.9 + c.u(8)
        for side in (-1, 1):
            a0 = along + side * math.radians(lean + 14 * (1 - k))
            pts, m = [(x, y)], 30
            for j in range(m):                               # each leaf curves gently towards the tip of the frond
                a = a0 - side * math.radians(26) * (j / m)
                pts.append((pts[-1][0] + math.cos(a) * size / m, pts[-1][1] + math.sin(a) * size / m))
            wide = min(size * 0.105, leaf * 0.085)
            rad = [wide * (0.18 + 0.82 * math.sin(math.pi / 2 * min(1.0, 3.4 * j / m)) ** 1.3)
                   * (1 - (j / m) ** 2.4) ** 0.9 + 0.2 for j in range(m + 1)]
            c.mix(fill, c.stroke(pts, rad))
            c.mix(vein, 0.75 * c.stroke(pts[:-1], [c.u(1.5) * (1 - 0.6 * j / m) for j in range(m)]))
            if sori is not None and size > c.u(120):
                for q in np.arange(0.14, 0.84, c.u(27) / size):
                    j = int(q * m)
                    f = q * m - j
                    px = pts[j][0] + (pts[j + 1][0] - pts[j][0]) * f
                    py = pts[j][1] + (pts[j + 1][1] - pts[j][1]) * f
                    a = math.atan2(pts[j + 1][1] - pts[j][1], pts[j + 1][0] - pts[j][0]) + math.pi / 2
                    w = rad[j] + (rad[j + 1] - rad[j]) * f
                    for s in (-1, 1):
                        ox, oy = px + s * math.cos(a) * w * 0.52, py + s * math.sin(a) * w * 0.52
                        c.dot(sori, ox, oy, min(w * 0.19, c.u(9)))
    c.mix(fill, c.stroke(stem, [c.u(9) * (1 - 0.8 * j / n) for j in range(n + 1)]))
    c.mix(vein, c.stroke(stem, [c.u(2.6) * (1 - 0.7 * j / n) for j in range(n + 1)]))


def fern(c, p):
    """Under the ferns: one great frond across the picture seen from below, spore dots and all, and the shadow of
    another behind it against the light."""
    def bez(*pts):
        q = [c.pt(*a) for a in pts]
        return lambda t: tuple((1 - t) ** 3 * q[0][i] + 3 * (1 - t) ** 2 * t * q[1][i] + 3 * (1 - t) * t * t * q[2][i]
                               + t ** 3 * q[3][i] for i in (0, 1))
    c.gradient(p["mist"], p["sage"], 60)
    d = np.hypot(c.x - 0.30 * c.w, c.y + 0.05 * c.h) / c.u(1250)
    c.mix(p["pale"], c.screen(np.clip(1.05 - d, 0, 1) ** 1.2 - 0.03, c.u(24), 30, 0.6))
    frond(c, bez((1.04, 1.16), (1.00, 0.62), (0.80, 0.20), (0.36, -0.04)), c.u(720), 20, p["sage"] * 0.93, p["mist"])
    frond(c, bez((-0.10, 1.10), (0.16, 0.70), (0.50, 0.50), (0.99, 0.56)), c.u(800), 23, p["pine"], p["moss"],
          p["sage"] * 0.72 + p["moss"] * 0.28)


def noise(i, j, seed):
    """A steady pseudo-random number (0-1) for whole-number cells, the same on every machine."""
    i, j = i.astype(np.int64), j.astype(np.int64)
    n = (i * 374761393 + j * 668265263 + seed * 1274126177) & 0x7FFFFFFF
    n = ((n ^ (n >> 13)) * 1103515245 + 12345) & 0x7FFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF).astype(np.float32) / 65535


def city(c, p):
    """The city straight down from a plane at night. The halftone is the lights themselves: lamps along the streets,
    windows in the blocks, biggest downtown and thinning out to nothing; a river cuts through, two roads run as long
    exposures."""
    c.gradient(p["night"], p["plum"], 60)
    t = math.radians(-18)                                   # the mark's tilt
    ox, oy = c.pt(0.60, 0.44)                              # downtown
    pitch = c.u(23)
    u = ((c.x - ox) * math.cos(t) + (c.y - oy) * math.sin(t)) / pitch
    v = (-(c.x - ox) * math.sin(t) + (c.y - oy) * math.cos(t)) / pitch
    i, j = np.floor(u), np.floor(v)
    d = np.hypot(u - i - 0.5, v - j - 0.5) * pitch

    def bank(x):                                           # the river's middle line, as a height for each x
        q = x / c.h
        return c.h * (0.74 - 0.30 * np.sin(q * 2.5 + 0.35) + 0.07 * np.sin(q * 5.3 + 1.0))

    def off(x, y):
        slope = (bank(x + 2) - bank(x - 2)) / 4
        return (y - bank(x)) / np.sqrt(1 + slope ** 2)

    # every light sits at the middle of its cell, so a cell is on or off as a whole
    lx = ox + ((i + 0.5) * math.cos(t) - (j + 0.5) * math.sin(t)) * pitch
    ly = oy + ((i + 0.5) * math.sin(t) + (j + 0.5) * math.cos(t)) * pitch
    wide = c.u(92)
    c.mix(p["blue"] * 0.28 + p["night"] * 0.5, np.clip(wide - np.abs(off(c.x, c.y)) + 0.5, 0, 1))
    far = np.hypot((lx - ox) / 1.25, ly - oy) / c.u(1150)
    town = np.clip(1.12 - far, 0, 1)
    av, st = np.mod(i, 8) == 0, np.mod(j, 6) == 0
    n0, n1 = noise(i, j, 1), noise(np.floor(i / 8), np.floor(j / 6), 2)
    n2 = noise(np.floor(i / 16), np.floor(j / 12), 3)
    windows = np.where(n0 < town * (0.25 + 0.95 * n1), 0.10 + 0.33 * town * n1, 0)
    r = np.where(av | st, 0.15 + 0.20 * town, windows) * pitch
    wet = np.abs(off(lx, ly)) < wide + c.u(16)
    r = np.where(wet & ~(np.mod(i, 16) == 0), 0, r)         # only every other avenue has a bridge
    r = np.where(np.abs(off(lx, ly) + c.u(157)) < c.u(24), 0, r)     # and the river road keeps its own strip
    tone = np.where((n2 < 0.38)[..., None], p["magenta"], np.where((n2 < 0.7)[..., None], p["blue"], p["violet"]))
    tone = np.where((av | st | (n0 < 0.06))[..., None], p["amber"], tone)
    cover = np.clip(r - d + 0.5, 0, 1) * (r > 0) * np.clip(0.35 + town * 1.1, 0, 1)
    c.img = c.img + (tone - c.img) * cover[..., None]
    for gap, colour, w in ((c.u(150), p["lamp"], c.u(5)), (c.u(164), p["magenta"], c.u(5))):   # the river road
        c.mix(colour, np.clip(w / 2 - np.abs(off(c.x, c.y) + gap) + 0.5, 0, 1))


WALLS = {
    "dusk": (dusk, dict(p=DUSK)), "fern": (fern, dict(p=FERN)), "city": (city, dict(p=CITY)),
    "orbit-night": (orbit, dict(ground0=PAL["night"] * 0.8, ground1=PAL["night"] * 1.25, ring=PAL["salt"], sun=PAL["seal"],
                                dots=PAL["night"] * 3.0, glow=PAL["night"] * 1.9)),
    "orbit-paper": (orbit, dict(ground0=PAL["salt"], ground1=PAL["paper"], ring=PAL["ink"], sun=PAL["seal"],
                                dots=PAL["rose2"], glow=PAL["salt"])),
    "groove-kiln": (groove, dict(ground0=PAL["clay"], ground1=PAL["kiln"], lines=PAL["rose2"], sun=PAL["salt"],
                                 dots=PAL["rose3"], label=PAL["night"])),
    "groove-rose": (groove, dict(ground0=PAL["paper"], ground1=PAL["rose2"], lines=PAL["clay"], sun=PAL["seal"],
                                 dots=PAL["kiln"], label=PAL["ink"])),
}


def draw(name, w=W, h=H):
    fn, kw = WALLS[name]
    c = Canvas(w, h)
    fn(c, **{k: v if isinstance(v, dict) else np.clip(v, 0, 1) for k, v in kw.items()})
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--size", default="%dx%d" % (W, H))
    ap.add_argument("names", nargs="*", help="which ones (default: all)")
    a = ap.parse_args(argv)
    w, h = (int(v) for v in a.size.lower().split("x"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in a.names or WALLS:
        if name not in WALLS:
            print("unknown wallpaper: %s" % name, file=sys.stderr)
            return 2
        c = draw(name, w, h)
        c.save(out / (name + ".jpg"))
        print("wrote %s" % (out / (name + ".jpg")))
        if a.size == "%dx%d" % (W, H):                       # the picker's thumbnail, drawn small rather than shrunk
            (out / "thumb").mkdir(exist_ok=True)
            draw(name, THUMB[0], THUMB[1]).save(out / "thumb" / (name + ".jpg"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
