r"""The listener page's drawn wallpapers (roadmap 59 part 2, 21 Dec 2026): every built-in wallpaper the page offers has its
picture and the server accepts its name, the drawn set has its small picker copies, and tools/wallpapers.py still draws
them. python -m unittest tests.test_drawn_wallpapers -v
"""
import re, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
WALL = ROOT / "sonoweb" / "static" / "wall"
DRAWN = ("orbit-night", "orbit-paper", "groove-kiln", "groove-rose")


def page_walls():
    js = (ROOT / "sonoweb" / "static" / "look.js").read_text(encoding="utf-8")
    block = re.search(r"const WALLS = \{(.*?)\};", js, re.S).group(1)
    return [k.strip('"') for k in re.findall(r'("[\w-]+"|\b\w+)\s*:', block)]


class Walls(unittest.TestCase):
    def test_every_offered_wallpaper_has_a_picture_and_is_accepted(self):
        from sonoweb import lookweb
        names = page_walls()
        self.assertEqual(names[0], "none")
        for n in names[1:]:
            self.assertTrue((WALL / (n + ".jpg")).is_file(), n)
            self.assertIn(n, lookweb.WALLS)
        for n in DRAWN:
            self.assertIn(n, names)

    def test_drawn_set_is_light_to_load(self):
        css = (ROOT / "sonoweb" / "static" / "style.css").read_text(encoding="utf-8")
        for n in DRAWN:
            self.assertLess((WALL / (n + ".jpg")).stat().st_size, 450_000, n)
            thumb = WALL / "thumb" / (n + ".jpg")
            self.assertLess(thumb.stat().st_size, 40_000, n)
            self.assertIn('.w-%s { background-image: url("wall/thumb/%s.jpg"); }' % (n, n), css)

    def test_the_script_still_draws_them(self):
        import wallpapers
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(wallpapers.main(["--size", "160x100", "--out", d]), 0)
            for n in DRAWN:
                with Image.open(Path(d) / (n + ".jpg")) as im:
                    self.assertEqual(im.size, (160, 100))
                    lo, hi = im.convert("L").getextrema()
                    self.assertGreater(hi - lo, 40, n)                # a drawing, not a flat fill
            self.assertFalse((Path(d) / "thumb").exists())          # thumbnails only with the real size
            self.assertEqual(wallpapers.main(["--out", d, "nope"]), 2)


if __name__ == "__main__":
    unittest.main()
