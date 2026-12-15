"""cover_text: the small text check that spots lyric cards and big titles (2 Dec 2026)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sonomill.covers import text as T  # noqa: E402
from sonomill.covers import router as R  # noqa: E402


def busy(w=1280, h=720, seed=0):
    a = np.random.RandomState(seed).randint(0, 255, (h // 8, w // 8, 3)).astype(np.uint8)
    return Image.fromarray(a).resize((w, h), Image.NEAREST)


class HintsTest(unittest.TestCase):
    def test_lyric_card(self):
        im = Image.new("RGB", (1280, 720), (20, 20, 30))
        boxes = [(180, 220, 900, 60), (180, 310, 800, 60), (180, 400, 850, 60)]
        r = T.hints_from_boxes(im, boxes)
        self.assertTrue(r["text_only"])
        self.assertTrue(r["has_title"])

    def test_big_title_outside_the_square(self):
        r = T.hints_from_boxes(busy(), [(60, 570, 800, 110)])
        self.assertFalse(r["text_only"])                  # a busy picture around the text: not a card
        self.assertTrue(r["has_title"])
        self.assertFalse(r["title_fits"])                 # the centre square (280..1000) cuts it

    def test_title_in_the_centre_fits(self):
        r = T.hints_from_boxes(busy(), [(470, 300, 340, 110)])
        self.assertTrue(r["has_title"] and r["title_fits"])

    def test_small_logo_is_not_a_title(self):
        r = T.hints_from_boxes(busy(), [(30, 20, 80, 30)])
        self.assertFalse(r["has_title"])
        self.assertIsNone(r["title_fits"])

    def test_no_detector_means_no_hints(self):
        with mock.patch.object(T, "_detector", return_value=None):
            self.assertEqual(T.text_hints(busy()), {})

    def test_offline_model_lookup_never_downloads(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"SONOMILL_CACHE_DIR": d}):
            os.environ.pop(T.ENV_MODEL, None)
            self.assertIsNone(T.resolve_model(allow_download=False))


class RouterTest(unittest.TestCase):
    def test_render_uses_the_text_check(self):
        with tempfile.TemporaryDirectory() as d:
            cov = Path(d)
            (cov / "orig").mkdir()
            busy().save(cov / "orig" / "abc.jpg")
            from sonomill.covers import settings as S
            cfg = S.clean({"preset": "light"})
            with mock.patch.object(T, "text_hints", return_value={"has_title": True, "text_only": True}):
                plan, img = R.render("abc", cfg, cov)
            self.assertEqual(plan["shape"], "text_card")
            self.assertEqual(plan["method"], "blur_fill")
            with mock.patch.object(T, "text_hints", return_value={}):
                plan, _ = R.render("abc", cfg, cov)
            self.assertEqual(plan["shape"], "wide")


@unittest.skipUnless(os.environ.get("SONOMILL_TEXTDET_MODEL"), "needs the PP-OCR model file")
class RealModelTest(unittest.TestCase):
    def test_finds_drawn_text(self):
        from PIL import ImageFont
        import glob
        fonts = glob.glob("/usr/share/fonts/**/DejaVuSans-Bold.ttf", recursive=True)
        if not fonts:
            self.skipTest("no font")
        im = Image.new("RGB", (1280, 720), (20, 20, 30))
        d = ImageDraw.Draw(im)
        for i, line in enumerate(["I walked along the empty road", "and every light went out"]):
            d.text((180, 260 + i * 100), line, font=ImageFont.truetype(fonts[0], 56), fill=(240, 240, 240))
        r = T.text_hints(im)
        self.assertTrue(r["text_only"])


if __name__ == "__main__":
    unittest.main()
