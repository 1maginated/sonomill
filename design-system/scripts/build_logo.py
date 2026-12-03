"""Build the Sonomill signal-to-library mark and wordmark as SVG."""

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
TRACK = -0.03 * upm


def word_path(text, size):
    s = size / upm
    pen, x = SVGPathPen(gs), 0.0
    bp = BoundsPen(gs)
    for ch in text:
        glyph = cmap[ord(ch)]
        gs[glyph].draw(TransformPen(pen, (s, 0, 0, -s, x * s, 0)))
        gs[glyph].draw(TransformPen(bp, (1, 0, 0, 1, x, 0)))
        x += gs[glyph].width + TRACK
    return pen.getCommands(), (x - TRACK) * s, bp.bounds


def mark(ink, accent):
    return (f'<path d="M6 31 H12 L17 22 L22 40 L28 15 L34 36 L39 29 C43 22 53 25 55 31 '
            f'C56 37 50 39 43 41 C35 43 36 51 44 51 H58" fill="none" stroke="{ink}" stroke-width="5.5" '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="M44 51 H58" fill="none" stroke="{accent}" stroke-width="5.5" stroke-linecap="round"/>')


SCHEMES = {
    "color": ("#121212", "#ff2b4b", "#121212"),
    "color-dark": ("#efede8", "#ff627a", "#efede8"),
    "mono": ("#121212", "#121212", "#121212"),
    "mono-white": ("#efede8", "#efede8", "#efede8"),
}


def write(name, svg):
    (BRAND / name).write_text(svg + "\n", encoding="utf-8")


def main():
    BRAND.mkdir(exist_ok=True)
    d, w, (xmin, ymin, xmax, ymax) = word_path("sonomill", 40)
    top, bottom = -ymax * 40 / upm, -ymin * 40 / upm
    height, gap, baseline = 64, 12, 32 - (top + bottom) / 2
    width = 64 + gap + w + 2
    for key, (ink, accent, word) in SCHEMES.items():
        title = "<title>Sonomill</title>"
        lockup = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.1f} {height}" role="img" aria-label="Sonomill">{title}'
                  f'{mark(ink, accent)}<path transform="translate({64 + gap:.2f} {baseline:.2f})" fill="{word}" d="{d}"/></svg>')
        write(f"logo-{key}.svg", lockup)
        write(f"mark-{key}.svg", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="Sonomill">{title}{mark(ink, accent)}</svg>')
    write("app-icon.svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="Sonomill"><title>Sonomill</title>'
          '<rect width="512" height="512" rx="112" fill="#121212"/>'
          f'<g transform="translate(48 48) scale(6.5)">{mark("#efede8", "#ff2b4b")}</g></svg>')
    write("favicon.svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><title>Sonomill</title>'
          '<rect width="32" height="32" rx="7" fill="#121212"/>'
          f'<g transform="translate(2 2) scale(.4375)">{mark("#efede8", "#ff2b4b")}</g></svg>')


if __name__ == "__main__":
    main()
