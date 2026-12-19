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


def css_rgba(v):
    """'rgba(0, 0, 0, .14)' from the tokens -> '#rrggbbaa', the form Pillow takes."""
    if not v.startswith("rgba"):
        return v
    r, g, b, a = [x.strip() for x in v[v.index("(") + 1:-1].split(",")]
    return "#%02x%02x%02x%02x" % (int(r), int(g), int(b), round(float(a) * 255))


INK, INK2, SURF, LINE = C["ink"], C["text-2"], C["surface"], css_rgba(C["line-strong"])
OK = C["sig-ok"]
TOTAL = 72


def centre_text(d, y, text, f, fill, cx=FW / 2):
    w = d.textlength(text, font=f)
    d.text((cx - w / 2, y), text, font=f, fill=fill)


def field(colour):
    return Image.new("RGBA", (FW, FH), colour)


def glow(fr, cx, cy, r, colour, alpha=70):
    """A soft light behind the subject: one source, never flat."""
    g = Image.new("RGBA", (FW, FH), (0, 0, 0, 0))
    ImageDraw.Draw(g).ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour[:7] + "%02x" % alpha if colour.startswith("#") else colour)
    fr.alpha_composite(g.filter(ImageFilter.GaussianBlur(r / 2)))


def frame_hud(fr, n, t, dark, fg=None, fill=None):
    """The broadcast frame that stays still while everything inside it moves."""
    d = ImageDraw.Draw(fr)
    fg = fg or (MUTED if dark else INK2)
    m, L = 22, 16
    for x, y, sx, sy in [(m, m, 1, 1), (FW - m, m, -1, 1), (m, FH - m, 1, -1), (FW - m, FH - m, -1, -1)]:
        d.line([x, y, x + sx * L, y], fill=fg, width=1); d.line([x, y, x, y + sy * L], fill=fg, width=1)
    f = mono(11)
    d.text((m + 24, m + 2), "sonomill / promo", font=f, fill=fg)
    lab = "%02d / 08" % n
    d.text((FW - m - 24 - d.textlength(lab, font=f), m + 2), lab, font=f, fill=fg)
    tc = "00:00:%02d:00" % t
    d.text((m + 24, FH - m - 14), tc, font=f, fill=fg)
    spec = "1920 x 1080 / 25 fps"
    d.text((FW - m - 24 - d.textlength(spec, font=f), FH - m - 14), spec, font=f, fill=fg)
    y = FH - m - 22
    x0, x1 = m + 24 + d.textlength(tc, font=f) + 16, FW - m - 24 - d.textlength(spec, font=f) - 16
    d.line([x0, y + 8, x1, y + 8], fill=fg, width=1)
    d.line([x0, y + 8, x0 + (x1 - x0) * t / TOTAL, y + 8], fill=fill or SEAL, width=2)


def word(fr, text, dark):
    """The shot's one word, settled in the top left, with the red full stop that carries the eye."""
    d = ImageDraw.Draw(fr)
    f = oswald(58, 600)
    d.text((52, 46), text, font=f, fill=SALT if dark else INK)
    x = 52 + d.textlength(text, font=f)
    d.text((x, 46), ".", font=f, fill=SEAL)


def line(fr, text, dark, y=FH - 92):
    centre_text(ImageDraw.Draw(fr), y, text, manrope(28, 600), SALT if dark else INK)


def card(fr, box, r=16, fill=None):
    """A floating white card with a soft shadow."""
    x0, y0, x1, y1 = box
    sh = Image.new("RGBA", (FW, FH), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0 + 2, y0 + 10, x1 + 2, y1 + 14], r, fill=INK + "22")
    fr.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
    ImageDraw.Draw(fr).rounded_rectangle(box, r, fill=fill or SURF)


def dot(d, cx, cy, r=7):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=SEAL)


COVERS = ROOT / "design-system/brand/invented-covers"


def wide_thumb(w, h):
    return img("design-system/brand/invented-covers/glass-rain.webp", (480, 480)).crop((0, 105, 480, 375)).resize((w, h))


