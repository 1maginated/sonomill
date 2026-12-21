"""19 Dec 2026 (roadmap 31c): one designed banner opens the README instead of three loose screenshots, and the script that
draws it still draws the same picture."""
import importlib.util, unittest
from pathlib import Path

from PIL import Image, ImageChops, ImageFont, ImageStat

REPO = Path(__file__).resolve().parents[1]
BANNER = REPO / "docs" / "media" / "sonomill-banner.webp"
SCRIPT = REPO / "design-system" / "scripts" / "readme-banner" / "banner.py"


def woff2_ok():
    try:
        ImageFont.truetype(str(REPO / "site" / "fonts" / "Oswald-var.woff2"), 20)
        return True
    except OSError:
        return False


class ReadmeBannerTest(unittest.TestCase):
    def test_banner_opens_the_readme(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        top = readme[:readme.index("**Sonomill is the all-in-one companion")]
        self.assertIn('src="docs/media/sonomill-banner.webp"', top)
        for old in ("dashboard-today.webp", "listener-home.webp", "listener-find.webp"):
            self.assertNotIn(old, top)
        alt = top[top.index('alt="'):]
        self.assertIn("demo data", alt)

    def test_banner_size(self):
        with Image.open(BANNER) as im:
            self.assertEqual(im.size, (1600, 800))
            self.assertEqual(im.mode, "RGBA")          # rounded corners stay see-through on GitHub's dark theme

    def test_uses_the_readme_screenshots(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for name in ("dashboard-today.webp", "listener-home.webp", "listener-find.webp"):
            self.assertIn(name, src)
            self.assertTrue((REPO / "site" / "img" / name).is_file(), name)

    @unittest.skipUnless(woff2_ok(), "this Pillow's FreeType cannot read woff2 fonts")
    def test_script_draws_the_same_banner(self):
        spec = importlib.util.spec_from_file_location("banner_under_test", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        drawn = mod.draw()
        with Image.open(BANNER) as saved:
            diff = ImageChops.difference(drawn.convert("RGB"), saved.convert("RGB"))
        self.assertLess(max(ImageStat.Stat(diff).mean), 6.0)


if __name__ == "__main__":
    unittest.main()
