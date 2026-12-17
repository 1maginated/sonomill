"""The social card PNG: right size, the same file in both places, and no ink near its edges."""
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CARD = ROOT / "design-system" / "social" / "sonomill-social-preview.png"
SITE = ROOT / "site" / "social-preview.png"
MARGIN = 32  # card.html keeps text 40 px in; allow for blur and glow


class SocialCardTests(unittest.TestCase):
    def test_size(self):
        with Image.open(CARD) as im:
            self.assertEqual(im.size, (1280, 640))

    def test_site_copy_matches(self):
        self.assertEqual(CARD.read_bytes(), SITE.read_bytes())

    def test_no_dark_ink_at_the_edges(self):
        # Text and outlines are near-black; nothing that dark may sit in the outer margin,
        # or a glyph has been cut by the edge.
        with Image.open(CARD) as im:
            px = im.convert("L").load()
            w, h = im.size
        dark = []
        for x in range(w):
            for y in range(h):
                if (x < MARGIN or y < MARGIN or x >= w - MARGIN or y >= h - MARGIN) and px[x, y] < 60:
                    dark.append((x, y))
                    if len(dark) > 5:
                        break
        self.assertEqual(dark, [], f"dark pixels at the card's edge: {dark[:5]}")

    def test_headline_leans_forward_and_is_not_cut(self):
        # card.html leans each headline line with skewX(-9deg): the left edge of the first
        # letter sits further right at the top than at the bottom. A flat or backward edge
        # means the line was cut or skewed the wrong way.
        with Image.open(CARD) as im:
            px = im.convert("L").load()

        def left_edge(y):
            for x in range(30, 140):
                if px[x, y] < 60:
                    return x
            return None

        for top, bottom in ((160, 206), (298, 354)):  # "THE ..." and "NAVIDROME."
            a, b = left_edge(top), left_edge(bottom)
            self.assertIsNotNone(a)
            self.assertIsNotNone(b)
            self.assertGreaterEqual(a - b, 5, f"rows {top}-{bottom}: left edge {a} then {b}")


if __name__ == "__main__":
    unittest.main()