def f1():
    fr = field(NIGHT); d = ImageDraw.Draw(fr)
    glow(fr, FW // 2, 250, 260, SALT, 18)
    th = rounded(wide_thumb(480, 270), 14)
    fr.alpha_composite(th, ((FW - 480) // 2, 120))
    f = mono(19); a, b = "song_title ", "(Official Video) [4K] ft. lyrics HQ"
    x = (FW - d.textlength(a + b, font=f)) / 2
    d.text((x, 410), a, font=f, fill=PAPER); d.text((x + d.textlength(a, font=f), 410), b, font=f, fill=DIM)
    dot(d, (FW + 480) // 2 + 14, 255)
    word(fr, "Messy", True); frame_hud(fr, 1, 4, True)
    return fr


def f2():
    fr = field(SALT); d = ImageDraw.Draw(fr)
    d.rounded_rectangle([(FW - 480) // 2, 120, (FW + 480) // 2, 390], 14, outline=LINE, width=2)
    sq = rounded(img("design-system/brand/invented-covers/glass-rain.webp", (290, 290)), 16)
    card(fr, ((FW - 290) // 2, 110, (FW + 290) // 2, 400), 16)
    fr.alpha_composite(sq, ((FW - 290) // 2, 110))
    dot(d, (FW + 290) // 2, 110)
    word(fr, "Square", False); line(fr, "A clean square cover.", False); frame_hud(fr, 2, 11, False)
    return fr


def f3():
    fr = field(SALT); d = ImageDraw.Draw(fr)
    cx = 205; card(fr, (cx, 135, cx + 250, 385)); fr.alpha_composite(rounded(img("design-system/brand/invented-covers/glass-rain.webp", (250, 250)), 16), (cx, 135))
    card(fr, (490, 135, 770, 385))
    rows = [("TITLE", "Glass Rain"), ("ARTIST", "Example Artist"), ("ALBUM", "Example Album"), ("YEAR", "2024")]
    for i, (k, v) in enumerate(rows):
        y = 155 + i * 44
        d.text((512, y + 6), k, font=mono(12), fill=INK2)
        d.text((600, y), v, font=manrope(21, 600), fill=INK)
    d.text((512, 337), "GENRE", font=mono(12), fill=INK2)
    f = manrope(19, 700); w = d.textlength("Electronic", font=f)
    d.rounded_rectangle([596, 327, 596 + w + 24, 359], 16, fill=SEAL)
    d.text((608, 331), "Electronic", font=f, fill=SALT)
    word(fr, "Tagged", False); line(fr, "Tagged properly.", False); frame_hud(fr, 3, 19, False)
    return fr


def f4():
    fr = field(NIGHT); d = ImageDraw.Draw(fr)
    glow(fr, FW // 2, 250, 230, SEAL, 40)
    lines = [("a line that has already played", manrope(26, 400), DIM, 160),
             ("the line playing right now", manrope(40, 800), SALT, 228),
             ("the line coming next", manrope(26, 400), DIM, 312)]
    for l, f, c, y in lines:
        centre_text(d, y, l, f, c)
    w = d.textlength("the line playing right now", font=manrope(40, 800)); x0 = (FW - w) / 2
    d.rounded_rectangle([x0, 286, x0 + w, 291], 3, fill=DIM)
    d.rounded_rectangle([x0, 286, x0 + w * 0.6, 291], 3, fill=SEAL)
    word(fr, "Synced", True); line(fr, "Synced lyrics.", True); frame_hud(fr, 4, 28, True)
    return fr


def f5():
    import math, random
    fr = field(NIGHT); d = ImageDraw.Draw(fr)
    rnd = random.Random(7); cx, cy, R = FW // 2, 215, 92
    glow(fr, cx, cy, 170, SALT, 16)
    pts = []
    for i in range(420):                                  # Fibonacci sphere, one dot per song
        y = 1 - 2 * (i + .5) / 420; r = math.sqrt(1 - y * y); th = i * 2.39996 + .6
        pts.append((r * math.cos(th), y, r * math.sin(th)))
    for x, y, z in sorted(pts, key=lambda p: p[2]):
        a = int(60 + 150 * (z + 1) / 2); s = 1.2 + 1.2 * (z + 1) / 2
        d.ellipse([cx + x * R - s, cy + y * R - s, cx + x * R + s, cy + y * R + s], fill=SALT + "%02x" % a)
    names = ["midnight-drive", "night-arcade", "glass-rain", "harbour-lights", "low-tide"]
    for i, n in enumerate(names):
        s = 96 if i == 2 else 70; x = cx + (i - 2) * 112 - s // 2; y = 340 + (96 - s) // 2
        for k in range(9):                                   # a stream of dots falling into each cover
            t = k / 9; px = cx + (x + s / 2 - cx) * t + rnd.uniform(-3, 3); py = cy + R + (y - cy - R) * t
            d.ellipse([px - 1.5, py - 1.5, px + 1.5, py + 1.5], fill=SALT + "88")
        c = rounded(img("design-system/brand/invented-covers/%s.webp" % n, (s, s)), 10)
        if i != 2:
            c.putalpha(c.getchannel("A").point(lambda a: a * 0.55))
        fr.alpha_composite(c, (x, y))
    dot(d, cx + 30, cy - 20, 5)
    f = mono(12); centre_text(d, 440, "Daily mix 1", f, SALT)
    word(fr, "Mixed", True); line(fr, "Daily mixes from what you play.", True, y=FH - 78); frame_hud(fr, 5, 38, True)
    return fr


def f6():
    fr = field(PAPER); d = ImageDraw.Draw(fr)
    pw, ph = 180, 360; px = (FW - pw) // 2; py = 60
    card(fr, (px, py, px + pw, py + ph), 26)
    fr.alpha_composite(rounded(img("site/img/listener-home.webp").resize((pw, ph)), 26), (px, py))
    card(fr, (px - 230, 150, px - 30, 214), 14)
    fr.alpha_composite(rounded(img("design-system/brand/invented-covers/glass-rain.webp", (44, 44)), 8), (px - 220, 160))
    d.text((px - 166, 163), "NOW PLAYING", font=mono(10), fill=INK2); d.text((px - 166, 180), "Glass Rain", font=manrope(16, 700), fill=INK)
    dot(d, px - 46, 182, 5)
    card(fr, (px + pw + 30, 250, px + pw + 230, 314), 14)
    fr.alpha_composite(rounded(img("design-system/brand/invented-covers/night-arcade.webp", (44, 44)), 8), (px + pw + 40, 260))
    d.text((px + pw + 94, 263), "DAILY MIX 1", font=mono(10), fill=INK2); d.text((px + pw + 94, 280), "25 songs", font=manrope(16, 700), fill=INK)
    word(fr, "Shared", False); line(fr, "A page for everyone you share with.", False, y=FH - 84); frame_hud(fr, 6, 48, False)
    return fr


def f7():
    fr = field(SALT); d = ImageDraw.Draw(fr)
    cx = FW // 2
    card(fr, (cx - 115, 100, cx + 115, 360))                       # jobs ring, in the centre
    d.text((cx - 95, 116), "JOBS TODAY", font=mono(11), fill=INK2)
    d.arc([cx - 70, 160, cx + 70, 300], 0, 360, fill=LINE, width=10)
    d.arc([cx - 70, 160, cx + 70, 300], -90, -90 + 270, fill=SEAL, width=10)
    centre_text(d, 214, "9 of 12", manrope(24, 800), INK, cx)
    card(fr, (cx - 345, 150, cx - 145, 320))                       # plays this week
    d.text((cx - 327, 166), "PLAYS THIS WEEK", font=mono(11), fill=INK2)
    for i, h in enumerate([40, 62, 50, 80, 58, 96, 74]):
        x = cx - 323 + i * 24; d.rounded_rectangle([x, 300 - h, x + 14, 300], 3, fill=SEAL if i == 6 else INK2)
    card(fr, (cx + 145, 190, cx + 345, 280))                       # last backup
    d.text((cx + 163, 206), "LAST BACKUP", font=mono(11), fill=INK2)
    d.ellipse([cx + 163, 240, cx + 175, 252], fill=OK)
    d.text((cx + 184, 234), "03:00, ok", font=manrope(18, 700), fill=INK)
    word(fr, "Watched", False); line(fr, "Every job, play and backup at a glance.", False, y=FH - 84); frame_hud(fr, 7, 58, False)
    return fr


def f8():
    fr = field(SEAL); d = ImageDraw.Draw(fr)
    logo = svg(ROOT / "design-system/brand/logo-mono-white.svg", 380)
    lx, ly = (FW - logo.size[0]) // 2, 150
    mx, my = lx + logo.size[1] // 2 + 4, ly + logo.size[1] // 2      # the mark's construction circle
    d.ellipse([mx - 66, my - 66, mx + 66, my + 66], outline=SALT + "55", width=1)
    d.line([mx - 110, my, mx + 110, my], fill=SALT + "33"); d.line([mx, my - 80, mx, my + 52], fill=SALT + "33")
    fr.alpha_composite(logo, (lx, ly))
    centre_text(d, 270, "Free and self-hosted, for Navidrome.", manrope(28, 600), SALT)
    f = mono(20); u = "1maginated.github.io/sonomill"; w = d.textlength(u, font=f)
    d.rounded_rectangle([(FW - w) / 2 - 22, 330, (FW + w) / 2 + 22, 376], 23, fill=SALT)
    centre_text(d, 341, u, f, NIGHT)
    frame_hud(fr, 8, 70, True, fg=SALT + "aa", fill=SALT)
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
    d.text((PAD + d.textlength("Sonomill promo", font=manrope(42, 700)) + 14, 44), "second draft for approval, about 72 seconds",
           font=manrope(24, 400), fill=MUTED)
    d.text((PAD, 92), "White = what we see. Pink = what moves. Green = how this shot turns into the next one. Frames show each shot's hold.",
           font=manrope(18, 500), fill=MUTED)
    for i, (row, fr) in enumerate(zip(rows, frames)):
        n, t, shot, onscreen, moves, nxt = row
        x = PAD + (i % COLS) * (TW + 26); y = 140 + (i // COLS) * cellh
        b.paste(fr.convert("RGB").resize((TW, TH), Image.LANCZOS), (x, y))
        yy = y + TH + 10
        d.text((x, yy), "Shot %s   %s" % (n, t), font=manrope(14, 600), fill=DIM); yy += 22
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
