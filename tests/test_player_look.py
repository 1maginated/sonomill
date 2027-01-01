r"""The player's colours (roadmap 79h, sonoweb/static/playerlook.js), run in node: read from the cover, but always light or dark enough
for the words on them, and the rules that keep the movement behind Calm motion.
    python -m unittest tests.test_player_look -v
"""
import json
import math
import pathlib
import re
import shutil
import subprocess
import unittest

STATIC = pathlib.Path(__file__).resolve().parents[1] / "sonoweb" / "static"
NODE = shutil.which("node")
WORDS = {"light": ((21, 21, 21), (68, 68, 68)), "dark": ((241, 241, 241), (220, 220, 220))}       # --text and the small grey words of player.css


def luminance(light, chroma, hue):
    """What a screen shows for an oklch() colour (parts it can't show are cut off, as a browser does), as WCAG luminance."""
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    q = [(light + x * a + y * b) ** 3 for x, y in ((.3963377774, .2158037573), (-.1055613458, -.0638541728), (-.0894841775, -1.2914855480))]
    rgb = [4.0767416621 * q[0] - 3.3077115913 * q[1] + .2309699292 * q[2], -1.2684380046 * q[0] + 2.6097574011 * q[1] - .3413193965 * q[2],
           -.0041960863 * q[0] - .7034186147 * q[1] + 1.7076147010 * q[2]]
    return sum(w * min(1, max(0, c)) for w, c in zip((.2126, .7152, .0722), rgb))


def grey(rgb):
    lin = [c / 255 / 12.92 if c / 255 <= .04045 else ((c / 255 + .055) / 1.055) ** 2.4 for c in rgb]
    return .2126 * lin[0] + .7152 * lin[1] + .0722 * lin[2]


@unittest.skipUnless(NODE, "node is not installed")
class Colours(unittest.TestCase):
    def ask(self, what):
        js = "globalThis.window = globalThis; Object.defineProperty(globalThis, 'navigator', { value: {}, configurable: true });\n" + (STATIC / "playerlook.js").read_text(encoding="utf-8") + """
          const L = SonoPlayerLook, of = (...c) => c.flatMap(([n, ...p]) => Array(n).fill(p)); process.stdout.write(JSON.stringify(%s));""" % what
        r = subprocess.run([NODE, "-"], input=js, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def test_words_read_on_every_colour(self):
        tables = self.ask("L._tables")
        for mode, table in tables.items():
            for light, most in table:
                for hue in range(0, 360, 5):
                    for chroma in (0, most / 2, most):
                        y = luminance(light, chroma, hue)
                        for word in WORDS[mode]:
                            w = grey(word)
                            self.assertGreaterEqual((max(w, y) + .05) / (min(w, y) + .05), 4.5, (mode, light, chroma, hue, word))

    def test_the_hue_there_is_most_of_comes_first(self):
        one, two, three = self.ask("L._hues(of([600, 30, 60, 200], [300, 230, 90, 60], [100, 10, 10, 10]))")
        self.assertTrue(250 < one[1] < 275, one)           # blue
        self.assertTrue(20 < two[1] < 50, two)             # orange
        self.assertEqual(three, one)

    def test_a_grey_cover_stays_grey(self):
        self.assertEqual(self.ask("L._hues(of([900, 120, 121, 120], [100, 20, 20, 21], [24, 200, 30, 30]))"), [[0, 0]] * 3)

    def test_a_cover_in_one_colour_gets_a_neighbour(self):
        pink, green = self.ask("[L._hues(of([1000, 240, 150, 165])), L._hues(of([1000, 20, 160, 100]))]")
        self.assertTrue(330 < pink[1][1] < 360, pink)      # towards violet, not brown
        self.assertGreater(green[1][1], green[0][1])


class Movement(unittest.TestCase):
    css = (STATIC / "player.css").read_text(encoding="utf-8")

    def test_calm_motion_stops_all_of_it(self):
        """Every animation is written for a page without Calm motion, inside the question whether the device asks for less."""
        for line in self.css.splitlines():
            if re.search(r"\banimation(-delay|-play-state)?:(?! none)", line):
                self.assertIn(":root:not([data-calm])", line)
        for block in re.findall(r"^@media [^{]*\{.*?^\}", self.css, re.S | re.M):
            if ":root:not([data-calm])" in block:
                self.assertIn("prefers-reduced-motion: no-preference", block.split("{")[0])
        self.assertRegex(self.css, r":root\[data-calm\] :is\(\.plbar, \.plfull, \.plqueue, \.plstation\) \*")
        self.assertRegex(self.css, r"prefers-reduced-motion: reduce\) \{ :is\(\.plbar")

    def test_scripts_ask_first(self):
        js = (STATIC / "playerlook.js").read_text(encoding="utf-8")
        for name in ("grow", "glide", "shift", "swap", "pop"):
            body = js[js.index(name + "("):] if "function " + name in js else js[js.index("const %s = " % name):]
            self.assertIn("still()", body[:260], name)
        for f in ("playerview.js", "playerqueue.js", "playerwords.js"):
            self.assertNotIn(".animate(", (STATIC / f).read_text(encoding="utf-8"))

    def test_nothing_moves_while_the_music_is_paused(self):
        for name in ("plsway", "plplanet", "plturn"):
            self.assertRegex(self.css, r"animation: %s [^;]*paused;" % name)
        self.assertIn("[data-sounding] .plmoon", self.css)


class Parts(unittest.TestCase):
    """A long mix on the progress bar (playerview.js): asked for once, and only where there can be parts."""
    js = (STATIC / "playerview.js").read_text(encoding="utf-8")

    def test_only_long_songs_are_asked_about(self):
        long = int(re.search(r"const LONG = (\d+)", self.js).group(1))
        self.assertLessEqual(long, 360)                    # mix_detect.py keeps the parts of files of six minutes and more
        self.assertIn("s.duration >= LONG", self.js)
        self.assertIn("PARTS.has(s.id)", self.js)

    def test_names_are_never_put_in_as_html(self):
        for use in re.findall(r"\$\{([^{}]*(?:p\.title|p\.artist|nameOf\()[^{}]*)\}", self.js[self.js.index("function partsSheet"):self.js.index("function tip(")]):
            self.assertIn("esc(", use)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_hours_are_shown_as_hours(self):
        line = next(x for x in self.js.splitlines() if x.strip().startswith("const two ="))
        r = subprocess.run([NODE, "-e", line + "; console.log([0, 65.9, 600, 3599, 3600, 40205].map(clock).join(' '))"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.strip(), "0:00 1:05 10:00 59:59 1:00:00 11:10:05")


if __name__ == "__main__":
    unittest.main()
