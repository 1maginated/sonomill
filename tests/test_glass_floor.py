r"""Dashboard liquid glass keeps panels readable at every slider position (14 Dec 2026, owner's bug report).

At the top of the Settings > Configuration glass slider the blur fell to 2px and the panel tint to about 30% (light) or
58% (dark), so the Song requests panel's text sat almost straight on the wallpaper. This reads css/glass.css and works
out each panel tint and the blur at --lg = 1, the clearest setting.
    python -m unittest tests.test_glass_floor -v
"""
import os, re, unittest

CSS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard", "static", "app", "css", "glass.css")
PANELS = ("--surface", "--side", "--surface-2", "--surface-3")


def block(css, selector):
    m = re.search(re.escape(selector.rstrip(" {")) + r"\s*\{(.*?)\n\}", css, re.S)
    assert m, selector
    return m.group(1)


def alpha_at_max(decl):
    """calc(A - var(--lg) * B) at --lg = 1."""
    m = re.search(r"/ calc\(([\d.]+) - var\(--lg\) \* ([\d.]+)\)", decl)
    assert m, decl
    return float(m.group(1)) - float(m.group(2))


class GlassFloor(unittest.TestCase):
    def setUp(self):
        with open(CSS, encoding="utf-8") as f:
            self.css = f.read()

    def _check(self, selector, floor):
        body = block(self.css, selector)
        for name in PANELS:
            decl = re.search(r"\n\s*%s: ([^;]+);" % re.escape(name), body).group(1)
            self.assertGreaterEqual(round(alpha_at_max(decl), 3), floor, "%s %s" % (selector, name))

    def test_light_panels_keep_a_tint(self):
        self._check("html[data-glass] {", .55)

    def test_dark_panels_keep_a_tint(self):
        self._check('html[data-theme="dark"][data-glass] {', .70)

    def test_blur_never_drops_below_ten_pixels(self):
        m = re.search(r"--gl-blur: calc\((\d+)px \+ \(1 - var\(--lg\)\) \* (\d+)px\);", self.css)
        self.assertTrue(m)
        self.assertGreaterEqual(int(m.group(1)), 10)


if __name__ == "__main__":
    unittest.main()
