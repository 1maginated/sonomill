r"""The line across AI covers (23 Dec 2026): sonomill/covers/seams.py measures it, ai.py paints again when there is one, and
vision.py flags it. Every picture here is made up; the limits themselves were set on covers judged by eye.
    python -m unittest tests.test_cover_seams -v
"""
import functools, io, json, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import cloud as C  # noqa: E402
from sonomill.covers import common  # noqa: E402
from sonomill.covers import panel as P  # noqa: E402
from sonomill.covers import router as R  # noqa: E402
from sonomill.covers import seams as Z  # noqa: E402
from sonomill.covers import settings as S  # noqa: E402
from sonomill.covers import vision as CV  # noqa: E402
from sonomill.worker import free as worker_free  # noqa: E402

real_words = P.words                           # Base replaces it, so no test depends on the text detector
NIGHT = datetime(2026, 12, 23, 2, 0)
BOX = (0, 224, 1024, 800)                      # a 16:9 picture on the square canvas
KEPT = (0, 224 + Z.THIN, 1024, 800 - Z.THIN)   # all of it that mend() never touches
ROW = {"method": "ai_outpaint", "shape": "wide_title"}
SEES = {"1": {"class_type": "VAEEncode", "inputs": {"i": "%IMAGE%", "p": "%PROMPT%"}},      # a graph whose model sees the canvas
        "2": {"class_type": "SetLatentNoiseMask", "inputs": {"m": "%MASK%", "s": "%SEED%"}}}


