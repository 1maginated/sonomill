r"""Draw the listener page's built-in wallpapers (roadmap 59 part 2, 21 Dec 2026).

Two drawings in Sonomill's own style (design-system/docs/BRAND.md: the press palette, halftone, the mark's tilted
planet ring), each in two colourways, so the wallpaper-colour tokens (26) have something designed to take from:

  orbit-night, orbit-paper   ink or paper: a tilted ring (-18 degrees, thicker at the front like the mark's) round a sun disc, with a
                             halftone field fading across the corner
  groove-kiln, groove-rose   warm red or pink: a record's grooves running off the edge, a halftone sun and the label's small disc

Everything is drawn from distance fields with numpy, so edges are smooth at any size and the same script always gives
the same pictures. Colours are the brand palette (design-system/DESIGN.md), used here as illustration, not app chrome.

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


WALLS = {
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
    fn(c, **{k: np.clip(v, 0, 1) for k, v in kw.items()})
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
