"""Builds the promo video storyboard (docs/launch/promo/storyboard.png and frames/) from Sonomill's own assets.
Run from the repo root:  python docs/launch/promo/make_storyboard.py
Needs Pillow, fonttools with brotli (to read the woff2 fonts) and cairosvg (for the logo). Colours come from
design-system/tokens/tokens.json, the shots from storyboard.md's table, so editing the table and re-running is enough."""
import io, json, re, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
FW, FH = 960, 540                      # one frame, 16:9
_COL = json.loads((ROOT / "design-system/tokens/tokens.json").read_text(encoding="utf-8"))["color"]
C = {k: v["$value"] for g in _COL.values() if isinstance(g, dict) for k, v in g.items() if isinstance(v, dict) and "$value" in v}
NIGHT, SEAL, SALT, PAPER = C["brand-night"], C["brand-seal"], C["brand-salt"], C["brand-paper-100"]
DIM, MUTED, SOFT = C["text-2"], C["on-ink-2"], C["chart-3"]          # greys from the ink and chart tokens
MOVES, NEXT = C["brand-rose-200"], C["sig-ok"]                        # note colours on the board


def font(name, size, weight=None):
    """woff2 -> TrueType in memory (fontTools + brotli); variable fonts are set to the given weight."""
    from fontTools.ttLib import TTFont
    f = TTFont(str(name))
    f.flavor = None
    if weight and "fvar" in f:
        from fontTools.varLib.instancer import instantiateVariableFont
        f = instantiateVariableFont(f, {"wght": weight})
    b = io.BytesIO(); f.save(b); b.seek(0)
    return ImageFont.truetype(b, size)


FONTS = ROOT / "site/fonts"
def manrope(s, w=600): return font(FONTS / "Manrope-var.woff2", s, w)
def oswald(s, w=500): return font(FONTS / "Oswald-var.woff2", s, w)
def mono(s): return font(FONTS / "PlexMono-400.woff2", s)


def svg(path, width):
    import cairosvg
    return Image.open(io.BytesIO(cairosvg.svg2png(url=str(path), output_width=width))).convert("RGBA")


def img(rel, size=None):
    im = Image.open(ROOT / rel).convert("RGBA")
    if size:
        im = im.resize(size, Image.LANCZOS)
    return im


def rounded(im, r):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, im.size[0] - 1, im.size[1] - 1], r, fill=255)
    im.putalpha(m)
    return im


def centre_text(d, y, text, f, fill):
    w = d.textlength(text, font=f)
    d.text(((FW - w) / 2, y), text, font=f, fill=fill)


def headline(fr, text):
    d = ImageDraw.Draw(fr)
    centre_text(d, FH - 78, text, manrope(34, 700), SALT)


def base():
    return Image.new("RGBA", (FW, FH), NIGHT)


COVERS = ROOT / "design-system/brand/invented-covers"


