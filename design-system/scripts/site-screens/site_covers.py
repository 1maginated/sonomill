"""Invented album covers for the website mockups (design-system/brand/invented-covers/*.webp). No real artwork.
Run: python design-system/scripts/site-screens/site_covers.py  (needs Pillow and fontTools)
Each cover is a fictional release: a horizon, a gradient mesh, a duotone grain field or a bold shape, with grain on top,
so the player and library mockups read like a real music app."""
from pathlib import Path
import io, math, random
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "design-system" / "brand" / "invented-covers"; OUT.mkdir(parents=True, exist_ok=True)
S = 480


def font(size):
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont
    f = instantiateVariableFont(TTFont(ROOT / "site" / "fonts" / "Oswald-var.woff2"), {"wght": 600})
    f.flavor = None
    b = io.BytesIO(); f.save(b); b.seek(0)
    return ImageFont.truetype(b, size)


def grain(im, amt=18, seed=0):
    random.seed(seed)
    n = Image.effect_noise((S, S), amt).convert("L")
    return ImageChops.overlay(im, Image.merge("RGB", (n, n, n)).point(lambda v: 128 + (v - 128) // 2))


def mesh(cols, seed):
    random.seed(seed); im = Image.new("RGB", (S, S), cols[0]); d = ImageDraw.Draw(im)
    for c in cols[1:] * 2:
        r = random.randint(120, 260); x, y = random.randint(0, S), random.randint(0, S)
        d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    return im.filter(ImageFilter.GaussianBlur(70))


def horizon(sky, sun, ground, seed):
    im = Image.new("RGB", (S, S)); d = ImageDraw.Draw(im)
    for y in range(S):
        t = y / S; c = tuple(int(sky[0][i] + (sky[1][i] - sky[0][i]) * t) for i in range(3)); d.line((0, y, S, y), fill=c)
    d.ellipse((S * .3, S * .38, S * .7, S * .78), fill=sun)
    im = im.filter(ImageFilter.GaussianBlur(2)); d = ImageDraw.Draw(im)
    d.rectangle((0, S * .62, S, S), fill=ground)
    for k in range(9):
        y = S * .62 + k * k * 2.2; d.line((0, y, S, y), fill=tuple(min(255, v + 25) for v in ground), width=1)
    return im


def shape(bg, fg, kind, seed):
    im = Image.new("RGB", (S, S), bg); d = ImageDraw.Draw(im)
    if kind == "rings":
        for r in range(220, 20, -28): d.ellipse((S / 2 - r, S / 2 - r, S / 2 + r, S / 2 + r), outline=fg, width=6)
    elif kind == "bars":
        random.seed(seed)
        for i in range(24):
            h = random.randint(40, 300); x = 30 + i * 18; d.rectangle((x, S - 60 - h, x + 9, S - 60), fill=fg)
    elif kind == "split":
        d.polygon([(0, S), (S, 0), (S, S)], fill=fg)
    return im


COVERS = [
    ("glass-rain", lambda: grain(horizon(((32, 55, 90), (208, 34, 41)), (245, 200, 160), (23, 22, 22), 1), 22, 1), "GLASS RAIN"),
    ("low-tide", lambda: grain(mesh([(12, 40, 64), (40, 120, 150), (230, 200, 160)], 2), 20, 2), None),
    ("night-arcade", lambda: grain(mesh([(20, 12, 40), (200, 40, 120), (60, 40, 200)], 3), 24, 3), "NIGHT ARCADE"),
    ("paper-moons", lambda: grain(shape((236, 232, 222), (30, 30, 30), "rings", 4), 14, 4), None),
    ("harbour-lights", lambda: grain(horizon(((10, 14, 30), (90, 60, 110)), (255, 170, 90), (14, 16, 26), 5), 22, 5), None),
    ("static-bloom", lambda: grain(mesh([(250, 236, 220), (240, 120, 100), (250, 200, 80)], 6), 16, 6), "STATIC BLOOM"),
    ("concrete", lambda: grain(shape((60, 60, 62), (200, 200, 196), "bars", 7), 26, 7), None),
    ("red-room", lambda: grain(shape((208, 34, 41), (23, 22, 22), "split", 8), 20, 8), "RED ROOM"),
    ("slow-orbit", lambda: grain(mesh([(8, 8, 10), (60, 70, 90), (180, 190, 210)], 9), 24, 9), None),
    ("lanterns", lambda: grain(mesh([(40, 16, 10), (220, 110, 30), (250, 210, 120)], 10), 20, 10), None),
    ("glasshouse", lambda: grain(mesh([(200, 230, 210), (60, 140, 110), (240, 250, 240)], 11), 16, 11), "GLASSHOUSE"),
    ("midnight-drive", lambda: grain(horizon(((5, 5, 12), (30, 40, 80)), (230, 230, 240), (8, 8, 14), 12), 26, 12), None),
]

if __name__ == "__main__":
    f = font(56)
    for name, make, title in COVERS:
        im = make()
        if title:
            d = ImageDraw.Draw(im)
            light = sum(im.getpixel((40, 40))) > 380
            d.text((32, 24), title, font=f, fill=(23, 22, 22) if light else (245, 246, 246))
        im.save(OUT / f"{name}.webp", quality=82)
    print("wrote", len(COVERS), "covers to", OUT)
