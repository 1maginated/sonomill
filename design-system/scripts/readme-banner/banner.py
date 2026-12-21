"""Draws the README banner (docs/media/sonomill-banner.webp): the site's red sun scene with the three demo screenshots the
README used to show one by one (the admin Today page, the listener Home and Find a song on phones), and the brand line.

Pillow only, so it runs anywhere the app's own requirements are installed (FreeType reads the site's woff2 fonts):

    python design-system/scripts/readme-banner/banner.py [out.webp]

Same parts and colours as design-system/social/card.html (Oto Press Glass): paper, ink, the shaded seal sun with the
logo's ring and halftone, glass panels. Seal appears only in the sun, the logo sparkle and the kana dot. Demo data only.
"""
import math
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

REPO = Path(__file__).resolve().parents[3]
FONTS = REPO / "site" / "fonts"
IMG = REPO / "site" / "img"
W, H, S = 1600, 800, 2                   # drawn at 2x, then halved for smooth edges
PAPER, INK, MUTE = (245, 246, 246), (23, 22, 22), (85, 81, 78)
SEAL, SEAL_HI, SEAL_LO, NAVY, OK = (208, 34, 41), (255, 81, 87), (110, 11, 16), (32, 55, 90), (31, 157, 99)


def px(v):
    return int(round(v * S))


def font(name, size, weight):
    f = ImageFont.truetype(str(FONTS / name), px(size))
    f.set_variation_by_axes([weight])
    return f


def glow(canvas, cx, cy, r, colour, alpha):
    layer = Image.new("RGBA", canvas.size, colour + (0,))
    ImageDraw.Draw(layer).ellipse([px(cx - r), px(cy - r), px(cx + r), px(cy + r)], fill=colour + (alpha,))
    canvas.alpha_composite(layer.filter(ImageFilter.GaussianBlur(px(90))))


def halftone(canvas, cx, cy, radius):
    dots = Image.new("L", canvas.size, 0)
    d = ImageDraw.Draw(dots)
    step, r = px(9), px(1.3)
    for y in range(0, canvas.size[1], step):
        for x in range(0, canvas.size[0], step):
            d.ellipse([x - r, y - r, x + r, y + r], fill=255)
    mask = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(mask).ellipse([px(cx - radius), px(cy - radius), px(cx + radius), px(cy + radius)], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(px(radius * 0.35)))
    alpha = ImageChops.multiply(dots, mask).point(lambda v: v * 0.3)
    layer = Image.new("RGBA", canvas.size, INK + (0,))
    layer.putalpha(alpha)
    canvas.alpha_composite(layer)


def sun(canvas, cx, cy, r):
    size = px(2 * r)
    ys, xs = (cy - r), (cx - r)
    grad = Image.new("RGB", (size, size))
    hx, hy = 0.34 * size, 0.30 * size
    pix = grad.load()
    for y in range(size):
        for x in range(size):
            t = min(1.0, math.hypot(x - hx, y - hy) / (size * 0.95))
            a, b, u = (SEAL_HI, SEAL, t / 0.4) if t < 0.4 else (SEAL, SEAL_LO, (t - 0.4) / 0.6)
            pix[x, y] = tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    halo = Image.new("RGBA", canvas.size, SEAL + (0,))
    ImageDraw.Draw(halo).ellipse([px(cx - r * 1.05), px(cy - r * 1.05), px(cx + r * 1.05), px(cy + r * 1.05)], fill=SEAL + (90,))
    canvas.alpha_composite(halo.filter(ImageFilter.GaussianBlur(px(60))))
    canvas.paste(grad, (px(xs), px(ys)), mask)


def ring(canvas, cx, cy, rx, ry, angle, width, front):
    """The logo's planet ring: an ellipse tilted by angle; front=True draws only the half in front of the sun."""
    layer = Image.new("RGBA", canvas.size, INK + (0,))
    d = ImageDraw.Draw(layer)
    pts = []
    for i in range(721):
        t = 2 * math.pi * i / 720
        x, y = rx * math.cos(t), ry * math.sin(t)
        a = math.radians(angle)
        pts.append((px(cx + x * math.cos(a) - y * math.sin(a)), px(cy + x * math.sin(a) + y * math.cos(a)), math.sin(t)))
    for i in range(1, len(pts)):
        if (pts[i][2] > 0) == front and (pts[i - 1][2] > 0) == front:
            d.line([pts[i - 1][:2], pts[i][:2]], fill=INK + (150,), width=px(width))
    canvas.alpha_composite(layer)


