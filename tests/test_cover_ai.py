r"""cover_ai.py (2 Dec 2026): the AI outpaint queue, with a fake ComfyUI. Temp config, temp covers folder, nothing online.
    python -m unittest tests.test_cover_ai -v
"""
import io, json, sys, tempfile, time, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import router as R  # noqa: E402
from sonomill.covers import settings as S  # noqa: E402
from sonomill.worker import free as worker_free  # noqa: E402

NIGHT = datetime(2026, 12, 2, 2, 0)
NOON = datetime(2026, 12, 2, 12, 0)


def jpeg(w, h, seed=3):
    rng = np.random.default_rng(seed)
    b = io.BytesIO()
    Image.fromarray(rng.integers(0, 255, (h, w, 3), dtype=np.uint8)).save(b, "JPEG")
    return b.getvalue()


class FakeComfy:
    def __init__(self, fail=False):
        self.fail, self.graphs, self.uploads = fail, [], []

    def alive(self):
        return True

    def upload(self, img, name):
        self.uploads.append((name, img.size))
        return name

    def run(self, graph):
        if self.fail:
            raise RuntimeError("boom")
        self.graphs.append(graph)
        return Image.new("RGB", (A.SIDE, A.SIDE), (255, 0, 0))


class WithoutAGraphicsCard(unittest.TestCase):
    """23 Dec 2026: ComfyUI on the processor works, but 15 minutes a cover was too short, so every one failed three times."""
    def comfy(self, devices, running=()):
        calls, c = [], A.Comfy("http://127.0.0.1:1")

        def req(path, data=None, headers=None, timeout=None):
            calls.append((path, json.loads(data) if data else None))
            return json.dumps({"/system_stats": {"devices": [{"type": d} for d in devices]}, "/prompt": {"prompt_id": "mine"},
                               "/queue": {"queue_running": [[0, r] for r in running]}}.get(path, {})).encode()
        c._req = req
        return c, calls

    def waited(self, devices, running=()):
        c, calls = self.comfy(devices, running)
        clock = [0]
        with mock.patch.object(A.time, "time", lambda: clock[0]), mock.patch.object(A.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + 300)):
            with self.assertRaises(TimeoutError):
                c.run({})
        return clock[0], calls

    def test_a_processor_gets_longer(self):
        self.assertEqual(self.waited(["cuda"])[0], 900)
        self.assertEqual(self.waited(["cpu"])[0], 3 * 3600)
        self.assertEqual(self.waited(["cuda", "cpu"])[0], 900)
        self.assertEqual(self.waited([])[0], 900)

    def test_only_our_own_late_job_is_stopped(self):
        mine, other = self.waited(["cuda"], ["mine"])[1], self.waited(["cuda"], ["other"])[1]
        self.assertIn(("/interrupt", {"prompt_id": "mine"}), mine)
        self.assertIn(("/queue", {"delete": ["mine"]}), other)
        self.assertNotIn("/interrupt", [p for p, _ in other])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / "config.json"
        self.cfg.write_text("{}", encoding="utf-8")
        self.cov = Path(self.tmp.name) / "covers"
        p = mock.patch.object(S, "CONFIG", self.cfg)
        p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(worker_free, "STATE", str(Path(self.tmp.name) / "worker-loaded.json"))   # not the real one
        p.start(); self.addCleanup(p.stop)
        S._cache["v"] = None
        for vid in ("a1", "b2", "c3"):
            R.save_original(vid, jpeg(1280, 720), covers=self.cov)
            R.queue_ai(vid, {"method": "ai_outpaint", "shape": "wide_title", "why": "t"}, covers=self.cov)

    def tearDown(self):
        self.tmp.cleanup()


