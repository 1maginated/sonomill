"""Build the Sonomill orbit-note logo (mark, wordmark, lockups, icons) as SVG.

The mark is two beamed eighth notes leaning forward, with a planet ring tilted
around them and one seal-red sparkle. The ring passes behind the beam and in
front of the stems; a paper-coloured gap (an SVG mask, so it stays transparent)
separates the front of the ring from the note.

Everything is drawn from the numbers in FULL and SMALL below, on a 100-unit
grid. Change them here, then run:  python design-system/scripts/build_logo.py
"""

import math
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.boundsPen import BoundsPen

HERE = Path(__file__).resolve().parent.parent
BRAND = HERE / "brand"

# Oto Press brand colours (owner pick, 7 Dec 2026). Logo files only; app chrome stays neutral.
INK = "#171616"      # oklch(20.4% 0.003 17)
PAPER = "#F5F6F6"    # oklch(97.1% 0.001 197)
SEAL = "#D02229"     # oklch(55.3% 0.206 26)

# Full-detail mark, for 48 px and up.
FULL = dict(
    lean=9,                                   # forward lean of stems and beam, degrees
    head_rx=12.2, head_ry=8.4, head_rot=-24,  # note heads: true ellipses, never sheared
    h1=(29, 76.5), h2=(63, 71.5),             # head centres before the lean
    stem=6.6, beam_l=27, beam_r=17.5, beam_t=10.5,
    ring_c=(48, 44), ring_rot=-18,            # ring centre and tilt
    ring_rx=46, ring_ry=13,                   # outer ellipse
    in_rx=42.8, in_ry=9.2, in_dy=-0.7,        # inner ellipse: thicker at the front, thinner behind
    gap=2.8,                                  # clear space between the front of the ring and the note
    spark=(17, 21, 9),                        # sparkle centre and radius
)
# Heavier cut for 16-32 px: thicker ring, stems and gap; bigger sparkle.
SMALL = dict(FULL, in_rx=40.5, in_ry=6.8, in_dy=0, gap=4, stem=8.5, beam_t=13,
             head_rx=13, head_ry=9.4, spark=(15, 19, 12))
# Tight boxes around each cut (worked out from the numbers above, plus 2 units of air).
BOX = {"full": (2, 10, 92, 78), "small": (1, 5, 93, 83.5)}


