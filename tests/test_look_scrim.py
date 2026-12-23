r"""Roadmap 59: the listener's wallpaper is shown as it is, and the words on it still read. 20 to 22 Dec 2026 a wash over the whole
picture did that, and a picture just over the "mostly dark" line got 40 to 52% white while one just under it got none. Since 23 Dec
only the words have a backing of their own, as strong as the picture needs (sonoweb/static/look.js fit(), style.css --word-a), and
the glass cards a fuller fill (--card-a). Runs the real look.js in node.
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
LIGHT, META, DIM, CARD = (241, 241, 241), (166, 170, 176), (12, 12, 14), (34, 32, 32)      # dark mode: text, small text, wash, cards


@unittest.skipUnless(NODE, "node is not installed")
class Fit(unittest.TestCase):
    def fit(self, pictures):
        src = LOOK.read_text(encoding="utf-8")
        return run_node(FAKE_DOM + src + "\nconsole.log(JSON.stringify(%s.map((px) => SonoLook._fit(px))));" % json.dumps(pictures))

    def reads(self, px, f, share=.85, least=4.5, name=""):
        """The words and the cards' small text, in light and in dark mode, on that share of the picture (cards: 70%)."""
        night = [[.7 * c + .3 * d for c, d in zip(p, DIM)] for p in px]
        for what, rgb, over, a, under, part in (
                ("words", WHITE if f["white"] else TEXT, DIM if f["white"] else WASH, f["words"], px, share), ("card", SMALL, WHITE, f["card"], px, .7),
                ("dark mode words", LIGHT, DIM, f["wordsDark"], night, share), ("dark mode card", META, CARD, f["cardDark"], night, .7)):
            ok = sum(contrast(rgb, over, a, p) >= least for p in under)
            self.assertGreaterEqual(ok, part * len(under), (name, what, a))

    def test_no_jump_from_the_darkest_to_the_brightest_picture(self):
        """23 Dec: a photo a little brighter than the cutoff got nearly the most wash. Plain, soft and busy pictures, a step at a time."""
        for spread in (0, 40, 90):
            pics = [[[max(0, min(255, g + round(spread * (i / 24.5 - 1))))] * 3 for i in range(50)] for g in range(0, 256, 3)]
            fits = self.fit(pics)
            for px, f in zip(pics, fits):
                self.reads(px, f, name=(spread, px[25]))
            for k in ("words", "wordsDark", "card", "cardDark"):
                step = max(abs(x[k] - y[k]) for x, y in zip(fits, fits[1:]))
                self.assertLessEqual(step, .09, (spread, k))
            white = [f["white"] for f in fits]
            self.assertEqual(white, sorted(white, reverse=True), "white words on the darker ones, and one change on the way")
            self.assertEqual((white[0], white[-1]), (True, False))
            self.assertEqual((fits[0]["words"], fits[-1]["words"]), (0, 0), "nothing behind words that read anyway")
            if not spread:
                self.assertLessEqual(max(f["words"] for f in fits), .12)

    def test_a_mid_dark_photo_keeps_its_colours(self):
        """About the picture this was found with: dark hair and clothes, green leaves, some skin."""
        photo = [[30, 26, 40]] * 45 + [[70, 120, 50]] * 30 + [[110, 160, 80]] * 15 + [[250, 225, 210]] * 10
        f, = self.fit([photo])
        self.assertTrue(f["white"])
        self.assertLess(f["words"], .35)
        self.reads(photo, f)

    def test_a_half_and_half_picture(self):
        px = [[8, 8, 8]] * 25 + [[250, 250, 250]] * 25
        f, = self.fit([px])
        self.assertLess(f["words"], .62)
        self.reads(px, f)

    def test_no_pixels_no_value(self):
        self.assertEqual(self.fit([[]]), [None])

    def test_words_on_every_offered_wallpaper_read(self):
        """On a computer and on a phone (which shows only the middle of a wide picture). The page reads a small copy of the picture, so
        a fine pattern can land a little under."""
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
        fits = self.fit(small)
        self.assertEqual({f["white"] for f in fits}, {True, False})
        for n, f, px in zip(names, fits, full):
            self.reads(px, f, share=.75, least=4.2, name=n)


class Styles(unittest.TestCase):
    def rule(self, sel):
        self.assertEqual(CSS.count(sel + " {"), 1, sel)
        return " ".join(CSS.split(sel + " {", 1)[1].split("}", 1)[0].split())

    def test_no_wash_over_a_picture_that_was_read(self):
        for state, theme in (("read", "light"), ("dark", "light"), ("read", "dark")):       # the same in Auto as when it is picked
            picked = self.rule(':root[data-wall-%s][data-theme="%s"]' % (state, theme))
            auto = CSS.split("@media (prefers-color-scheme: %s) {\n  :root[data-wall" % theme, 1)[1].split("\n}\n", 1)[0]
            auto = auto.split(":root[data-wall-%s]:not([data-theme]) {" % state, 1) if theme == "light" else ["", auto.split("{", 1)[1]]
            self.assertEqual(" ".join(auto[1].split("}", 1)[0].split()), picked, (state, theme))
        self.assertIn("--wall-wash: linear-gradient(transparent, transparent)", self.rule(':root[data-wall-read][data-theme="light"]'))
        self.assertIn("rgb(12 12 14 / .30), rgb(12 12 14 / .42)", self.rule(':root[data-wall-read][data-theme="dark"]'))
        self.assertNotRegex(CSS, r"--(scrim|dim)-a")
        strongest = [float(a) for a in re.findall(r"rgb\(244 244 244 / (\.\d+)\)", CSS)]
        self.assertLessEqual(max(strongest), .42)                                # only over a picture that can't be read

    def test_look_js_sets_what_the_styles_use(self):
        js = LOOK.read_text(encoding="utf-8")
        for name in ("--word-a", "--word-dark-a", "--card-a", "--card-dark-a"):
            self.assertIn('"%s":' % name, js)
            self.assertIn("var(%s, " % name, CSS)
        for attr in ("data-wall-read", "data-wall-dark"):
            self.assertIn('toggleAttribute("%s"' % attr, js)
        self.assertIn("rgb(var(--word-bg) / var(--word-now))", CSS)
        self.assertIn('.onwall, .calm.onwall, .sect, .shelfwrap > .muted { color: var(--on-wall);', CSS)
        self.assertEqual(CSS.count("--text-2: #474747; --text-meta: #474747;"), 2)

    def test_the_remove_buttons_line_up(self):
        js = LOOK.read_text(encoding="utf-8")
        self.assertEqual(js.count('class="small-btn drop-rm"'), 2)
        self.assertIn(".drop-rm { display: block; margin: 8px 0 0 auto; }", CSS)

    def test_tight_halo(self):
        self.assertNotIn("0 1px 18px", CSS)


if __name__ == "__main__":
    unittest.main()