@functools.lru_cache(None)
def _scene(w, h, seed):
    """Made-up art: big soft shapes, smaller ones and grain, so it has colour, detail and edges everywhere."""
    rng = np.random.default_rng(seed)
    a = np.zeros((h, w, 3), np.float32)
    for cells, weight in ((5, 0.5), (24, 0.3), (110, 0.2)):
        small = Image.fromarray(rng.integers(0, 255, (max(2, cells * h // w), cells, 3), dtype=np.uint8))
        a += weight * np.asarray(small.resize((w, h), Image.BICUBIC), np.float32)
    return Image.fromarray(np.clip((a - 128) * 1.5 + 128 + rng.normal(0, 5, a.shape), 0, 255).astype(np.uint8))


def scene(w=1024, h=1024, seed=5):
    return _scene(w, h, seed).copy()


def old_start(pic=None):
    """The start used before: the picture on a blurred copy of itself."""
    return R._fill(pic or scene().crop(BOX), (0, 0, 1024, 576), "blur")


class MeasureTest(unittest.TestCase):
    def test_a_picture_that_runs_on_has_no_line(self):
        for seed in range(4):
            m = Z.measure(scene(seed=seed), BOX)
            self.assertLess(m["score"], Z.SEAM, m)
            self.assertEqual(Z.issues(m), [])

    def test_the_blurred_backdrop_left_behind(self):
        m = Z.measure(old_start(), BOX)
        self.assertGreaterEqual(m["score"], Z.BAD, m)
        self.assertGreater(m["soft"], 0.6)
        self.assertEqual(Z.issues(m), ["seam", "low_quality"])

    def test_every_edge_counts_and_part_of_one_is_enough(self):
        panel = (200, 0, 824, 1024)
        img = scene()
        img.paste((250, 250, 250), (824, 300, 1024, 720))                  # 4 tenths of the right edge
        m = Z.measure(img, panel)
        self.assertEqual(m["where"], "right")
        self.assertGreaterEqual(m["score"], Z.SEAM)

    def test_a_change_of_tone_is_a_line(self):
        a = np.asarray(scene(), np.int16).copy()
        a[:224] += 30
        self.assertGreaterEqual(Z.measure(Image.fromarray(a.clip(0, 255).astype(np.uint8)), BOX)["score"], Z.SEAM)

    def test_a_short_line_counts_when_it_is_strong(self):
        img = scene()
        img.paste((255, 255, 255), (400, 100, 560, 224))                    # 160 of 1024 px, like a bit of sky that stops
        self.assertGreaterEqual(Z.measure(img, BOX)["score"], Z.SEAM)

    def test_mend_takes_the_tone_out_and_leaves_the_picture(self):
        a = np.asarray(scene(), np.int16).copy()
        a[:224] += 14
        a[800:] -= 14
        off = Image.fromarray(a.clip(0, 255).astype(np.uint8))
        out = Z.mend(off, BOX)
        self.assertLess(Z.measure(out, BOX)["score"], Z.measure(off, BOX)["score"])
        self.assertEqual(out.crop(KEPT).tobytes(), off.crop(KEPT).tobytes())
        self.assertEqual(out.crop((0, 0, 1024, 2)).tobytes(), off.crop((0, 0, 1024, 2)).tobytes())      # it fades out

    def test_mend_takes_the_thin_grey_line_out(self):
        """What a grey start leaves behind: a few rows on both sides of the join a little nearer to grey."""
        a = np.asarray(scene(), np.float32) * 0.4                           # a dark picture, so grey shows as a light line
        off = a.copy()
        for r in range(220, 228):
            off[r] += (Z.GREY - off[r]) * 0.25
        off = Image.fromarray(off.astype(np.uint8))
        out = np.asarray(Z.mend(off, BOX), np.float32)
        level = lambda v: abs(v[221:227].mean() - (v[205:215].mean() + v[233:243].mean()) / 2)
        self.assertGreater(level(np.asarray(off, np.float32)), 12)
        self.assertLess(level(out), 3)

    def test_mend_evens_out_a_band_in_a_plain_sky(self):
        sky = np.full((1024, 1024, 3), 60, np.float32) + np.random.default_rng(1).normal(0, 0.5, (1024, 1024, 1))
        sky[800:] = scene(1024, 224)
        sky[:224] -= 30 * (1 - np.clip((np.arange(224) - 150) / 74, 0, 1))[:, None, None]          # dark, then a short ramp
        out = np.asarray(Z.mend(Image.fromarray(sky.clip(0, 255).astype(np.uint8)), BOX), np.float32)[:224].mean((1, 2))
        steps = -np.diff(out[::16])
        self.assertLess(np.abs(steps).max(), 4)                             # it was 6 and more on the ramp
        self.assertLess(out[0], 35)                                         # the far side keeps its own tone

    def test_mend_does_not_colour_what_is_something_else(self):
        """A bright thing ends at the edge beside a dark one: no glow in the dark one."""
        a = np.full((1024, 1024, 3), 20, np.uint8)
        a[224:800, :500] = (240, 20, 60)
        a[:224, :500] = (225, 15, 50)
        out = np.asarray(Z.mend(Image.fromarray(a), BOX), np.int16)
        self.assertLess(np.abs(out[:200, 540:] - 20).max(), 6)

    def test_mend_leaves_a_good_join_alone(self):
        d = np.abs(np.asarray(Z.mend(scene(), BOX), np.int16) - np.asarray(scene(), np.int16))
        self.assertLess(d.mean(), 3)

    def test_the_original_pasted_back_24_px_inside(self):
        a = np.asarray(scene(), np.int16).copy()
        a[248:776] += 35
        m = Z.measure(Image.fromarray(a.clip(0, 255).astype(np.uint8)), BOX)
        self.assertGreater(m["inner"], 0.5)
        self.assertGreaterEqual(m["score"], Z.SEAM)

    def test_grey_left_behind(self):
        pic = scene().crop(BOX)
        m = Z.measure(A.grey_start(pic, 1024, 0, 224), BOX, "grey")
        self.assertEqual((m["blank"], m["score"]), (1.0, 1.0))
        self.assertEqual(Z.measure(scene(), BOX, "grey")["blank"], 0.0)

    def test_a_soft_mirror_has_no_line(self):
        for box in (BOX, (200, 0, 824, 1024)):
            out = A.soft_mirror(scene().crop(box), 1024, box[0], box[1])
            self.assertEqual(out.crop(box).tobytes(), scene().crop(box).tobytes())     # the picture itself is untouched
            self.assertLess(Z.measure(out, box)["score"], Z.SEAM)

    def test_a_line_the_picture_has_itself_is_not_a_seam(self):
        art = scene()
        art.paste((0, 0, 0), (0, 776, 1024, 800))                           # its own black bar, 24 px high, at the bottom
        cover = A.soft_mirror(art.crop(BOX), 1024, 0, 224)
        self.assertGreaterEqual(Z.measure(cover, BOX)["score"], Z.SEAM)
        self.assertLess(Z.measure(cover, BOX, own=cover)["score"], Z.SEAM)
        self.assertGreaterEqual(Z.measure(old_start(art.crop(BOX)), BOX, own=cover)["score"], Z.BAD)

    def test_size_slack_and_nothing_to_paint(self):
        half = old_start().resize((512, 512))
        self.assertGreaterEqual(Z.measure(half, BOX)["score"], Z.BAD)
        off = (0, 234, 1024, 790)                                          # the box another painter's cover seems to have
        self.assertLess(Z.measure(old_start(), off)["line"], Z.SEAM)
        self.assertGreaterEqual(Z.measure(old_start(), off, slack=12)["line"], Z.BAD)
        self.assertEqual(Z.measure(scene(), (0, 0, 1024, 1024))["score"], 0.0)


class FakeComfy:
    """Paints what `paints(start picture)` gives, and keeps what it was sent."""
    def __init__(self, paints, cpu=False):
        self.paints, self.cpu, self.seen, self.graphs = paints, cpu, [], []

    def alive(self):
        return True

    def on_cpu(self):
        return self.cpu

    def upload(self, img, name):
        if not name.endswith("_mask.png"):
            self.seen.append(img)
        return name

    def run(self, graph):
        self.graphs.append(graph)
        return self.paints(self.seen[-1])


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.cov, cfg, wf = self.tmp / "covers", self.tmp / "config.json", self.tmp / "sees.json"
        wf.write_text(json.dumps(SEES), encoding="utf-8")
        cfg.write_text(json.dumps({"comfyui_workflow": str(wf)}), encoding="utf-8")
        for obj, name, value in ((S, "CONFIG", cfg), (worker_free, "STATE", str(self.tmp / "worker-loaded.json"))):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        S._cache["v"] = None
        self.addCleanup(S._cache.update, v=None)
        words = mock.patch.object(P, "words", lambda _img: [])      # no text detector, whatever this computer has
        words.start()
        self.addCleanup(words.stop)
        S.save({"preset": "best", "ai_where": "local"})
        self.whole = scene()
        b = io.BytesIO()
        self.whole.crop(BOX).resize((1280, 720), Image.LANCZOS).save(b, "JPEG", quality=95)
        for vid in ("a1", "b2"):
            R.save_original(vid, b.getvalue(), covers=self.cov)
            R.queue_ai(vid, dict(ROW, why="t"), covers=self.cov)

    def good(self, _start):
        """A model that does its job: the scene the picture was cut from."""
        return self.whole.copy()

    @staticmethod
    def keeps(start):
        """A model that hands back what it was shown, which is what caused the lines."""
        return start.copy()

    def paint(self, comfy):
        note = {}
        A.paint("a1", ROW, S.load(True), comfy, self.cov, note)
        return Image.open(self.cov / "ai-out" / "a1.png").convert("RGB"), note

    def run_job(self, comfy):
        return A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=comfy)


class PaintTest(Base):
    def test_a_good_cover_takes_one_try_from_grey(self):
        comfy = FakeComfy(self.good)
        out, note = self.paint(comfy)
        self.assertEqual((note["start"], note["tries"]), ("grey", 1))
        self.assertNotIn("finish", note)
        self.assertEqual(comfy.seen[0].getpixel((500, 20)), (Z.GREY,) * 3)          # not a blurred copy of the picture
        self.assertTrue(comfy.graphs[0]["1"]["inputs"]["p"].startswith(A.GREY_PROMPT))
        self.assertEqual(out.crop(KEPT).tobytes(), self.whole.crop(KEPT).tobytes())
        self.assertLess(np.abs(np.asarray(out, np.int16) - np.asarray(self.whole, np.int16)).mean(), 3)

    def test_a_model_that_keeps_what_it_is_shown_is_tried_twice_and_flagged(self):
        comfy = FakeComfy(self.keeps)
        _, note = self.paint(comfy)
        self.assertEqual((note["start"], note["tries"], len(comfy.graphs)), ("grey", 2, 2))
        self.assertNotEqual(comfy.graphs[0]["2"]["inputs"]["s"], comfy.graphs[1]["2"]["inputs"]["s"])      # another seed
        self.assertGreaterEqual(note["seam"]["score"], Z.SEAM)
        self.assertIn("a line at the", A.how(note))

    def test_the_better_of_two_tries_stays_and_nothing_is_mirrored(self):
        faint = np.asarray(self.whole, np.int16).copy()
        faint[60:224, 480:600] += 70
        faint = Image.fromarray(faint.clip(0, 255).astype(np.uint8))
        with mock.patch.object(Z, "mend", lambda img, box: img):
            for order in ((faint, old_start()), (old_start(), faint)):
                left = list(order)
                out, note = self.paint(FakeComfy(lambda _start: left.pop(0)))
                self.assertEqual(note["tries"], 2)
                self.assertEqual(out.tobytes(), faint.tobytes())

    def test_graphs_that_blank_the_mask_keep_their_start(self):
        shipped = A.workflow_graph("i", "m", 1, raw={})
        self.assertEqual(A._starts(shipped), ("plain", "plain"))
        self.assertEqual(A._starts(SEES), A.STARTS)
        self.assertEqual(A._starts(SEES, cpu=True), A.STARTS[:1])
        self.assertEqual(set(A.STARTS), {"grey"})

    def test_one_try_on_a_processor(self):
        comfy = FakeComfy(self.keeps, cpu=True)
        self.assertEqual(self.paint(comfy)[1]["tries"], 1)
        self.assertEqual(len(comfy.graphs), 1)

    def test_paste_back_settings_never_bring_the_grey_in(self):
        for edge in ("keep_original", "blend"):
            S.save({"ai_edge": edge})
            out, note = self.paint(FakeComfy(self.good))
            band = np.asarray(out, np.int16)[150:300] - np.asarray(self.whole, np.int16)[150:300]
            self.assertLess(np.abs(band).mean(), 6, edge)

    def test_square_pictures_are_kept_as_they_are(self):
        b = io.BytesIO()
        scene(800, 800).save(b, "JPEG")
        R.save_original("sq", b.getvalue(), covers=self.cov)
        comfy, note = FakeComfy(self.good), {}
        A.paint("sq", {"method": "ai_outpaint", "shape": "wide"}, S.load(True), comfy, self.cov, note)
        self.assertEqual((note["start"], comfy.graphs), ("none", []))

    def test_the_cloud_gets_one_try(self):
        service, note = mock.Mock(), {}
        service.paint.side_effect = lambda base, seed=None: old_start()
        A.paint_cloud("a1", ROW, S.load(True), service, self.cov, note)
        self.assertEqual(service.paint.call_count, 1)
        self.assertGreaterEqual(note["seam"]["score"], Z.SEAM)
        self.assertTrue(issubclass(C.CloudStop, Exception))


class RunTest(Base):
    def test_the_state_says_how_it_went(self):
        self.run_job(FakeComfy(self.good))
        s = A.load_state(self.cov)["a1"]
        self.assertEqual((s["status"], s["start"], s["tries"]), ("review", "grey", 1))
        json.dumps(s)

    def test_a_line_waits_for_a_look_even_without_the_hold(self):
        S.save({"hold_ai_for_review": False})
        faint = {"start": "grey", "tries": 2, "seam": {"score": 0.3, "where": "top"}}
        with mock.patch.object(A, "_best", lambda t, *a: (t[0][1], faint)), mock.patch.object(A, "apply_one", return_value=True) as ap:
            self.run_job(FakeComfy(self.good))
        ap.assert_not_called()
        self.assertEqual(A.load_state(self.cov)["a1"]["status"], "review")

    def test_without_the_hold_a_clean_one_goes_in_and_a_locked_song_waits(self):
        S.save({"hold_ai_for_review": False})
        with mock.patch.object(A, "apply_one", side_effect=[True, PermissionError("in use")]) as ap:
            res = self.run_job(FakeComfy(self.good))
        self.assertEqual((ap.call_count, res["done"], res["failed"]), (2, 2, 0))
        self.assertEqual(sorted(s["status"] for s in A.load_state(self.cov).values()), ["applied", "review"])

    def test_a_busy_worker_between_tries_leaves_the_song_waiting(self):
        with mock.patch.object(A, "_again", side_effect=A.Paused("a game started")):
            res = self.run_job(FakeComfy(self.keeps))
        self.assertEqual((res["done"], res["failed"]), (0, 0))
        self.assertEqual(A.status(self.cov), {"waiting": 2})


class CheckTest(Base):
    def check(self, img, **kw):
        (self.cov / "ai-out").mkdir(exist_ok=True)
        img.save(self.cov / "ai-out" / "a1.png")
        with mock.patch.object(CV, "text_in_painted", return_value=0):
            return CV.cpu_check("a1", self.cov, ROW, **kw)

    def test_run_checks_sees_the_line_it_used_to_miss(self):
        self.assertEqual(self.check(old_start())["issues"], ["seam", "low_quality"])
        self.assertEqual(self.check(self.whole)["issues"], [])
        self.assertEqual(A.look("a1", ROW, self.cov, self.whole)[2], BOX)
        self.assertEqual(A.look("nope", ROW, self.cov, self.whole), (None, None, None))

    def test_covers_checked_the_old_way_are_checked_again(self):
        self.check(old_start())
        A.save_state(self.cov, {"a1": {"status": "review", "t": 1}})
        CV.V.update_notes(self.cov, {"a1": {"check": {"v": 1, "t": 1, "issues": []}}})
        with mock.patch.object(CV, "text_in_painted", return_value=0):
            first = CV.run(self.cov, use_model=False, base=None, log=lambda *_: None)
            again = CV.run(self.cov, use_model=False, base=None, log=lambda *_: None)
        self.assertEqual((first["checked"], first["check_flags"], again["checked"]), (1, 1, 0))


def on_blur(box=(420, 0, 900, 720), size=(1280, 720), seed=9):
    """An upload like many on YouTube: a sharp panel on an enlarged, blurred copy of itself. box: where the panel sits."""
    l, t, r, b = box
    pic = scene(seed=seed).crop((0, 0, r - l, b - t))
    big = pic.resize((size[0], size[0] * pic.size[1] // pic.size[0])).filter(ImageFilter.GaussianBlur(14))
    out = big.crop((0, 60, size[0], 60 + size[1]))
    out.paste(pic, (l, t))
    return out


class PanelTest(Base):
    def near(self, got, want, px=16):
        self.assertIsNotNone(got)
        self.assertTrue(all(abs(a - b) <= px for a, b in zip(got, want)), (got, want))
        self.assertTrue(got[0] >= want[0] and got[1] >= want[1] and got[2] <= want[2] and got[3] <= want[3], "no blur left in")

    def test_it_finds_the_panel(self):
        for box in ((420, 0, 860, 720), (380, 90, 900, 640), (360, 0, 920, 720)):
            for seed in (1, 2, 3):
                self.near(P.find(on_blur(box, seed=seed)), box)

    def test_it_leaves_other_pictures_alone(self):
        for seed in range(6):
            self.assertIsNone(P.find(scene(1280, 720, seed)))
        framed = scene(1280, 720).copy()
        framed.paste(scene(1280, 720, 8).crop((0, 0, 440, 720)), (420, 0))                          # a sharp picture beside other sharp art
        self.assertIsNone(P.find(framed))
        self.assertIsNone(P.find(on_blur((60, 0, 500, 720))))               # not in the middle

    def word(self, size, seed=4):
        """Something like lettering: black strokes on white."""
        return scene(*size, seed).point(lambda v: 255 if v > 128 else 0)

    def test_a_title_outside_the_panel_stays(self):
        img = on_blur((380, 90, 900, 640))
        img.paste(self.word((300, 60)), (40, 300))
        self.assertIsNone(P.find(img))

    def test_a_title_across_the_panels_edge_stays(self):
        img = on_blur((420, 0, 860, 720))
        img.paste(self.word((560, 40)), (360, 300))                          # 60 px out on both sides
        self.assertIsNone(P.find(img))

    def test_a_faint_title_the_text_detector_sees_stays(self):
        img = on_blur((380, 90, 900, 640))
        strokes = np.asarray(self.word((260, 50)).convert("L"), np.float32)[..., None] / 255
        a = np.asarray(img, np.float32).copy()
        a[655:705, 510:770] += 40 * strokes - 20
        img = Image.fromarray(a.clip(0, 255).astype(np.uint8))
        with mock.patch.object(P, "words", lambda _img: [(510, 655, 260, 50)]):
            self.assertIsNone(P.find(img))
        with mock.patch.object(P, "words", lambda _img: [(560, 300, 160, 50)]):          # a word inside the panel is no reason
            self.near(P.find(img), (380, 90, 900, 640))
        with mock.patch.object(P, "words", lambda _img: [(40, 300, 260, 90)]):           # nor the blurred copy of one
            self.near(P.find(on_blur((380, 90, 900, 640))), (380, 90, 900, 640))

    def test_looking_for_words_downloads_nothing(self):
        from sonomill.covers import text as T
        with mock.patch.object(T, "_model", None), mock.patch.object(T, "_tried", False), \
                mock.patch.object(T, "cv2", object()), mock.patch.object(T, "resolve_model", return_value=None) as asked:
            self.assertEqual(real_words(scene(320, 180)), [])
            self.assertEqual([c.kwargs for c in asked.call_args_list], [{"allow_download": False}])
        with mock.patch.object(T, "_model", object()), mock.patch.object(T, "text_boxes", return_value=[(1, 2, 3, 4)]):
            self.assertEqual(real_words(scene(320, 180)), [(1, 2, 3, 4)])

    def test_a_line_across_the_panel_is_not_its_top(self):
        for y in (110, 200):                                                 # like the bottom of a title inside the panel
            img = on_blur((420, 0, 860, 720))
            top = img.crop((420, 0, 860, y)).point(lambda v: v // 3)
            img.paste(top, (420, 0))
            got = P.find(img)
            self.assertIsNotNone(got)
            self.assertEqual((got[1], got[3]), (0, 720))

    def test_a_box_in_a_picture_that_is_as_sharp_beside_it_is_no_panel(self):
        a = np.zeros((720, 1280, 3), np.float32) + np.linspace(40, 160, 720)[:, None, None]        # a plain sky
        a[360:] = np.asarray(scene(1280, 360, 6), np.float32) * 0.5 + 20                              # over busy water
        a[360:, 470:810] += 60                                               # with the light on it in the middle
        a[450:500, 470:810] -= 60
        self.assertIsNone(P.find(Image.fromarray(a.clip(0, 255).astype(np.uint8))))

    def test_a_frame_is_no_panel(self):
        img = scene(1280, 720, 3)
        framed = Image.new("RGB", img.size, (250, 230, 0))
        framed.paste(img.crop((40, 26, 1240, 694)), (40, 26))
        self.assertIsNone(P.find(framed))

    def test_a_sharp_enlarged_copy_is_still_only_a_backdrop(self):
        pic = scene(440, 720, 7)
        img = pic.resize((1280, 1280 * 720 // 440), Image.BICUBIC)
        y = (img.size[1] - 720) // 2
        img = img.crop((0, y, 1280, y + 720))
        img.paste(pic, (420, 0))
        self.near(P.find(img), (420, 0, 860, 720))

    def test_the_older_inset_box_needs_edges_too(self):
        dark = np.asarray(scene(1280, 720, 2), np.float32).copy()
        dark[:, 1000:] = dark[:, 1000:].mean((0, 1)) * 0.2                   # half of the scene is dark: no panel
        self.assertFalse(P.holds(Image.fromarray(dark.astype(np.uint8)), (200, 90, 1000, 460)))
        self.assertTrue(P.holds(on_blur((420, 0, 860, 720)), (424, 0, 857, 720)))
        info = {"content": (0, 0, 1280, 720), "inset": (200, 90, 1000, 460)}
        pic, x, y = A.place(Image.fromarray(dark.astype(np.uint8)), "smart_outpaint", info)
        self.assertEqual((pic.size[0], x), (1024, 0))
        self.assertGreater(pic.size[1], 500)                                 # the whole picture, not the 800 x 370 box
        self.assertLess(A.place(Image.fromarray(dark.astype(np.uint8)), "smart_outpaint", info, panels=False)[0].size[1], 480)

    def test_lettering_near_the_edge_is_not_repainted(self):
        img = scene(1280, 720)
        info = {"content": (0, 0, 1280, 720), "inset": None}
        with mock.patch.object(P, "words", lambda _img: [(300, 6, 200, 30), (600, 250, 200, 40)]):
            mask = np.asarray(A.canvas(img, "ai_outpaint", info)[1])
            old = np.asarray(A.canvas(img, "ai_outpaint", info, panels=False)[1])
        plain = np.asarray(A.canvas(img, "ai_outpaint", info)[1])
        self.assertEqual(old.tobytes(), plain.tobytes())
        self.assertEqual(mask[230:260, 300:500].max(), 0)                    # the word
        self.assertGreater(plain[230:236, 300:500].min(), 100)               # which was in the repainted strip
        self.assertEqual(mask[:224].tobytes(), plain[:224].tobytes())        # outside the picture everything is painted
        self.assertEqual(mask[:, 700:].tobytes(), plain[:, 700:].tobytes())

    def test_lettering_near_the_edge_comes_back_as_it_was(self):
        # what the model paints beside a letter runs into it, although the mask leaves the word out
        def bleeds(_start):
            a = np.asarray(self.whole).copy()
            a[224:262] = a[224:262][:, ::-1]
            return Image.fromarray(a)
        word = (300, 6, 200, 30)
        with mock.patch.object(P, "words", lambda _img: [word]):
            out = np.asarray(self.paint(FakeComfy(bleeds))[0], np.int16)
        own = np.asarray(A.place(R._rgb(R.original_path("a1", self.cov)), "ai_outpaint",
                                 {"content": (0, 0, 1280, 720), "inset": None})[0], np.int16)
        inside = np.abs(out[230:260, 300:500] - own[6:36, 300:500])
        self.assertLess(inside.mean(), 14)                                   # its own pixels, give or take the tone
        self.assertGreater(np.corrcoef(out[230:260, 300:500].ravel(), own[6:36, 300:500].ravel())[0, 1], 0.97)
        beside = np.corrcoef(out[232:258, 600:900].ravel(), own[8:34, 600:900].ravel())[0, 1]
        self.assertLess(beside, 0.9)                                         # the rest stays what the model made of it

    def test_without_lettering_a_cover_stays_as_painted(self):
        pic = self.whole.crop(BOX)
        self.assertEqual(A.put_letters(old_start(), pic, 0, 224).tobytes(), old_start().tobytes())

    def save(self, vid, img):
        b = io.BytesIO()
        img.save(b, "JPEG", quality=95)
        R.save_original(vid, b.getvalue(), covers=self.cov)

    def test_the_uploaders_blur_never_reaches_the_model(self):
        self.save("pan", on_blur((420, 0, 860, 720)))
        for method in ("ai_outpaint", "smart_outpaint"):
            comfy, note = FakeComfy(self.good), {}
            A.paint("pan", dict(ROW, method=method), S.load(True), comfy, self.cov, note)
            l, t, r, b = note["box"]
            self.assertEqual((t, b), (0, 1024))
            self.assertLess(abs((r - l) - 1024 * 440 / 720), 20)
            self.assertEqual(comfy.seen[0].getpixel((l // 2, 500)), (Z.GREY,) * 3)

    def test_an_almost_square_panel_needs_no_ai(self):
        self.save("sqp", on_blur((300, 20, 980, 700)))
        comfy, note = FakeComfy(self.good), {}
        A.paint("sqp", ROW, S.load(True), comfy, self.cov, note)
        self.assertEqual((note["start"], note["box"], comfy.graphs), ("none", [0, 0, 1024, 1024], []))

    def test_older_covers_are_checked_where_their_picture_is(self):
        self.save("pan", on_blur((420, 0, 860, 720)))
        old = dict(ROW, shape="wide")
        self.assertEqual(A.look("pan", old, self.cov, self.whole, {"status": "review"})[2], BOX)
        self.assertNotEqual(A.look("pan", old, self.cov, self.whole, {"box": [1, 2, 3, 4]})[2], BOX)


def lettering(img, box, colour, stroke=5):
    """Made-up lettering: upright and level strokes with gaps between them, as high as the box."""
    d, (l, t, r, b) = ImageDraw.Draw(img), box
    step = max(12, (b - t) * 3 // 4)
    for n, x in enumerate(range(l, r - step, step)):
        d.rectangle((x, t, x + stroke, b), fill=colour)
        y = (t, (t + b) // 2, b - stroke)[n % 3]
        d.rectangle((x, y, x + step - 7, y + stroke), fill=colour)
    return img


def video(bar=93, logo=None, colour=(235, 235, 235), dark=1.0, side=False, logo_bar=(0, 0, 0)):
    """A 1280x720 thumbnail as YouTube sends it (a JPEG): a wide film with a black bar above and below, or beside it.
    logo: where lettering goes, over everything."""
    size = (1280 - 2 * bar, 720) if side else (1280, 720 - 2 * bar)
    im = Image.new("RGB", (1280, 720), logo_bar)
    im.paste(scene(*size).point(lambda v: int(v * dark)), (bar, 0) if side else (0, bar))
    if logo:
        lettering(im, logo, colour, 4)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return Image.open(b).convert("RGB")


def wordmark(bar, low, box, dark=1.0):
    """A wide film between bars of `bar` and `low` px, with a big white wordmark at the box, drawn with leaning and round strokes."""
    im = Image.new("RGB", (1280, 720))
    im.paste(scene(1280, 720 - bar - low).point(lambda v: int(v * dark)), (0, bar))
    d, (l, t, r, b), step = ImageDraw.Draw(im), box, (box[2] - box[0]) // 4
    for n in range(4):
        x = l + n * step
        if n % 2:
            d.ellipse((x + 2, t, x + step - 6, b), outline=(255,) * 3, width=11)
        else:
            d.line((x + 6, t, x + step // 2, b, x + step - 8, t), fill=(255,) * 3, width=12)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return Image.open(out).convert("RGB")


class LogoBarTest(Base):
    """A channel's logo in the lower black bar kept that whole bar in the cover (28 Dec 2026)."""
    LOGO = (40, 660, 150, 695)

    def cut(self, im):
        box, _ = common.trim_bars(im)
        return box, common.trim_logo_bars(im, box)

    def near(self, a, b, off=6):
        self.assertTrue(all(abs(x - y) <= off for x, y in zip(a, b)), (a, b))

    def test_a_bar_with_a_logo_goes(self):
        for bar in (60, 93, 120):
            for dark in (1.0, 0.4):
                y = 720 - bar + bar // 4
                old, new = self.cut(video(bar, (40, y, 150, y + bar // 2), dark=dark))
                self.assertGreater(old[3], 720 - bar + 10, "nothing to fix in this picture")
                self.near(new, (0, bar, 1280, 720 - bar))

    def test_it_goes_wherever_the_logo_is(self):
        self.near(self.cut(video(logo=(1130, 660, 1240, 695)))[1], (0, 93, 1280, 627))      # right corner
        self.near(self.cut(video(logo=(40, 25, 150, 60)))[1], (0, 93, 1280, 627))           # upper bar
        self.near(self.cut(video(200, (30, 30, 120, 65), side=True))[1], (200, 0, 1080, 720))

    def test_lettering_that_is_more_than_a_logo_stays(self):
        for name, box in (("a caption", (300, 655, 980, 695)), ("a short word in the middle", (590, 660, 690, 695)),
                          ("a line from the corner on", (40, 660, 700, 695)), ("a title that starts in the bar", (40, 560, 150, 690))):
            old, new = self.cut(video(logo=box))
            self.assertEqual(new, old, name)
            self.assertGreaterEqual(new[3], box[3] - common.MARGIN, name)

    def test_a_wide_logo_right_against_the_picture_goes(self):
        """30 Dec 2026: 18 to 19% of the width, and as high as the space between the picture and the edge allows."""
        for dark in (1.0, 0.3):
            for name, bar, low, top in (("its top on the bar's first lines", 93, 93, 628), ("a few lines below", 93, 93, 632),
                                        ("a little into the picture", 93, 93, 617), ("a lower bar 3 px thinner", 93, 90, 631),
                                        ("a lower bar 3 px thicker", 93, 96, 625), ("thinner bars", 60, 60, 655)):
                im = wordmark(bar, low, (60, top, 300, top + 54), dark)
                old = common.trim_bars(im, 1)[0]
                self.assertEqual(common.trim_logo_bars(im, old, 1), old, "nothing to fix: " + name)
                l, t, r, b = self.cut(im)[1]
                self.assertEqual((l, t, r), (0, bar + common.MARGIN, 1280), name)
                self.assertLessEqual(b, min(720 - low, top + 3), name)                  # nothing of the bar or the logo is left
                self.assertGreater(b, min(720 - low, top) - 8, name)                    # and hardly more than that is gone

    def test_a_logo_far_into_the_picture_stays(self):
        old, new = self.cut(wordmark(93, 93, (60, 590, 300, 660)))
        self.assertEqual(new, old)

    def test_a_cover_cut_by_an_older_rule_is_measured_where_it_is(self):
        b = io.BytesIO()
        wordmark(93, 93, (60, 628, 300, 682)).save(b, "JPEG", quality=95)
        R.save_original("bar", b.getvalue(), covers=self.cov)
        high = {}
        for bars in (True, 2):
            l, t, r, low = A.look("bar", ROW, self.cov, self.whole, {"box": [0, 0, 0, 0], "bars": bars})[2]
            high[bars] = low - t
        self.assertGreater(high[True], high[2] + 30)

    def test_a_title_in_the_picture_near_its_edge_stays(self):
        box = (60, 560, 600, 615)
        old, new = self.cut(video(logo=box))
        self.assertEqual(new, old)
        self.assertGreater(new[3], box[3])

    def test_pictures_without_such_bars_stay_as_they_are(self):
        night = Image.new("RGB", (1280, 720), (4, 4, 4))                    # one dark scene, no edge under the logo
        night.paste(scene(1280, 300), (0, 93))
        lettering(night, self.LOGO, (235, 235, 235), 4)
        for im in (scene(1280, 720), video(), night, Image.new("RGB", (1280, 720))):
            old, new = self.cut(im)
            self.assertEqual(new, old)

    def test_neither_way_of_painting_shows_the_model_the_bar(self):
        b = io.BytesIO()
        video(logo=self.LOGO).save(b, "JPEG", quality=95)
        R.save_original("bar", b.getvalue(), covers=self.cov)
        high = 1024 * 534 / 1280                                           # the film alone, as wide as the cover
        for method in ("ai_outpaint", "smart_outpaint"):
            comfy, note = FakeComfy(self.good), {}
            A.paint("bar", dict(ROW, method=method), S.load(True), comfy, self.cov, note)
            l, t, r, low = note["box"]
            self.assertLess(abs((low - t) - high), 12, method)
            self.assertLess(abs((t + low) / 2 - 512), 3, method)
            self.assertTrue(note["bars"])
            self.assertEqual(A.look("bar", dict(ROW, method=method), self.cov, self.whole, note)[2], tuple(note["box"]))

    def test_covers_painted_before_are_checked_where_their_picture_is(self):
        b = io.BytesIO()
        video(logo=self.LOGO).save(b, "JPEG", quality=95)
        R.save_original("bar", b.getvalue(), covers=self.cov)
        before = A.look("bar", ROW, self.cov, self.whole, {"box": [0, 273, 1024, 751]})[2]
        now = A.look("bar", ROW, self.cov, self.whole, {"box": [0, 0, 0, 0], "bars": True})[2]
        self.assertGreater(before[3] - before[1], now[3] - now[1] + 30)


class DarkSideTest(unittest.TestCase):
    """trim_bars() took the unlit part of a picture for a bar, and part of a face went with it (30 Dec 2026)."""
    def picture(self, light, bar=0, floor=6):
        """A scene of which only `light` (0 to 1 for each pixel) is lit, with or without bars above and below."""
        a = np.asarray(scene(1280, 720 - 2 * bar), np.float32) * light + floor * (1 - light)
        a += np.random.default_rng(1).normal(0, 1.5, a.shape)
        im = Image.new("RGB", (1280, 720))
        im.paste(Image.fromarray(a.clip(0, 255).astype(np.uint8)), (0, bar))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=85)
        return Image.open(b).convert("RGB")

    def fade(self, end=0.6, soft=160):
        k = np.clip((end * 1280 - np.arange(1280)) / soft + 0.5, 0, 1)
        return (k * k * (3 - 2 * k))[None, :, None]

    def test_a_dark_side_stays(self):
        for bar in (0, 93):
            for light in (self.fade(), self.fade()[:, ::-1]):
                im, edge = self.picture(light, bar), bar + common.MARGIN if bar else 0
                l, t, r, b = common.trim_bars(im, 1)[0]
                self.assertLess(r - l, 900, "nothing to fix in this picture")
                self.assertEqual(common.trim_bars(im)[0], (0, edge, 1280, 720 - edge))

    def test_the_outline_of_a_face_is_not_the_edge_of_a_bar(self):
        y, x = np.mgrid[0:720, 0:1280]
        face = ((x - 480) / 350) ** 2 + ((y - 360) / 560) ** 2 < 1
        self.assertLess(common.trim_bars(self.picture(face[..., None], floor=2), 1)[0][2], 900)
        self.assertEqual(common.trim_bars(self.picture(face[..., None], floor=2))[0][2], 1280)

    def test_a_dark_sky_beside_a_bar_stays(self):
        light = np.clip((np.arange(534) - 150) / 60, 0, 1)[:, None, None]
        im = self.picture(light, 93)
        self.assertGreater(common.trim_bars(im, 1)[0][1], 200)
        self.assertEqual(common.trim_bars(im)[0], (0, 95, 1280, 625))

    def test_real_bars_still_go(self):
        art = Image.new("RGB", (1280, 720))
        art.paste(scene(800, 720), (0, 0))                                              # only on one side
        for im, box in ((video(), (0, 95, 1280, 625)), (video(dark=0.2), (0, 95, 1280, 625)), (video(200, side=True), (202, 0, 1078, 720)),
                        (art, (0, 0, 798, 720))):
            self.assertEqual(common.trim_bars(im)[0], box)
            self.assertEqual(common.trim_bars(im, 1)[0], box)

    # The rest copies what 3,091 real covers showed on 30 Dec 2026, when the first version of this rule put bars back.
    def saved(self, im):
        b = io.BytesIO()
        im.save(b, "JPEG", quality=88)
        return Image.open(b).convert("RGB")

    def near(self, im, box, off=5):
        got = common.trim_logo_bars(im, common.trim_bars(im)[0])
        self.assertTrue(all(abs(x - y) <= off for x, y in zip(got, box)), (got, box))

    def badge(self, im, box):
        d = ImageDraw.Draw(im)
        d.ellipse(box, fill=(30, 140, 220))
        d.line((box[0] + 14, box[1] + 20, box[2] - 14, box[3] - 20), fill=(255,) * 3, width=7)
        return im

    def film(self, size, top, low, dim=1.0):
        im = Image.new("RGB", size)
        im.paste(scene(size[0], size[1] - top - low).point(lambda v: int(40 + v * 0.8 * dim)), (0, top))
        return im

    def test_a_black_square_picture_loses_the_bars_beside_it(self):
        """Its own edge is as black as the bars: one side measures thicker, and no hard edge shows on either."""
        for off, bars in ((0, 0), (30, 0), (-24, 2)):
            im = Image.new("RGB", (1280, 720), (bars,) * 3)
            art = np.asarray(scene(720, 720), np.float32)
            y, x = np.mgrid[0:720, 0:720]
            art = art * ((((x - 360 - off) / (355 - abs(off))) ** 2 + ((y - 360) / 380) ** 2) < 1)[..., None]
            im.paste(Image.fromarray(art.astype(np.uint8)), (280, 0))
            im = self.saved(im)
            old = common.trim_bars(im, 1)[0]
            self.assertTrue(old[0] > 270 and old[2] < 1010, old)
            self.near(im, (282, 0, 998, 720), 12)

    def test_a_logo_over_one_side_bar_leaves_the_other_one_to_be_cut(self):
        im = Image.new("RGB", (1280, 720))
        y, x = np.mgrid[0:720, 0:960]
        lit = np.clip((900 - x) / 300 + (y > 420), 0, 1)[..., None]                      # dark at the right, but for the lower part
        im.paste(Image.fromarray((np.asarray(scene(960, 720), np.float32) * lit).astype(np.uint8)), (160, 0))
        ImageDraw.Draw(im).line([(34, 640), (70, 690), (100, 640), (140, 690), (180, 640), (230, 690)], fill=(255,) * 3, width=14)
        im = self.saved(im)
        self.assertEqual(common.trim_bars(im)[0][2], common.trim_bars(im, 1)[0][2])
        self.assertLess(common.trim_bars(im)[0][2], 1125)

    def test_a_film_bar_goes_though_the_picture_is_partly_dark_and_the_lower_bar_holds_a_logo(self):
        im = self.film((1280, 720), 92, 92)
        im.paste((0, 0, 0), (0, 92, 760, 200))                                           # an unlit ceiling
        self.badge(im, (30, 560, 170, 692))
        im = self.saved(im)
        self.assertGreater(common.trim_bars(im, 1)[0][1], 85)
        self.assertEqual(common.trim_bars(im)[0][1], common.trim_bars(im, 1)[0][1])

    def test_a_bar_inside_a_bar_goes_whole(self):
        """A wide film in a 16:9 upload in a 4:3 frame: the inner bar isn't quite as black, and the lower one holds a logo."""
        for inner in (0, 6, 16):
            im = Image.new("RGB", (640, 480))
            im.paste((inner,) * 3, (0, 60, 640, 420))
            im.paste(self.film((640, 260), 0, 0), (0, 110))
            im = self.saved(self.badge(im, (20, 345, 100, 412)))
            self.assertGreaterEqual(common.trim_bars(im)[0][1], 108, inner)
            self.assertLessEqual(common.trim_bars(im)[0][3], 420, inner)

    def test_a_bar_that_a_logo_cuts_short_goes_as_far_as_the_logo(self):
        im = self.saved(self.badge(self.film((640, 480), 106, 106), (20, 330, 100, 410)))
        self.assertEqual(common.trim_bars(im)[0], common.trim_bars(im, 1)[0])
        self.assertLessEqual(common.trim_bars(im)[0][3], 412)

    def test_a_bar_beside_a_dark_part_of_the_picture_ends_where_the_picture_starts(self):
        """Only a few grey levels part them, but along the whole line."""
        light = np.clip((np.arange(620) - 70) / 80, 0, 1)[:, None, None]
        for floor in (8, 14):
            a = np.asarray(scene(1280, 620), np.float32) * light + floor * (1 - light)
            a += np.random.default_rng(1).normal(0, 1, a.shape)
            im = Image.new("RGB", (1280, 720))
            im.paste(Image.fromarray(a.clip(0, 255).astype(np.uint8)), (0, 50))
            im = self.saved(im)
            self.assertGreater(common.trim_bars(im, 1)[0][1], 110)
            self.near(im, (0, 52, 1280, 668))

    def test_a_picture_on_black_stays_whole(self):
        """A figure or a title on black has no bars, however black it is around it."""
        figure = Image.new("RGB", (1280, 720))
        figure.paste(scene(150, 470), (560, 250))
        title = Image.new("RGB", (1280, 720))
        title.paste(scene(370, 370), (455, 171))
        lettering(title, (455, 575, 860, 622), (230,) * 3)
        for im in (figure, title):
            self.assertGreater(common.trim_bars(self.saved(im), 1)[0][1], 100)
            self.assertEqual(common.trim_bars(self.saved(im))[0], (0, 0, 1280, 720))

    def test_lettering_that_hangs_over_the_pictures_lower_edge_is_not_a_logo(self):
        im = Image.new("RGB", (1280, 720), (17,) * 3)
        im.paste(scene(590, 583), (36, 71))
        lettering(im, (960, 640, 1240, 659), (240,) * 3)
        im = self.saved(im)
        self.assertEqual(common.trim_logo_bars(im, (0, 73, 1280, 658)), (0, 73, 1280, 658))


class GutterTest(Base):
    """trim_gutter() cuts a blank margin off a panel. Until 24 Dec 2026 it took lettering on plain white or black with it."""
    def page(self, tone=250):
        """A panel in a margin: 70 px above and below it, 60 px left and right."""
        img = Image.new("RGB", (900, 900), (tone,) * 3)
        img.paste(scene(780, 760), (60, 70))
        return img

    def test_a_real_margin_still_goes(self):
        for tone in (250, 5):
            self.assertEqual(A.trim_gutter(self.page(tone)).size, (900 - 2 * 62, 900 - 2 * 72))
        askew = self.page().rotate(0.5, Image.BICUBIC, fillcolor=(250,) * 3)             # a scan that lies a little askew
        w, h = A.trim_gutter(askew).size
        self.assertTrue(w < 800 and h < 780, (w, h))

    def test_a_line_drawing_in_a_frame_loses_its_margin(self):
        img = Image.new("RGB", (900, 900), (250,) * 3)
        d = ImageDraw.Draw(img)
        d.rectangle((60, 70, 840, 830), outline=(0, 0, 0), width=4)                      # white paper inside the frame too
        d.ellipse((300, 300, 600, 650), outline=(0, 0, 0), width=6)
        self.assertEqual(A.trim_gutter(img).size, (900 - 62 - 61, 900 - 72 - 71))

    def test_a_title_on_plain_white_or_black_stays_whole(self):
        for back, ink in (((255,) * 3, (0, 0, 0)), ((3,) * 3, (240,) * 3), ((255,) * 3, (205,) * 3)):
            for box in ((200, 40, 640, 90), (20, 40, 880, 120), (300, 800, 600, 830)):
                img = Image.new("RGB", (900, 900), back)
                img.paste(scene(300, 420), (300, 250))
                lettering(img, box, ink)
                self.assertEqual(A.trim_gutter(img).size, (900, 900), (back, ink, box))

    def test_a_line_of_heavy_lettering_is_not_the_picture(self):
        img = Image.new("RGB", (900, 900), (255,) * 3)
        ImageDraw.Draw(img).rectangle((40, 60, 860, 110), fill=(0, 0, 0))                # letters so thick that they touch
        img.paste(scene(300, 420), (300, 250))
        self.assertEqual(A.trim_gutter(img).size, (900, 900))

    def test_a_caption_under_the_panel_stays(self):
        img = lettering(self.page(), (60, 850, 500, 875), (150, 30, 30), 3)
        w, h = A.trim_gutter(img).size
        self.assertEqual(h, 900 - 72)                                                    # only the top went
        self.assertEqual(w, 900 - 60 - 62)                                               # and nothing of its first letter

    def test_lettering_only_the_detector_sees(self):
        img = self.page()
        lettering(img, (200, 20, 600, 50), (240,) * 3)                                   # white on white
        self.assertEqual(A.trim_gutter(img).size[1], 900 - 2 * 72)
        with mock.patch.object(P, "words", lambda _img: [(200, 18, 400, 34)]):
            self.assertEqual(A.trim_gutter(img).size, (900 - 2 * 62, 900 - 72))          # that side stays, the others go
        with mock.patch.object(P, "words", lambda _img: [(200, 69, 400, 60)]):           # a word at the panel's own edge
            self.assertEqual(A.trim_gutter(self.page()).size, (900 - 2 * 62, 900 - 70 - 72))


class TrialTest(Base):
    def setUp(self):
        super().setUp()
        (self.cov / "ai-out").mkdir(exist_ok=True)
        old_start().save(self.cov / "ai-out" / "a1.png")
        self.whole.save(self.cov / "ai-out" / "b2.png")
        A.save_state(self.cov, {v: {"status": "review", "t": 9999999999} for v in ("a1", "b2")})
        self.out = self.tmp / "trial"

    def files(self):
        return {str(p.relative_to(self.cov)): p.read_bytes() for p in self.cov.rglob("*") if p.is_file()}

    def trial(self, comfy, **kw):
        return A.trial(self.out, covers=self.cov, comfy=comfy, log=lambda *_: None, **kw)

    def test_it_picks_covers_with_and_without_a_line(self):
        self.assertEqual(A.trial_pick(self.cov, 2), ["a1", "b2"])

    def test_it_changes_nothing_but_its_own_folder(self):
        before = self.files()
        s = self.trial(FakeComfy(self.good), count=2)
        self.assertEqual(self.files(), before)
        self.assertEqual((s["painted"], s["line_before"], s["line_after"], s["ai_first_try"]), (2, 1, 0, 2))
        self.assertEqual((self.out / "before" / "a1.png").read_bytes(), before[str(Path("ai-out") / "a1.png")])
        for name in ("after/a1.png", "tries/a1-1-grey.png", "sheet-1.jpg", "results.json"):
            self.assertTrue((self.out / name).is_file(), name)

    def test_it_goes_on_after_a_stop(self):
        comfy = FakeComfy(self.keeps)
        with mock.patch.object(A, "_again", side_effect=A.Paused("a game started")):
            s = self.trial(comfy, count=2)
        self.assertEqual((s["painted"], s["stopped"]), (0, "a game started"))
        s = self.trial(FakeComfy(self.good))
        self.assertEqual((s["painted"], s["stopped"]), (2, None))
        again = FakeComfy(self.good)
        self.trial(again)
        self.assertEqual(again.graphs, [])

    def test_every_start_and_no_covers_folder(self):
        self.trial(FakeComfy(self.good), ids=["a1"], every=True)
        self.assertEqual(sorted(p.name for p in (self.out / "tries").iterdir()), ["a1-1-grey.png", "a1-2-grey.png"])
        with self.assertRaises(SystemExit):
            A.trial(self.cov / "x", covers=self.cov, comfy=FakeComfy(self.good))


if __name__ == "__main__":
    unittest.main()
