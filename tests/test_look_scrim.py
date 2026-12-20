r"""Roadmap 59 (20 Dec 2026): in light mode the white wash over the listener's wallpaper is only as strong as the
picture needs (sonoweb/static/look.js scrimA, style.css --scrim-a), the on-wallpaper text gets a tight halo instead of a
wide pale glow, and the "Remove ... picture" buttons line up under their boxes. Runs the real look.js in node.
    python -m unittest tests.test_look_scrim -v
"""
import json
import unittest

from tests.test_per_user_look import FAKE_DOM, LOOK, NODE, ROOT, run_node

CSS = (ROOT / "sonoweb" / "static" / "style.css").read_text(encoding="utf-8")


def contrast_with_dark_text(lum, a):
    """WCAG contrast of the page's text (#151515) on a picture of relative luminance `lum` under a white wash `a`."""
    white = 0.904                                       # rgb(244 244 244)
    under = a * white + (1 - a) * lum
    return (under + 0.05) / (0.0075 + 0.05)


@unittest.skipUnless(NODE, "node is not installed")
class Scrim(unittest.TestCase):
    def alpha(self, pictures):
        src = LOOK.read_text(encoding="utf-8")
        return run_node(FAKE_DOM + src + "\nconsole.log(JSON.stringify(%s.map((px) => SonoLook._scrimA(px))));"
                        % json.dumps(pictures))

    def test_bright_pictures_keep_their_colours_dark_ones_still_read(self):
        bright = [[230, 220, 200]] * 50
        mid = [[90, 110, 120]] * 50
        dark = [[20, 22, 30]] * 50
        black = [[0, 0, 0]] * 50
        a_bright, a_mid, a_dark, a_black = self.alpha([bright, mid, dark, black])
        self.assertEqual(a_bright, 0.08)                # far lighter than the old fixed .30
        self.assertLess(a_mid, 0.30)
        self.assertLess(a_bright, a_mid)
        self.assertLess(a_mid, a_dark)
        self.assertLessEqual(a_black, 0.58)
        for px, a in ((mid, a_mid), (dark, a_dark), (black, a_black)):
            lum = 0.2126 * (px[0][0] / 255) ** 2.2 + 0.7152 * (px[0][1] / 255) ** 2.2 + 0.0722 * (px[0][2] / 255) ** 2.2
            self.assertGreaterEqual(contrast_with_dark_text(lum, a), 4.4, (px[0], a))

    def test_the_darker_parts_decide(self):
        # mostly bright sky with a dark third at the bottom: the wash follows the dark part, not the average
        sky = [[235, 240, 250]] * 60 + [[25, 25, 25]] * 40
        a_sky, a_bright = self.alpha([sky, [[235, 240, 250]] * 100])
        self.assertGreater(a_sky, a_bright)

    def test_no_pixels_no_value(self):
        self.assertEqual(self.alpha([[]]), [None])


class Styles(unittest.TestCase):
    def test_the_light_wash_uses_the_value_and_falls_back(self):
        self.assertIn("rgb(244 244 244 / var(--scrim-a, .30))", CSS)
        self.assertIn("min(.58, calc(var(--scrim-a, .30) + .12))", CSS)

    def test_the_remove_buttons_line_up(self):
        js = LOOK.read_text(encoding="utf-8")
        self.assertEqual(js.count('class="small-btn drop-rm"'), 2)
        self.assertIn(".drop-rm { display: block; margin: 8px 0 0 auto; }", CSS)

    def test_tight_halo(self):
        self.assertNotIn("0 1px 18px", CSS)


if __name__ == "__main__":
    unittest.main()
