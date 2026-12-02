"""Build the Sonomill logo SVGs: the record mark plus a 'sonomill' wordmark outlined from Manrope 800.

Run: python design-system/scripts/build_logo.py   (needs: pip install fonttools brotli)
Writes design-system/brand/*.svg. Outlined text means the logo looks the same without the font installed.
"""
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.boundsPen import BoundsPen

HERE = Path(__file__).resolve().parent.parent
BRAND = HERE / "brand"
font = instantiateVariableFont(TTFont(HERE / "fonts" / "Manrope-var.woff2"), {"wght": 800})
gs, cmap, upm = font.getGlyphSet(), font.getBestCmap(), font["head"].unitsPerEm
TRACK = -0.03 * upm  # matches --track-display


def word_path(text, size):
    """Outline `text` at font size `size` px with the baseline at y=0. Returns (path d, width, cap top)."""
    s = size / upm
    pen = SVGPathPen(gs)
    x = 0.0
    bp = BoundsPen(gs)
    for ch in text:
        g = cmap[ord(ch)]
        tp = TransformPen(pen, (s, 0, 0, -s, x * s, 0))
        gs[g].draw(tp)
        gs[g].draw(TransformPen(bp, (1, 0, 0, 1, x, 0)))
        x += gs[g].width + TRACK
    width = (x - TRACK) * s
    return pen.getCommands(), width, bp.bounds


def mark(cx, cy, r, disc, label, hole, groove):
    """The record mark: a disc, two grooves, the label and the spindle hole."""
    g1, g2 = r * 0.80, r * 0.62
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{disc}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{g1:.2f}" fill="none" stroke="{groove}" stroke-width="{r*0.045:.2f}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{g2:.2f}" fill="none" stroke="{groove}" stroke-width="{r*0.045:.2f}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r*0.40:.2f}" fill="{label}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r*0.10:.2f}" fill="{hole}"/>')


SCHEMES = {
    # name: disc, label, hole, groove, word
    "color": ("#0a0a0a", "#e3311b", "#ffffff", "rgba(255,255,255,.16)", "#0a0a0a"),
    "color-dark": ("#f4f4f4", "#ff5a3f", "#121212", "rgba(0,0,0,.14)", "#f4f4f4"),
    "mono": ("#0a0a0a", "#ffffff", "#0a0a0a", "rgba(255,255,255,.16)", "#0a0a0a"),
    "mono-white": ("#ffffff", "#0a0a0a", "#ffffff", "rgba(0,0,0,.14)", "#ffffff"),
}


def write(name, svg):
    (BRAND / name).write_text(svg + "\n", encoding="utf-8")


def main():
    BRAND.mkdir(exist_ok=True)
    size = 40
    d, w, (xmin, ymin, xmax, ymax) = word_path("sonomill", size)
    s = size / upm
    top, bottom = -ymax * s, -ymin * s  # cap/ascender top and descender bottom in px
    r = 22
    gap = 12
    height = 48
    base = height / 2 + (top + bottom) / -2  # centre the word's ink box on the mark
    W = 2 * r + gap + w + 2
    for key, (disc, label, hole, groove, word) in SCHEMES.items():
        title = "<title>Sonomill</title>"
        lockup = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.1f} {height}" role="img" aria-label="Sonomill">{title}'
                  f'{mark(r + 1, height / 2, r, disc, label, hole, groove)}'
                  f'<path transform="translate({2 * r + gap + 1:.2f} {base:.2f})" fill="{word}" d="{d}"/></svg>')
        write(f"logo-{key}.svg", lockup)
        write(f"mark-{key}.svg", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" role="img" aria-label="Sonomill">{title}'
                                 f'{mark(24, 24, 23, disc, label, hole, groove)}</svg>')
    # app icon: the mark on a rounded ink square (also the favicon source)
    write("app-icon.svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="Sonomill"><title>Sonomill</title>'
          '<rect width="512" height="512" rx="112" fill="#0a0a0a"/>'
          + mark(256, 256, 176, "#f4f4f4", "#e3311b", "#0a0a0a", "rgba(0,0,0,.14)") + "</svg>")
    write("favicon.svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
          '<style>.d{fill:#0a0a0a}.h{fill:#fff}@media(prefers-color-scheme:dark){.d{fill:#f4f4f4}.h{fill:#121212}}</style>'
          '<circle class="d" cx="16" cy="16" r="15"/><circle cx="16" cy="16" r="6" fill="#e3311b"/><circle class="h" cx="16" cy="16" r="1.6"/></svg>')
    print("wrote", sorted(p.name for p in BRAND.glob("*.svg")))


if __name__ == "__main__":
    main()