def f1():
    fr = base(); d = ImageDraw.Draw(fr)
    th = img("design-system/brand/invented-covers/glass-rain.webp", (480, 480)).crop((0, 105, 480, 375))
    th = th.resize((560, 315)); th = rounded(th, 14)
    fr.alpha_composite(th, ((FW - 560) // 2, 70))
    centre_text(d, 410, "song_title (Official Video) [4K] ft. lyrics HQ", mono(22), PAPER)
    centre_text(d, 445, "uploaded by SomeChannel - 3.2M views", mono(17), MUTED)
    return fr


def f2():
    fr = base()
    wide = img("design-system/brand/invented-covers/glass-rain.webp", (480, 480)).crop((0, 105, 480, 375)).resize((560, 315))
    sq = rounded(img("design-system/brand/invented-covers/glass-rain.webp", (330, 330)), 16)
    ghost = wide.copy(); ghost.putalpha(60)
    fr.alpha_composite(rounded(ghost, 14), ((FW - 560) // 2, 60))
    fr.alpha_composite(sq, ((FW - 330) // 2, 52))
    headline(fr, "A clean square cover.")
    return fr


def f3():
    fr = base(); d = ImageDraw.Draw(fr)
    fr.alpha_composite(rounded(img("design-system/brand/invented-covers/glass-rain.webp", (300, 300)), 16), (150, 70))
    rows = [("Title", "Glass Rain"), ("Artist", "Example Artist"), ("Album", "Example Album"), ("Year", "2024"), ("Genre", "Electronic")]
    for i, (k, v) in enumerate(rows):
        y = 82 + i * 56
        d.text((500, y), k.upper(), font=oswald(18), fill=MUTED)
        d.text((600, y - 6), v, font=manrope(28, 600), fill=SALT if i < 4 else SEAL)
    headline(fr, "Tagged properly.")
    return fr


def f4():
    fr = base(); d = ImageDraw.Draw(fr)
    lines = [("[00:41.20]", "a line that has already played", DIM),
             ("[00:44.85]", "the line playing right now", SALT),
             ("[00:48.10]", "the line coming next", DIM)]
    for i, (t, l, c) in enumerate(lines):
        y = 120 + i * 80
        d.text((170, y + 8), t, font=mono(18), fill=DIM)
        d.text((330, y), l, font=manrope(36 if i == 1 else 30, 700 if i == 1 else 500), fill=c)
    d.rounded_rectangle([330, 268, 330 + 300, 274], 3, fill=SEAL)
    headline(fr, "Synced lyrics.")
    return fr


def f5():
    fr = base(); d = ImageDraw.Draw(fr)
    names = ["midnight-drive", "night-arcade", "glass-rain", "harbour-lights", "low-tide"]
    for i, n in enumerate(names):
        s = 220 if i == 2 else 170
        x = FW // 2 + (i - 2) * 205 - s // 2
        c = rounded(img("design-system/brand/invented-covers/%s.webp" % n, (s, s)), 14)
        if i != 2:
            c.putalpha(c.getchannel("A").point(lambda a: a * 0.55))
        fr.alpha_composite(c, (x, 80 + (220 - s) // 2))
    centre_text(d, 330, "Daily Mix 1", oswald(26), SALT)
    headline(fr, "Daily mixes from what you play.")
    return fr


def f6():
    fr = base()
    ph = img("site/img/listener-home.webp"); ph = ph.resize((210, 420))
    ph = rounded(ph, 26)
    fr.alpha_composite(ph, ((FW - 210) // 2, 20))
    headline(fr, "A page for everyone you share with.")
    return fr


def f7():
    fr = base()
    db = img("site/img/dashboard-today.webp").resize((640, 400)); db = rounded(db, 14)
    fr.alpha_composite(db, ((FW - 640) // 2, 22))
    headline(fr, "Every job, play and backup at a glance.")
    return fr


def f8():
    fr = base(); d = ImageDraw.Draw(fr)
    logo = svg(ROOT / "design-system/brand/logo-color-dark.svg", 420)
    fr.alpha_composite(logo, ((FW - logo.size[0]) // 2, 150))
    centre_text(d, 300, "Free and self-hosted, for Navidrome.", manrope(30, 600), SALT)
    centre_text(d, 350, "1maginated.github.io/sonomill", mono(24), SEAL)
    return fr


FRAMES = [f1, f2, f3, f4, f5, f6, f7, f8]


def shots():
    """Rows of the storyboard table in storyboard.md: | # | Time | Shot | On screen | What moves | Into the next shot |"""
    rows = []
    for line in (HERE / "storyboard.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 6 and cells[0].isdigit():
            rows.append(cells)
    return rows


def wrap(d, text, f, width):
    out, cur = [], ""
    for w in re.sub(r"\*\*|`", "", text).split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            out.append(cur); cur = w
    return out + ([cur] if cur else [])


def board(rows, frames):
    TW = 450; TH = int(TW * FH / FW); COLS = 4; PAD = 30
    cellh = TH + 330
    W = PAD * 2 + COLS * TW + (COLS - 1) * 26
    H = 150 + ((len(rows) + COLS - 1) // COLS) * cellh
    b = Image.new("RGB", (W, H), NIGHT); d = ImageDraw.Draw(b)
    d.text((PAD, 30), "Sonomill promo", font=manrope(42, 700), fill=SALT)
    d.text((PAD + d.textlength("Sonomill promo", font=manrope(42, 700)) + 14, 44), "storyboard for approval, about 75 seconds",
           font=manrope(24, 400), fill=MUTED)
    d.text((PAD, 92), "White = what we see. Pink = what moves. Green = how this shot turns into the next one.",
           font=manrope(18, 500), fill=MUTED)
    for i, (row, fr) in enumerate(zip(rows, frames)):
        n, t, shot, onscreen, moves, nxt = row
        x = PAD + (i % COLS) * (TW + 26); y = 140 + (i // COLS) * cellh
        b.paste(fr.convert("RGB").resize((TW, TH), Image.LANCZOS), (x, y))
        d.ellipse([x + 10, y + 10, x + 50, y + 50], fill=SALT)
        nf = manrope(22, 800); d.text((x + 30 - d.textlength(n, font=nf) / 2, y + 15), n, font=nf, fill=NIGHT)
        yy = y + TH + 10
        d.text((x, yy), t, font=manrope(14, 500), fill=DIM); yy += 22
        for l in wrap(d, shot, manrope(19, 700), TW): d.text((x, yy), l, font=manrope(19, 700), fill=SALT); yy += 25
        for l in wrap(d, onscreen, manrope(15, 500), TW): d.text((x, yy), l, font=manrope(15, 500), fill=SOFT); yy += 20
        yy += 4
        for l in wrap(d, moves, manrope(14, 500), TW): d.text((x, yy), l, font=manrope(14, 500), fill=MOVES); yy += 19
        yy += 4
        for l in wrap(d, "-> " + nxt, manrope(14, 500), TW): d.text((x, yy), l, font=manrope(14, 500), fill=NEXT); yy += 19
    return b


def main():
    rows = shots()
    if len(rows) != len(FRAMES):
        sys.exit("storyboard.md has %d shots, this script draws %d frames" % (len(rows), len(FRAMES)))
    (HERE / "frames").mkdir(exist_ok=True)
    frames = [f() for f in FRAMES]
    for i, fr in enumerate(frames, 1):
        fr.convert("RGB").save(HERE / "frames" / ("%d.jpg" % i), quality=88)
    board(rows, frames).save(HERE / "storyboard.png", optimize=True)
    print("wrote storyboard.png and %d frames" % len(frames))


if __name__ == "__main__":
    main()