def f(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def sparkle(x, y, r, k=0.16):
    """Four-point star with concave sides."""
    c = r * k
    pts = [(x, y - r), (x + r, y), (x, y + r), (x - r, y)]
    ctl = [(x + c, y - c), (x + c, y + c), (x - c, y + c), (x - c, y - c)]
    d = f"M{f(pts[0][0])} {f(pts[0][1])}"
    for i in range(4):
        nx, ny = pts[(i + 1) % 4]
        d += f"Q{f(ctl[i][0])} {f(ctl[i][1])} {f(nx)} {f(ny)}"
    return d + "Z"


def ellipse(cx, cy, rx, ry):
    return (f"M{f(cx - rx)} {f(cy)}A{f(rx)} {f(ry)} 0 1 0 {f(cx + rx)} {f(cy)}"
            f"A{f(rx)} {f(ry)} 0 1 0 {f(cx - rx)} {f(cy)}Z")


def note(p):
    """Two heads, two stems and a beam. Returns (shapes, counter between the stems)."""
    a = math.radians(p["head_rot"])
    rx, ry = p["head_rx"], p["head_ry"]
    reach = math.hypot(rx * math.cos(a), ry * math.sin(a))  # head's right edge from its centre
    k = math.tan(math.radians(p["lean"]))
    stems, heads = [], []
    for cx, cy in (p["h1"], p["h2"]):
        right = cx + reach - 0.6
        stems.append((right - p["stem"], right, cy))
    (a0, a1, ya), (b0, b1, yb) = stems

    def top(x):
        return p["beam_l"] + (x - a0) * (p["beam_r"] - p["beam_l"]) / (b1 - a0)

    t = p["beam_t"]
    body = [(a0, top(a0)), (b1, top(b1)), (b1, yb), (b0, yb), (b0, top(b0) + t),
            (a1, top(a1) + t), (a1, ya), (a0, ya)]
    hole = [(a1, top(a1) + t), (b0, top(b0) + t), (b0, yb), (a1, ya)]

    def lean(pt):  # shear about y = 0, the way skewX would
        return (pt[0] - pt[1] * k, pt[1])

    def poly(pts):
        return "M" + "L".join(f"{f(x)} {f(y)}" for x, y in map(lean, pts)) + "Z"

    for cx, cy in (p["h1"], p["h2"]):
        x, y = lean((cx, cy))
        heads.append(f'<ellipse cx="{f(x)}" cy="{f(y)}" rx="{rx}" ry="{ry}" '
                     f'transform="rotate({p["head_rot"]} {f(x)} {f(y)})"/>')
    return "".join(heads) + f'<path d="{poly(body)}"/>', f'<path d="{poly(hole)}"/>'


def mark(p, ink, accent, uid, sparkle_on=True):
    """SVG body of the mark (defs + shapes) in the 100-unit grid."""
    cx, cy = p["ring_c"]
    R = p["ring_rx"] + 4
    ring = ellipse(cx, cy, p["ring_rx"], p["ring_ry"]) + ellipse(cx, cy + p["in_dy"], p["in_rx"], p["in_ry"])
    rot = f'rotate({p["ring_rot"]} {cx} {cy})'
    shapes, hole = note(p)
    g2 = f(2 * p["gap"])
    # Clip rects live in the ring's own (rotated) space, so they need no transform.
    front = f'<clipPath id="{uid}-f"><rect x="{cx - R}" y="{cy}" width="{2 * R}" height="{R}"/></clipPath>'
    full = '<rect x="-20" y="-20" width="140" height="140" fill="#fff"/>'
    mask_note = (f'<mask id="{uid}-n" maskUnits="userSpaceOnUse" x="-20" y="-20" width="140" height="140">{full}'
                 f'<path d="{ring}" transform="{rot}" fill="#000" fill-rule="evenodd" stroke="#000" '
                 f'stroke-width="{g2}" clip-path="url(#{uid}-f)"/></mask>')
    mask_ring = (f'<mask id="{uid}-r" maskUnits="userSpaceOnUse" x="-20" y="-20" width="140" height="140">{full}'
                 f'<g fill="#000" stroke="#000" stroke-width="{g2}" stroke-linejoin="round">{shapes}{hole}</g></mask>')
    out = (f"<defs>{front}{mask_note}{mask_ring}</defs>"
           # 1. whole ring, hidden where the note stands in front of it (its back half)
           f'<path d="{ring}" transform="{rot}" fill="{ink}" fill-rule="evenodd" mask="url(#{uid}-r)"/>'
           # 2. the note, cut by a gap around the front half of the ring
           f'<g fill="{ink}" mask="url(#{uid}-n)">{shapes}</g>'
           # 3. front half of the ring on top
           f'<path d="{ring}" transform="{rot}" fill="{ink}" fill-rule="evenodd" clip-path="url(#{uid}-f)"/>')
    if sparkle_on:
        out += f'<path d="{sparkle(*p["spark"])}" fill="{accent}"/>'
    return out


# ---- wordmark: Oswald SemiBold capitals, leaning with the note ----
WORD = "SONOMILL"
font = instantiateVariableFont(TTFont(HERE / "fonts" / "Oswald-var.woff2"), {"wght": 600})
gs, cmap, upm = font.getGlyphSet(), font.getBestCmap(), font["head"].unitsPerEm
TRACK = 0.02 * upm
# Oswald SemiBold "L" (stem 60-226, foot 112 units tall) with its foot drawn out to a point.
BLADE_L = [(60.64, 0), (60.64, 810), (225.59, 810), (225.59, 112.48), (330, 112.48), (720, 0)]
BLADE_L_WIDTH = 740


def word_path(size, lean=FULL["lean"]):
    """Outlined wordmark at cap height `size`; returns (path d, (xmin, ymin, xmax, ymax))."""
    cap = font["OS/2"].sCapHeight
    s = size / cap
    k = math.tan(math.radians(lean))
    pen, bounds, x = SVGPathPen(gs, precision=2), BoundsPen(gs), 0.0
    for i, ch in enumerate(WORD):
        glyph = cmap[ord(ch)]
        # flip y, scale, and lean: higher points move right, like the note
        m = (s, 0, s * k, -s, x * s, 0)
        if i == len(WORD) - 1 and ch == "L":
            # Signature: the last L's foot runs out into a blade, the ring's motion leaving the word.
            for target in (pen, bounds):
                tp = TransformPen(target, m)
                for j, pt in enumerate(BLADE_L):
                    (tp.moveTo if j == 0 else tp.lineTo)(pt)
                tp.closePath()
            x += BLADE_L_WIDTH
            continue
        gs[glyph].draw(TransformPen(pen, m))
        gs[glyph].draw(TransformPen(bounds, m))
        x += gs[glyph].width + TRACK
    return pen.getCommands(), bounds.bounds


SCHEMES = {
    "color": (INK, SEAL),
    "color-dark": (PAPER, SEAL),
    "mono": (INK, INK),
    "mono-white": (PAPER, PAPER),
}


def svg_open(vb, label=True):
    a = ' role="img" aria-label="Sonomill"' if label else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}"{a}><title>Sonomill</title>'