def rounded(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return m


def glass(canvas, box, radius, shot=None, pad=8, crop_ratio=None):
    """A glass panel: shadow, frosted backdrop, white edge and sheen, and a screenshot inside."""
    x0, y0, x1, y1 = [px(v) for v in box]
    w, h = x1 - x0, y1 - y0
    shadow = Image.new("RGBA", canvas.size, (60, 20, 20, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([x0, y0 + px(24), x1, y1 + px(24)], radius=px(radius), fill=(60, 20, 20, 60))
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(px(30))))
    mask = rounded((w, h), px(radius))
    frost = canvas.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(px(18)))
    white = Image.new("RGBA", (w, h), (255, 255, 255, 107))
    sheen = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sheen).ellipse([-w * 0.6, -h * 0.45, w * 0.6, h * 0.45], fill=150)
    sheen = sheen.filter(ImageFilter.GaussianBlur(px(40)))
    frost.alpha_composite(white)
    frost.alpha_composite(Image.merge("RGBA", (Image.new("L", (w, h), 255),) * 3 + (sheen,)))
    canvas.paste(frost, (x0, y0), mask)
    edge = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(edge).rounded_rectangle([0, 0, w - 1, h - 1], radius=px(radius), outline=(255, 255, 255, 220), width=px(1.5))
    canvas.alpha_composite(edge, (x0, y0))
    if shot is not None:
        iw, ih = w - 2 * px(pad), h - 2 * px(pad)
        img = Image.open(shot).convert("RGB")
        scale = iw / img.width
        img = img.resize((iw, max(ih, int(img.height * scale))), Image.LANCZOS).crop((0, 0, iw, ih))
        canvas.paste(img, (x0 + px(pad), y0 + px(pad)), rounded((iw, ih), px(radius - pad)))


def headline(canvas, x, y, lines, size, skew_deg=9):
    f = font("Oswald-var.woff2", size, 700)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    lead = size * 0.9
    base = 0
    for i, (text, outlined) in enumerate(lines):
        ty = px(y + i * lead)
        if outlined:
            d.text((px(x), ty), text, font=f, fill=(0, 0, 0, 0), stroke_width=px(2.2), stroke_fill=INK + (255,))
        else:
            d.text((px(x), ty), text, font=f, fill=INK + (255,))
        base = ty + px(size)
    k = math.tan(math.radians(skew_deg))
    # x_src = x_dst + k * (y_dst - base): leans the letters right like the site's skewX(-9deg)
    sheared = layer.transform(layer.size, Image.AFFINE, (1, k, -k * base, 0, 1, 0), resample=Image.BICUBIC)
    canvas.alpha_composite(sheared)


def chip(canvas, x, y, bold, rest, size=15):
    fb, fr = font("Manrope-var.woff2", size, 800), font("Manrope-var.woff2", size, 600)
    d = ImageDraw.Draw(canvas)
    wb = d.textlength(bold, font=fb) / S
    wr = d.textlength(" " + rest, font=fr) / S
    w, h = wb + wr + 32, size + 22
    sh = Image.new("RGBA", canvas.size, (60, 20, 20, 0))
    ImageDraw.Draw(sh).rounded_rectangle([px(x), px(y + 8), px(x + w), px(y + h + 8)], radius=px(h / 2), fill=(60, 20, 20, 40))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(px(10))))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([px(x), px(y), px(x + w), px(y + h)], radius=px(h / 2), fill=(255, 255, 255, 170),
                        outline=(255, 255, 255, 230), width=px(1))
    ty = px(y + (h - size) / 2 - size * 0.12)
    d.text((px(x + 16), ty), bold, font=fb, fill=INK)
    d.text((px(x + 16 + wb), ty), " " + rest, font=fr, fill=MUTE)
    return x + w


def draw():
    c = Image.new("RGBA", (W * S, H * S), PAPER + (255,))
    glow(c, -40, 700, 330, SEAL, 80)
    glow(c, 1500, 760, 320, NAVY, 70)
    scx, scy, sr = 1105, 430, 235
    halftone(c, scx, scy, 360)
    ring(c, scx, scy, 400, 120, -16, 2.2, front=False)
    sun(c, scx, scy, sr)
    ring(c, scx, scy, 400, 120, -16, 2.2, front=True)
    # the three screens the README showed one by one
    glass(c, (660, 92, 1300, 492), 26, IMG / "dashboard-today.webp", pad=9)
    glass(c, (1312, 214, 1532, 654), 34, IMG / "listener-home.webp", pad=8)
    glass(c, (622, 356, 822, 756), 32, IMG / "listener-find.webp", pad=8)
    headline(c, 64, 150, [("The all-in-one".upper(), False), ("companion for".upper(), True), ("Navidrome.".upper(), False)], 80)
    d = ImageDraw.Draw(c)
    sub = font("Manrope-var.woff2", 20, 600)
    for i, line in enumerate(("Daily mixes from what you play, an account for", "everyone at home, and a server that backs itself up.")):
        d.text((px(64), px(440 + i * 30)), line, font=sub, fill=MUTE)
    x = 64
    for bold, rest in (("MIT", "open source"), ("CPU only", "works"), ("Docker,", "pipx or Windows")):
        x = chip(c, x, 530, bold, rest, size=14) + 10
    kana = ImageFont.truetype(str(FONTS / "NotoSansJP-kana.woff2"), px(22))
    for i, ch in enumerate("ソノミル"):
        d.text((px(1548), px(36 + i * 30)), ch, font=kana, fill=MUTE)
    d.ellipse([px(1555), px(162), px(1563), px(170)], fill=SEAL)
    out = c.resize((W, H), Image.LANCZOS)
    corner = rounded((W, H), 28)
    out.putalpha(ImageChops.multiply(out.getchannel("A"), corner))
    return out


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "docs" / "media" / "sonomill-banner.webp"
    img = draw()
    img.save(dest, quality=90, method=6) if dest.suffix == ".webp" else img.save(dest)
    print("wrote", dest, img.size)
