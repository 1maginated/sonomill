r"""Cover settings and the cover router (2 Dec 2026). Temp config and temp covers folder; synthetic pictures; nothing online.
    python -m unittest tests.test_cover_settings -v
"""
import io, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

from sonomill.covers import settings as S  # noqa: E402
from sonomill.covers import router as R  # noqa: E402


def noisy(w, h, seed=1):
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 255, (h, w, 3), dtype=np.uint8))


def inset_on_blur(w=1280, h=720, iw=400, ih=600, seed=2):
    """a sharp picture (iw x ih) centred on a blurred copy of itself, the 'Official Audio' / panel layout."""
    pic = noisy(iw, ih, seed)
    bg = pic.resize((w, h)).filter(ImageFilter.GaussianBlur(30))
    bg.paste(pic, ((w - iw) // 2, (h - ih) // 2))
    return bg


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / "config.json"
        self.cfg.write_text(json.dumps({"covers": "x", "laptop_ip": "10.0.0.5"}), encoding="utf-8")
        self.covers = Path(self.tmp.name) / "covers"
        p = mock.patch.object(S, "CONFIG", self.cfg)
        p.start(); self.addCleanup(p.stop)
        S._cache["v"] = None

    def tearDown(self):
        self.tmp.cleanup()


class SettingsTest(Base):
    def test_defaults_are_light_with_official_art_off(self):
        c = S.load(True)
        self.assertEqual(c["preset"], "light")
        self.assertEqual(c["official_art"], "off")      # owner, 2 Dec 2026: off by default, can be switched on
        self.assertEqual(c["ai_where"], "off")
        self.assertFalse(S.ai_on(c))

    def test_clean_drops_bad_values(self):
        c = S.clean({"preset": "ultra", "official_art": 3, "ai_per_night": "-5", "shapes": {"wide": "explode"}, "junk": 1})
        self.assertEqual(c["preset"], "light")
        self.assertEqual(c["official_art"], "off")
        self.assertEqual(c["ai_per_night"], 0)
        self.assertEqual(c["shapes"]["wide"], "smart_crop")
        self.assertNotIn("junk", c)

    def test_save_backs_up_and_keeps_other_blocks(self):
        new, diff = S.save({"preset": "best", "ai_where": "local"})
        self.assertEqual(diff, ["ai_where", "preset", "shapes"])
        raw = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(raw["covers"], "x")
        self.assertEqual(raw["cover_processing"]["shapes"], S.PRESETS["best"])
        self.assertTrue(list(self.cfg.parent.glob("config.json.bak-covers-*")))
        self.assertEqual(S.save({"preset": "best"})[1], [])          # nothing changed: no write

    def test_light_never_uses_ai_even_when_ai_is_set(self):
        S.save({"ai_where": "local"})
        c = S.load(True)
        self.assertFalse(S.ai_on(c))
        self.assertEqual(S.decide("text_card", c)["method"], "blur_fill")

    def test_best_with_ai_off_falls_back_to_cpu(self):
        S.save({"preset": "best"})
        c = S.load(True)
        self.assertEqual(S.decide("wide_title", c, content="art")["method"], "blur_fill")
        self.assertEqual(S.decide("inset_rect", c)["method"], "panel_blur")
        self.assertEqual(S.decide("wide", c, face_cut=True)["method"], "smart_crop")
        S.save({"fill": "mirror"})
        self.assertEqual(S.decide("inset_rect", S.load(True))["method"], "panel_mirror")

    def test_best_with_ai_on(self):
        S.save({"preset": "best", "ai_where": "remote"})
        c = S.load(True)
        self.assertEqual(S.decide("inset_rect", c, content="art")["method"], "smart_outpaint")
        self.assertEqual(S.decide("text_card", c)["method"], "blur_fill")       # AI on text cards: Custom only
        self.assertEqual(S.decide("wide", c, content="art", face_cut=True)["method"], "ai_outpaint")
        self.assertEqual(S.decide("wide", c, content="art", face_cut=False)["method"], "smart_crop")
        # live action keeps the CPU fill unless ai_live_action is on
        self.assertEqual(S.decide("wide_title", c, content="live")["method"], "blur_fill")
        S.save({"ai_live_action": True})
        self.assertEqual(S.decide("wide_title", S.load(True), content="live")["method"], "ai_outpaint")

    def test_unknown_content_counts_as_art_with_and_without_review(self):
        S.save({"preset": "best", "ai_where": "remote"})
        self.assertEqual(S.decide("wide_title", S.load(True))["method"], "ai_outpaint")
        self.assertEqual(S.decide("inset_rect", S.load(True))["method"], "smart_outpaint")
        S.save({"hold_ai_for_review": False})                  # 89: new songs stopped getting AI covers when this went off
        self.assertEqual(S.decide("wide_title", S.load(True))["method"], "ai_outpaint")
        self.assertEqual(S.decide("wide_title", S.load(True), content="live")["method"], "blur_fill")

    def test_the_moment_review_goes_off_is_noted(self):
        self.assertTrue(S.load(True)["hold_ai_for_review"])
        self.assertEqual(S.load(True)["ai_unheld_since"], 0)
        S.save({"hold_ai_for_review": False, "ai_unheld_since": 5})             # not something a page can set
        t = S.load(True)["ai_unheld_since"]
        self.assertLess(abs(t - time.time()), 5)
        S.save({"fill": "mirror"})
        self.assertEqual(S.load(True)["ai_unheld_since"], t)                    # other changes leave it alone
        with mock.patch("time.time", return_value=t + 500):
            S.save({"hold_ai_for_review": True})
            S.save({"hold_ai_for_review": False})
        self.assertEqual(S.load(True)["ai_unheld_since"], t + 500)

    def test_balanced_auto(self):
        S.save({"preset": "balanced", "ai_where": "local"})
        c = S.load(True)
        self.assertEqual(S.decide("wide_title", c, content="art", title_fits=True)["method"], "smart_crop")
        self.assertEqual(S.decide("wide_title", c, content="art", title_fits=False)["method"], "ai_outpaint")
        self.assertEqual(S.decide("wide_title", c, content="live", title_fits=False)["method"], "blur_fill")
        self.assertEqual(S.decide("square", c)["method"], "crop_square")

    def test_custom_shapes(self):
        S.save({"preset": "custom", "shapes": {"wide": "centre_crop", "text_card": "mirror_fill"}})
        c = S.load(True)
        self.assertEqual(S.decide("wide", c)["method"], "centre_crop")
        self.assertEqual(S.decide("text_card", c)["method"], "mirror_fill")

    def test_official_art(self):
        c = S.load(True)
        self.assertNotEqual(S.decide("wide", c, official_art=True, official_upload=True)["method"], "official_art")
        S.save({"official_art": "official_uploads"})
        c = S.load(True)
        self.assertEqual(S.decide("wide", c, official_art=True, official_upload=True)["method"], "official_art")
        self.assertNotEqual(S.decide("wide", c, official_art=True, official_upload=False)["method"], "official_art")
        S.save({"official_art": "all_matches"})
        self.assertEqual(S.decide("wide", S.load(True), official_art=True)["method"], "official_art")

    def test_is_official_upload(self):
        self.assertTrue(S.is_official_upload("Daft Punk - Topic", "Daft Punk", "One More Time"))
        self.assertTrue(S.is_official_upload("DaftPunkVEVO", "", "One More Time"))
        self.assertTrue(S.is_official_upload("Daft Punk Official", "Daft Punk", "One More Time"))
        self.assertFalse(S.is_official_upload("Daft Punk - Topic", "Daft Punk", "One More Time (Nightcore)"))
        self.assertFalse(S.is_official_upload("AnimeEdits", "Daft Punk", "One More Time AMV"))
        self.assertFalse(S.is_official_upload("Slowed Vibes", "Daft Punk", "One More Time"))

    def test_comfyui_url(self):
        self.assertEqual(S.comfyui_url(), "http://10.0.0.5:8188")
        self.assertEqual(S.comfyui_url({"comfyui_url": "http://gpu:8188"}), "http://gpu:8188")


class RouterTest(Base):
    def test_classify_shapes(self):
        self.assertEqual(R.classify(noisy(600, 600))[0], "square")
        self.assertEqual(R.classify(noisy(1280, 720))[0], "wide")
        self.assertEqual(R.classify(noisy(1280, 720), has_title=True)[0], "wide_title")
        self.assertEqual(R.classify(noisy(1280, 720), text_only=True)[0], "text_card")
        shape, info = R.classify(inset_on_blur())
        self.assertEqual(shape, "inset_rect")
        l, t, r, b = info["inset"]
        self.assertLess(abs((r - l) - 400), 30)
        shape, info = R.classify(inset_on_blur(iw=600, ih=600))
        self.assertEqual(shape, "square")

    def test_letterbox_trimmed(self):
        im = Image.new("RGB", (1280, 720), (0, 0, 0))
        im.paste(noisy(720, 720), (280, 0))
        shape, info = R.classify(im)
        self.assertEqual(shape, "square")

    def test_cpu_methods_make_squares(self):
        for img in (noisy(1280, 720), inset_on_blur()):
            shape, info = R.classify(img)
            for m in sorted(R.CPU_METHODS):
                out = R.make_cpu_cover(img, m, info, size=300)
                self.assertEqual(out.size, (300, 300), m)
        self.assertIsNone(R.make_cpu_cover(noisy(1280, 720), "ai_outpaint", R.classify(noisy(1280, 720))[1]))

    def test_fill_keeps_whole_picture(self):
        img = noisy(1280, 720)
        shape, info = R.classify(img)
        out = np.asarray(R.make_cpu_cover(img, "blur_fill", info, size=1280)).astype(int)
        mid = out[280:1000, :, :]                     # the picture sits unchanged in the middle band
        self.assertLess(np.abs(mid - np.asarray(img).astype(int)).mean(), 1.0)

    def test_originals_never_overwritten(self):
        p = R.save_original("abc_DEF-12", b"first", covers=self.covers)
        R.save_original("abc_DEF-12", b"second", covers=self.covers)
        self.assertEqual(p.read_bytes(), b"first")
        self.assertEqual(R.original_path("abc_DEF-12", self.covers), p)
        with self.assertRaises(ValueError):
            R.save_original("../evil", b"x", covers=self.covers)
        self.assertIsNone(R.original_path("../evil", self.covers))

    def test_fetch_youtube_original_skips_placeholder(self):
        def jpg(w, h):
            b = io.BytesIO(); noisy(w, h).save(b, "JPEG"); return b.getvalue()
        answers = {"maxresdefault": jpg(120, 90), "sddefault": jpg(640, 480)}
        def fake(url, timeout=20):
            name = url.rsplit("/", 1)[1][:-4]
            if name not in answers:
                raise OSError("404")
            return answers[name]
        with mock.patch.object(R, "_http", fake):
            p = R.fetch_youtube_original("vid12345678", self.covers)
        self.assertEqual(Image.open(p).size, (640, 480))

    def test_render_and_redo_dry_run(self):
        b = io.BytesIO(); inset_on_blur().save(b, "JPEG", quality=95)
        R.save_original("song1", b.getvalue(), covers=self.covers)
        plan, img = R.render("song1", covers=self.covers, size=200)
        self.assertEqual(plan["shape"], "inset_rect")
        self.assertEqual(plan["method"], "panel_blur")
        self.assertEqual(img.size, (200, 200))
        lib = Path(self.tmp.name) / "lib"; lib.mkdir()
        (lib / "song1.mp3").write_bytes(b"")
        (lib / "song2.mp3").write_bytes(b"")
        res = R.redo(lib=lib, covers=self.covers, apply=False, log=lambda *_: None)
        self.assertEqual(res["methods"], {"panel_blur": 1})
        self.assertEqual(res["no_original"], 1)
        self.assertEqual(res["changed"], 0)

    def test_apply_new_cover_off_and_no_thumbnail(self):
        S.save({"enabled": False})
        self.assertEqual(R.apply_new_cover("x1", "nope.mp3", covers=self.covers, log=lambda *_: None)["method"], "none")
        S.save({"enabled": True})
        with mock.patch.object(R, "_http", side_effect=OSError("offline")):
            r = R.apply_new_cover("x1", "nope.mp3", covers=self.covers, log=lambda *_: None)
        self.assertEqual(r["method"], "none")


class PanelTest(Base):
    def test_get_and_save_needs_confirm(self):
        from panels import cover_settings as P
        with mock.patch.object(P, "_covers", return_value=self.covers):
            res = P.get()
            self.assertEqual(res["data"]["settings"]["preset"], "light")

            class Ctx:
                user = "admin"
                def need_confirm(self, body, s):
                    if body.get("confirmed") is not True:
                        raise RuntimeError("confirm: " + s)
                def log(self, m):
                    pass
            with self.assertRaises(RuntimeError):
                P.act("save", {"changes": {"preset": "best"}}, Ctx())
            self.assertEqual(S.load(True)["preset"], "light")
            code, out = P.act("save", {"changes": {"preset": "best"}, "confirmed": True}, Ctx())
            self.assertEqual(code, 200)
            self.assertEqual(S.load(True)["preset"], "best")
            self.assertEqual(P.act("save", {"changes": {"preset": "best"}}, Ctx())[1]["message"], "Nothing changed.")

    def test_not_hidden_from_admin_tab(self):
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertNotIn('"cover_settings"', src.split("\nPROXY_HIDDEN = ", 1)[1].split("\n", 1)[0])


if __name__ == "__main__":
    unittest.main()