def write(name, svg):
    (BRAND / name).write_text(svg + "\n", encoding="utf-8")
    return svg


def lockup(ink, accent, uid):
    """Mark + wordmark side by side; returns (svg body, width, height)."""
    x0, y0, w0, h0 = BOX["full"]
    mh = 64.0
    s = mh / h0
    cap = 26.0
    d, (wx0, _, wx1, _) = word_path(cap)
    ww = wx1 - wx0
    gap = 14.0
    mw = w0 * s
    base = mh / 2 + cap / 2 + 2  # sit the caps level with the ring, a little below the box centre
    body = (f'<g transform="scale({f(s)}) translate({f(-x0)} {f(-y0)})">{mark(FULL, ink, accent, uid)}</g>'
            f'<path transform="translate({f(mw + gap - wx0)} {f(base)})" fill="{ink}" d="{d}"/>')
    return body, mw + gap + ww + 2, mh


def main():
    BRAND.mkdir(exist_ok=True)
    fx, fy, fw, fh = BOX["full"]
    sx, sy, sw, sh = BOX["small"]
    for key, (ink, accent) in SCHEMES.items():
        write(f"mark-{key}.svg", svg_open(f"{fx} {fy} {fw} {fh}") + mark(FULL, ink, accent, f"m-{key}") + "</svg>")
        write(f"mark-small-{key}.svg", svg_open(f"{sx} {sy} {sw} {sh}") + mark(SMALL, ink, accent, f"s-{key}") + "</svg>")
        body, w, h = lockup(ink, accent, f"l-{key}")
        write(f"logo-{key}.svg", svg_open(f"0 0 {f(w)} {f(h)}") + body + "</svg>")
        d, (x0, y0, x1, y1) = word_path(40)
        write(f"wordmark-{key}.svg", svg_open(f"{f(x0 - 2)} {f(y0 - 2)} {f(x1 - x0 + 4)} {f(y1 - y0 + 4)}")
              + f'<path fill="{ink}" d="{d}"/></svg>')

    # App icon: ink tile, paper note, red sparkle. Light variant for light launchers.
    def tile(size, rx, bg, ink, cut, box, uid, pad):
        bx, by, bw, bh = box
        s = (size - 2 * pad) / max(bw, bh)
        ox = (size - bw * s) / 2 - bx * s
        oy = (size - bh * s) / 2 - by * s
        return (svg_open(f"0 0 {size} {size}") + f'<rect width="{size}" height="{size}" rx="{rx}" fill="{bg}"/>'
                f'<g transform="translate({f(ox)} {f(oy)}) scale({f(s)})">{mark(cut, ink, SEAL, uid)}</g></svg>')

    # Shapes for the React <Mark>/<Logo> components (colours come from tokens, ids from useId).
    d, (x0, y0, x1, y1) = word_path(40)
    js = ("// Generated by design-system/scripts/build_logo.py. Do not edit by hand.\n"
          f'export const MARK_VIEWBOX = "{fx} {fy} {fw} {fh}";\n'
          f'export const MARK_SMALL_VIEWBOX = "{sx} {sy} {sw} {sh}";\n'
          f"export const MARK = {mark(FULL, 'var(--ink)', 'var(--brand)', '__ID__')!r};\n"
          f"export const MARK_SMALL = {mark(SMALL, 'var(--ink)', 'var(--brand)', '__ID__')!r};\n"
          f'export const WORDMARK_VIEWBOX = "{f(x0 - 2)} {f(y0 - 2)} {f(x1 - x0 + 4)} {f(y1 - y0 + 4)}";\n'
          f'export const WORDMARK = "{d}";\n')
    (HERE / "src" / "components" / "logoArt.js").write_text(js, encoding="utf-8")

    write("app-icon.svg", tile(512, 112, INK, PAPER, FULL, BOX["full"], "ai", 76))
    write("app-icon-light.svg", tile(512, 112, PAPER, INK, FULL, BOX["full"], "al", 76))
    write("favicon.svg", tile(32, 7, INK, PAPER, SMALL, BOX["small"], "fv", 2.5))


if __name__ == "__main__":
    main()
