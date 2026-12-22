r"""Roadmap 59 (20 Dec 2026): in light mode the white wash over the listener's wallpaper is only as strong as the
picture needs (sonoweb/static/look.js scrimA, style.css --scrim-a), the on-wallpaper text gets a tight halo instead of a
wide pale glow, and the "Remove ... picture" buttons line up under their boxes. 22 Dec: on a mostly dark picture the words
straight on it are white and the wash goes. Runs the real look.js in node.
    python -m unittest tests.test_look_scrim -v
"""
import json
import re
import unittest

from tests.test_per_user_look import FAKE_DOM, LOOK, NODE, ROOT, run_node

CSS = (ROOT / "sonoweb" / "static" / "style.css").read_text(encoding="utf-8")


def luminance(rgb):
    return sum(w * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
               for w, c in zip((0.2126, 0.7152, 0.0722), (v / 255 for v in rgb)))


def contrast(rgb, over, a, under):
    """WCAG contrast of the colour `rgb` on `under` with a layer `over` of strength `a` on it, mixed the way a browser does."""
    x, y = sorted((luminance(rgb), luminance([a * o + (1 - a) * u for o, u in zip(over, under)])))
    return (y + 0.05) / (x + 0.05)


TEXT, SMALL, WHITE, WASH = (21, 21, 21), (71, 71, 71), (255, 255, 255), (244, 244, 244)      # #151515, #474747
LIGHT, DIM = (241, 241, 241), (12, 12, 14)                     # dark mode's text and wash


@unittest.skipUnless(NODE, "node is not installed")
class Scrim(unittest.TestCase):
    def ask(self, name, pictures):
        src = LOOK.read_text(encoding="utf-8")
        return run_node(FAKE_DOM + src + "\nconsole.log(JSON.stringify(%s.map((px) => SonoLook.%s(px))));"
                        % (json.dumps(pictures), name))

    def alpha(self, pictures):
        return self.ask("_scrimA", pictures)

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
            self.assertGreaterEqual(contrast(TEXT, WASH, a, px[0]), 4.4, (px[0], a))

    def test_the_darker_parts_decide(self):
        # mostly bright sky with a dark third at the bottom: the wash follows the dark part, not the average
        sky = [[235, 240, 250]] * 60 + [[25, 25, 25]] * 40
        a_sky, a_bright = self.alpha([sky, [[235, 240, 250]] * 100])
        self.assertGreater(a_sky, a_bright)

    def test_no_pixels_no_value(self):
        self.assertEqual(self.alpha([[]]), [None])

    def dark(self, pictures):
        return self.ask("_wallDark", pictures)

    def test_dark_mode_only_dims_a_bright_picture_more(self):
        night, paper = [20, 22, 30], [235, 230, 220]
        a_night, a_paper, a_none = self.ask("_dimA", [[night] * 50, [paper] * 50, []])
        self.assertEqual((a_night, a_none), (0.42, None))           # as it always was
        self.assertLessEqual(a_paper, 0.70)                         # never more than at the bottom of the screen
        self.assertGreaterEqual(contrast(LIGHT, DIM, a_paper, paper), 4.5)

    def test_only_a_mostly_dark_picture_gets_white_words(self):
        night, paper = [20, 22, 30], [235, 230, 220]
        self.assertEqual(self.dark([[night] * 50, [paper] * 50, [night] * 40 + [paper] * 10, [night] * 25 + [paper] * 25, []]),
                         [True, False, True, False, False])

    def test_words_on_every_offered_wallpaper_read(self):
        """At least 70% of what a screen shows of each picture gives the words on it about 4.5:1, white or dark, at both ends
        of the wash (the page reads a small copy of the picture, so a fine pattern can land a little under), on a computer and on a phone (which shows only the middle of a wide picture)."""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("needs Pillow")
        src, sizes = LOOK.read_text(encoding="utf-8"), ((1920, 1080), (1366, 768), (390, 844))
        names, small, full = [], [], []
        for f in sorted((ROOT / "sonoweb" / "static" / "wall").glob("*.jpg")):
            with Image.open(f) as im:
                im = im.convert("RGB")
                boxes = run_node(FAKE_DOM + src + "\nconsole.log(JSON.stringify(%s.map((s) => SonoLook._shown(%d, %d, ...s))));"
                                 % (json.dumps(sizes), *im.size))
                for size, (x, y, w, h) in zip(sizes, boxes):
                    self.assertAlmostEqual(w / h, size[0] / size[1], 3)
                    part = im.crop([round(v) for v in (x, y, x + w, y + h)])
                    names.append((f.stem, size))
                    small.append([list(p) for p in zip(*[iter(part.resize((24, 16)).tobytes())] * 3)])
                    full.append(list(zip(*[iter(part.resize((96, 60)).tobytes())] * 3)))
        dark = self.dark(small)
        self.assertIn(True, dark)
        self.assertIn(False, dark)
        for n, a, px in zip(names, self.ask("_dimA", small), full):               # dark mode
            got = sorted(contrast(LIGHT, DIM, a, p) for p in px)
            self.assertGreaterEqual(got[int(len(got) * .3)], 4.2, (n, "dark mode", a))
        for n, d, a, px in zip(names, dark, self.alpha(small), full):
            for wash in ((0,) if d else (a, min(.58, a + .12))):
                got = sorted(contrast(WHITE if d else TEXT, WASH, wash, p) for p in px)
                self.assertGreaterEqual(got[int(len(got) * .3)], 4.2, (n, d, wash))


class Styles(unittest.TestCase):
    def test_the_light_wash_uses_the_value_and_falls_back(self):
        self.assertIn("rgb(244 244 244 / var(--scrim-a, .30))", CSS)
        self.assertIn("min(.58, calc(var(--scrim-a, .30) + .12))", CSS)

    def test_a_dark_picture_in_light_mode(self):
        self.assertIn('.onwall, .calm.onwall, .sect, .shelfwrap > .muted { color: var(--on-wall);', CSS)
        rules = [CSS.split(s + " {", 1)[1].split("}", 1)[0] for s in
                 (':root[data-wall-dark][data-theme="light"]', ":root[data-wall-dark]:not([data-theme])")]
        self.assertEqual(*(" ".join(r.split()) for r in rules))                  # the same in Light and in Auto
        self.assertIn("--on-wall: #fff", rules[0])
        fills = [float(f) for f in re.findall(r"255 / (\.\d+)\)", rules[0])]
        for fill in fills:                                                       # the cards' own dark text, over black
            self.assertGreaterEqual(contrast(SMALL, WHITE, fill, (0, 0, 0)), 4.5, fill)
        self.assertEqual((len(fills), CSS.count("--text-2: #474747; --text-meta: #474747;")), (2, 2))
        # these are for light mode only: every rule for a dark picture names Light, or Auto inside "prefers light"
        self.assertEqual(CSS.count("[data-wall-dark]"), 2)
        self.assertIn("@media (prefers-color-scheme: light) {\n  :root[data-wall]:not([data-theme])", CSS)

    def test_the_dark_wash_uses_the_value(self):
        self.assertEqual(CSS.count("rgb(12 12 14 / var(--dim-a, .42)), rgb(12 12 14 / .70)"), 2)

    def test_the_remove_buttons_line_up(self):
        js = LOOK.read_text(encoding="utf-8")
        self.assertEqual(js.count('class="small-btn drop-rm"'), 2)
        self.assertIn(".drop-rm { display: block; margin: 8px 0 0 auto; }", CSS)

    def test_tight_halo(self):
        self.assertNotIn("0 1px 18px", CSS)


if __name__ == "__main__":
    unittest.main()
