"""11 Dec 2026 (roadmap item 9, TODO-13): design-system/DESIGN.md is the short design brief agents read. Its colours
(OKLCH), type scale, radii and spacing are copies of design-system/tokens/tokens.css; this test fails when they drift."""
import math, re, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DS = REPO / "design-system"


def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def oklch(hexcolor):
    h = hexcolor.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r, g, b = (_lin(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    bb = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return L * 100, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def tokens():
    css = (DS / "tokens" / "tokens.css").read_text(encoding="utf-8")
    light = css.split(':root[data-theme="dark"]', 1)[0]
    dark = css.split(':root[data-theme="dark"]', 1)[1].split("}", 1)[0]
    pick = lambda block: dict(re.findall(r"--([a-z0-9-]+):\s*([^;]+);", block))
    return pick(light), pick(dark)


def front_matter():
    text = (DS / "DESIGN.md").read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, "DESIGN.md starts with a front matter block"
    return text, m.group(1)


def section(fm, name):
    m = re.search(r"(?m)^%s:\n((?:  .*\n?)+)" % name, fm)
    assert m, name
    return m.group(1)


class DesignMdTest(unittest.TestCase):
    def test_has_the_sections(self):
        text, _ = front_matter()
        for h in ("## Colors", "## Type", "## Spacing", "## Radius", "## Shadow", "## Components", "## Glass"):
            self.assertIn(h, text)

    def test_colours_match_tokens(self):
        _, fm = front_matter()
        light, dark = tokens()
        rows = re.findall(r'(?m)^  ([a-z0-9-]+): "oklch\(([\d.]+)% ([\d.]+) ([\d.]+)\)"', section(fm, "colors"))
        self.assertGreater(len(rows), 20)
        for key, L, C, H in rows:
            is_dark = key.endswith("-dark")
            name = key[:-5] if is_dark else key
            src = (dark if is_dark else light).get(name)
            self.assertIsNotNone(src, "--%s is in tokens.css" % name)
            src = src.strip()
            if src.startswith("var("):
                src = light[src[6:-1]].strip()
            self.assertRegex(src, r"^#[0-9a-fA-F]{3,6}$", key)
            l2, c2, h2 = oklch(src)
            self.assertAlmostEqual(float(L), l2, delta=0.11, msg=key)
            self.assertAlmostEqual(float(C), c2, delta=0.0011, msg=key)
            if c2 > 0.002:
                self.assertLessEqual(min(abs(float(H) - h2), 360 - abs(float(H) - h2)), 1, key)

    def test_type_radius_spacing_match_tokens(self):
        _, fm = front_matter()
        light, _ = tokens()
        for key, size, lh in re.findall(r"(?m)^  ([a-z-]+): \{fontFamily: \w+, fontSize: (\d+)px, lineHeight: (\d+)px",
                                        section(fm, "typography")):
            name = {"page-title": "page"}.get(key, key)
            self.assertEqual(light["fs-" + name].strip(), size + "px", key)
            self.assertEqual(light["lh-" + name].strip(), lh + "px", key)
        for key, v in re.findall(r"(?m)^  ([a-z0-9-]+): (\d+px)", section(fm, "rounded")):
            self.assertEqual(light["r-" + key].strip(), v, key)
        for key, v in re.findall(r"(?m)^  ([a-z0-9-]+): (\d+px)", section(fm, "spacing")):
            self.assertEqual(light[key].strip(), v, key)

    def test_glass_is_limited(self):
        text, _ = front_matter()
        self.assertIn("**cards, nav bars and buttons\nonly**", text)


if __name__ == "__main__":
    unittest.main()