class QueueTest(Base):
    def test_off_does_nothing(self):
        self.assertEqual(A.run(self.cov, log=lambda *_: None, now=NIGHT)["skipped"], "ai off")
        S.save({"preset": "best", "ai_where": "local"})
        S.save({"preset": "light"})
        self.assertEqual(A.run(self.cov, log=lambda *_: None, now=NIGHT)["skipped"], "ai off")   # Light never uses AI

    def test_quiet_hours(self):
        S.save({"preset": "best", "ai_where": "local"})
        self.assertEqual(A.run(self.cov, log=lambda *_: None, now=NOON)["skipped"], "not quiet hours")
        self.assertTrue(A.in_window("22:00-06:00", datetime(2026, 1, 1, 23, 0)))
        self.assertTrue(A.in_window("22:00-06:00", datetime(2026, 1, 1, 5, 0)))
        self.assertFalse(A.in_window("22:00-06:00", datetime(2026, 1, 1, 12, 0)))

    def test_run_paints_and_holds_for_review(self):
        S.save({"preset": "best", "ai_where": "remote", "ai_per_night": 2, "ai_edge": "keep_original"})
        fake = FakeComfy()
        with mock.patch.object(A.Z, "BAD", 9):                 # the fake's flat red has a line; keep it (tests/test_cover_seams.py)
            res = A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=fake)
        self.assertEqual(res["done"], 2)                       # ai_per_night caps it
        self.assertEqual(A.status(self.cov), {"waiting": 1, "review": 2})
        out = Image.open(self.cov / "ai-out" / "a1.png")
        self.assertEqual(out.size, (A.SIDE, A.SIDE))
        # with keep_original the real picture stays: the middle row is not the fake's red (the default, repaint, is EdgeTest's)
        mid = np.asarray(out)[A.SIDE // 2, A.SIDE // 2]
        self.assertFalse(tuple(mid) == (255, 0, 0))
        top = np.asarray(out)[2, A.SIDE // 2]
        self.assertEqual(tuple(top), (255, 0, 0))              # the painted band comes from ComfyUI
        g = fake.graphs[0]
        self.assertEqual(g["2"]["inputs"]["image"], "sonomill_a1.png")
        self.assertIsInstance(g["7"]["inputs"]["seed"], int)
        self.assertNotIn("_note", g)

    def test_redo_queues_finished_songs_again(self):
        # 19 Dec 2026 bug: Settings > Covers > Redo queued songs that already had an AI cover, but their old "done"
        # or "applied" state kept them out of the queue, so the Worker painted nothing
        S.save({"preset": "best", "ai_where": "local"})
        A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=FakeComfy())
        self.assertEqual(A.status(self.cov)["waiting"], 0)
        st = A.load_state(self.cov)
        for vid in st:
            st[vid]["status"], st[vid]["t"] = "applied", int(time.time()) + 100
        A.save_state(self.cov, st)
        self.assertEqual(A.queue(self.cov), [])
        with mock.patch("time.time", return_value=time.time() + 200):
            R.queue_ai("b2", {"method": "ai_outpaint", "shape": "wide_title", "why": "redo"}, covers=self.cov)
        self.assertEqual([r["id"] for r in A.queue(self.cov)], ["b2"])
        fake = FakeComfy()
        self.assertEqual(A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=fake)["done"], 1)
        self.assertEqual(A.load_state(self.cov)["b2"]["status"], "review")   # painted again, waiting for review

    def test_failures_retry_then_stop(self):
        S.save({"preset": "best", "ai_where": "local"})
        for _ in range(3):
            A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=FakeComfy(fail=True))
        st = A.load_state(self.cov)
        self.assertEqual(st["a1"]["status"], "failed")
        self.assertEqual(A.status(self.cov)["waiting"], 0)     # three failures: it stops trying
        self.assertEqual(st["a1"]["fails"], 3)

    def test_canvas_masks(self):
        im = Image.open(io.BytesIO(jpeg(1280, 720)))
        shape, info = R.classify(im)
        base, mask = A.canvas(im, "ai_outpaint", info)
        m = np.asarray(mask)
        self.assertEqual(base.size, (A.SIDE, A.SIDE))
        self.assertGreater(m[5, A.SIDE // 2], 200)            # top band: paint
        self.assertLess(m[A.SIDE // 2, A.SIDE // 2], 20)      # middle: keep
        sq = Image.open(io.BytesIO(jpeg(800, 800)))
        self.assertEqual(np.asarray(A.canvas(sq, "ai_outpaint", R.classify(sq)[1])[1]).max(), 0)

    def test_panel_gutter_is_trimmed_and_prefill_uses_panel_colours(self):
        # a red panel inside a white paper margin, like a manga page: the margin must not reach the canvas
        a = np.full((900, 600, 3), 250, np.uint8)
        a[60:840, 50:550] = (200, 30, 30)
        a[60:840, 50:550] += np.random.RandomState(1).randint(0, 20, (780, 500, 3)).astype(np.uint8)
        pic = Image.fromarray(a)
        t = A.trim_gutter(pic)
        self.assertLess(t.size[0], 600)
        self.assertLess(t.size[1], 900)
        self.assertLess(np.asarray(t)[..., 1].mean(), 80)        # no white left at the edges
        info = {"content": (0, 0, 600, 900), "inset": None}
        base, mask = A.canvas(pic, "smart_outpaint", info)
        corner = np.asarray(base)[:40, :40]
        self.assertGreater(corner[..., 0].mean(), 150)          # pre-filled red, not paper white
        self.assertLess(corner[..., 1].mean(), 90)
        # a picture with no margin is left alone
        plain = Image.fromarray(a[60:840, 50:550].copy())
        self.assertEqual(A.trim_gutter(plain).size, plain.size)

    def test_workflow_by_shape_and_bom(self):
        a, b = Path(self.tmp.name) / "a.json", Path(self.tmp.name) / "b.json"
        a.write_bytes(b"\xef\xbb\xbf" + json.dumps({"1": {"class_type": "A", "inputs": {"i": "%IMAGE%"}}}).encode())
        b.write_text(json.dumps({"1": {"class_type": "B", "inputs": {"i": "%IMAGE%"}}}))
        raw = {"comfyui_workflow": str(a), "comfyui_workflow_by_shape": {"inset_rect": str(b)}}
        self.assertEqual(A.workflow_graph("i.png", "m.png", 1, raw=raw, shape="inset_rect")["1"]["class_type"], "B")
        self.assertEqual(A.workflow_graph("i.png", "m.png", 1, raw=raw, shape="wide_title")["1"]["class_type"], "A")
        self.assertEqual(A.workflow_graph("i.png", "m.png", 1, raw=raw)["1"]["inputs"]["i"], "i.png")

    def test_whole_pictures_keep_the_blur_prefill(self):
        a = np.zeros((360, 640, 3), np.uint8)
        a[:, :, 2] = np.linspace(0, 255, 640).astype(np.uint8)[None, :]
        a[:4] = 255                                              # a bright top row edge_prefill would smear upward
        im = Image.fromarray(a)
        base, _ = A.canvas(im, "ai_outpaint", {"content": (0, 0, 640, 360), "inset": None})
        self.assertLess(np.asarray(base)[:100, :, 0].mean(), 150)  # not a white streak band

    def test_shape_prompts(self):
        wf = Path(self.tmp.name) / "wf.json"
        wf.write_text(json.dumps({"1": {"class_type": "X", "inputs": {"p": "%PROMPT%"}}}))
        g = A.workflow_graph("i.png", "m.png", 1, raw={"comfyui_workflow": str(wf)}, prompt=A.PROMPTS["inset_rect"])
        self.assertIn("no white margin", g["1"]["inputs"]["p"])
        self.assertEqual(A.workflow_graph("i.png", "m.png", 1, raw={"comfyui_workflow": str(wf)})["1"]["inputs"]["p"], A.PROMPT)

    def test_custom_workflow_and_checkpoint(self):
        wf = Path(self.tmp.name) / "wf.json"
        wf.write_text(json.dumps({"1": {"class_type": "X", "inputs": {"a": "%CHECKPOINT%", "b": "%MASK%", "s": "%SEED%"}}}))
        g = A.workflow_graph("i.png", "m.png", 7, raw={"comfyui_workflow": str(wf), "comfyui_checkpoint": "flux2.safetensors"})
        self.assertEqual(g["1"]["inputs"], {"a": "flux2.safetensors", "b": "m.png", "s": 7})

    def test_approve_writes_with_backup(self):
        S.save({"preset": "best", "ai_where": "local", "ai_per_night": 1})
        A.run(self.cov, log=lambda *_: None, now=NIGHT, comfy=FakeComfy())
        lib = Path(self.tmp.name) / "lib"; lib.mkdir()
        (lib / "a1.mp3").write_bytes(b"x")
        with mock.patch.object(R, "_backup_cover") as bk, mock.patch("sonomill.fetch.extsources.embed_cover") as emb:
            self.assertEqual(A.approve("all", self.cov, lib=lib, log=lambda *_: None), 1)
        bk.assert_called_once()
        emb.assert_called_once()
        self.assertEqual(A.load_state(self.cov)["a1"]["status"], "applied")


class EdgeTest(Base):
    """Roadmap item 19 (bug 7): the seam where the original was pasted back over the AI picture. "ai_edge" picks how the
    kept picture meets the painted part: repaint (default: the model's picture as it is), keep_original (the old
    paste-back) or blend (wider, colour-matched transition)."""

    def shapes(self):
        side = 512
        out = Image.new("RGB", (side, side), (200, 60, 60))           # the model's picture
        base = Image.new("RGB", (side, side), (40, 40, 160))          # the kept original
        mask = Image.new("L", (side, side), 255)
        mask.paste(Image.new("L", (320, 320), 0), (96, 96))
        mask = mask.filter(ImageFilter.GaussianBlur(A.FEATHER / 2))
        return out, base, mask

    def row(self, img):
        a = np.asarray(img).astype(int)
        return a[256, :, :]

    def test_default_is_repaint(self):
        self.assertEqual(S.load(True)["ai_edge"], "repaint")
        self.assertEqual(S.clean({"ai_edge": "glue"})["ai_edge"], "repaint")
        self.assertEqual(S.clean({"ai_edge": "blend"})["ai_edge"], "blend")

    def test_repaint_keeps_the_model_picture(self):
        out, base, mask = self.shapes()
        self.assertEqual(A.finish(out, base, mask, "repaint").tobytes(), out.tobytes())

    def test_keep_original_pastes_back(self):
        out, base, mask = self.shapes()
        r = A.finish(out, base, mask, "keep_original")
        self.assertEqual(r.getpixel((256, 256)), (40, 40, 160))
        self.assertEqual(r.getpixel((2, 2)), (200, 60, 60))

    def test_blend_is_softer_than_paste_back(self):
        out, base, mask = self.shapes()
        hard = np.abs(np.diff(self.row(A.finish(out, base, mask, "keep_original")), axis=0)).max()
        soft = np.abs(np.diff(self.row(A.finish(out, base, mask, "blend")), axis=0)).max()
        self.assertLess(soft, hard)
        r = A.finish(out, base, mask, "blend")
        self.assertEqual(r.getpixel((2, 2)), (200, 60, 60), "the painted border stays the model's")
        c = r.getpixel((256, 256))
        self.assertTrue(all(abs(a - b) <= 30 for a, b in zip(c, (40, 40, 160))), c)   # the middle stays close to the original

    def test_unknown_edge_falls_back_to_repaint(self):
        out, base, mask = self.shapes()
        self.assertEqual(A.finish(out, base, mask, "nonsense").tobytes(), out.tobytes())

    def test_paint_uses_the_setting(self):
        row = {"method": "ai_outpaint", "shape": "wide_title"}
        p = A.paint("a1", row, S.clean({}), FakeComfy(), self.cov)
        self.assertEqual(Image.open(p).convert("RGB").getpixel((A.SIDE // 2, A.SIDE // 2)), (255, 0, 0))
        p = A.paint("a1", row, S.clean({"ai_edge": "keep_original"}), FakeComfy(), self.cov)
        self.assertNotEqual(Image.open(p).convert("RGB").getpixel((A.SIDE // 2, A.SIDE // 2)), (255, 0, 0))


class SmartCropTest(unittest.TestCase):
    def test_router_uses_the_tuned_package(self):
        import sonomill_cover
        img = Image.open(io.BytesIO(jpeg(1280, 720)))
        shape, info = R.classify(img)
        with mock.patch.object(sonomill_cover, "make_square_cover", wraps=sonomill_cover.make_square_cover) as m, \
             mock.patch.dict("os.environ", {"SONOMILL_OFFLINE": "1"}):
            out = R.make_cpu_cover(img, "smart_crop", info, size=300)
        self.assertTrue(m.called)
        self.assertEqual(out.size, (300, 300))


if __name__ == "__main__":
    unittest.main()
