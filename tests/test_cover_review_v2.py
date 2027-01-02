r"""Cover review v2 (9 Dec 2026, roadmap 14 / TODO-07): cover_ai_review.py, cover_vision.py and the Library > Cover review
panel, with a temp covers folder, a temp library and a fake vision model. Nothing online, no ComfyUI.
    python -m unittest tests.test_cover_review_v2 -v
"""
import importlib.util, io, json, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import ai_review as V  # noqa: E402
from sonomill.covers import router as R  # noqa: E402
from sonomill.covers import vision as CV  # noqa: E402


def jpeg(w, h, colour=(40, 90, 160), noise=True):
    a = np.zeros((h, w, 3), dtype=np.uint8) + np.array(colour, dtype=np.uint8)
    if noise:
        a = (a + np.random.default_rng(1).integers(0, 12, (h, w, 3))).astype(np.uint8)
    b = io.BytesIO()
    Image.fromarray(a).save(b, "JPEG")
    return b.getvalue()


def mp3_with_cover(path, data):
    from mutagen.id3 import ID3, APIC
    path.write_bytes(b"")
    t = ID3()
    t.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=data))
    t.save(str(path))


def apic(path):
    from mutagen.id3 import ID3
    return ID3(str(path)).getall("APIC")[0].data


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cov = Path(self.tmp.name) / "covers"
        self.lib = Path(self.tmp.name) / "lib"
        (self.lib / "Main").mkdir(parents=True)
        V._MP3.update(t=0.0, lib=None, map={})
        shapes = {"r1": "wide_title", "r2": "inset_rect", "r3": "wide_title", "w1": "wide_title", "w2": "inset_rect",
                  "f1": "text_card", "ok1": "wide_title", "no1": "wide_title"}
        queued = time.time() - 1000            # songs were queued before any of the states below were written
        for vid, shape in shapes.items():
            R.save_original(vid, jpeg(1280, 720), covers=self.cov)
            with mock.patch("time.time", return_value=queued):
                R.queue_ai(vid, {"method": "ai_outpaint", "shape": shape, "why": "test"}, covers=self.cov)
        (self.cov / "ai-out").mkdir()
        now = int(time.time())
        st = {"r1": {"status": "review", "t": now - 30}, "r2": {"status": "review", "t": now - 20},
              "r3": {"status": "review", "t": now - 10}, "f1": {"status": "failed", "fails": 3, "error": "boom", "t": now},
              "w2": {"status": "retry", "fails": 1, "error": "comfy timeout", "t": now},
              "ok1": {"status": "applied", "t": now - 100}, "no1": {"status": "rejected", "t": now - 90}}
        A.save_state(self.cov, st)
        for vid in ("r1", "r2", "r3", "ok1", "no1"):
            Image.new("RGB", (A.SIDE, A.SIDE), (40, 90, 160)).save(self.cov / "ai-out" / (vid + ".png"))
        self.old = jpeg(300, 300, (200, 10, 10), noise=False)
        for vid in ("r1", "r2", "r3", "ok1"):
            mp3_with_cover(self.lib / "Main" / (vid + ".mp3"), self.old)


class ListTest(Base):
    def test_items_carry_state_kind_and_queue_place(self):
        its = {i["id"]: i for i in V.items(self.cov)}
        self.assertEqual(its["r1"]["status"], "review")
        self.assertEqual(its["r2"]["kind"], "inset_rect")
        self.assertEqual(its["w1"]["status"], "waiting")
        self.assertEqual(its["w1"]["place"], 1)               # w1 is the first queued id with no state
        self.assertEqual(its["w2"]["status"], "retry")
        self.assertEqual(its["w2"]["place"], 2)               # a retry stays in the queue behind it
        self.assertEqual(its["w2"]["error"], "comfy timeout")
        self.assertEqual(its["f1"]["fails"], 3)
        self.assertTrue(its["r1"]["has_ai"] and its["r1"]["has_orig"])

    def test_select_filters_and_counts(self):
        its = V.items(self.cov)
        ready = V.select(its, "review")
        self.assertEqual([i["id"] for i in ready], ["r3", "r2", "r1"])         # newest first
        self.assertEqual([i["id"] for i in V.select(its, "review", order="old")], ["r1", "r2", "r3"])
        self.assertEqual([i["id"] for i in V.select(its, "review", kind="inset_rect")], ["r2"])
        self.assertEqual([i["id"] for i in V.select(its, "waiting")], ["w1", "w2"])
        c = V.counts(its)
        self.assertEqual(c["status"], {"review": 3, "waiting": 2, "failed": 1, "applied": 1, "rejected": 1})
        self.assertEqual(c["kind"], {"wide_title": 2, "inset_rect": 1})
        self.assertEqual(c["retrying"], 1)
        self.assertEqual(c["vision"], {"unchecked": 3})

    def test_flags_admin_wins_and_clear_silences_older_checks(self):
        V.update_notes(self.cov, {"r1": {"check": {"issues": ["seam"], "t": int(time.time()) - 5}}})
        its = {i["id"]: i for i in V.items(self.cov)}
        self.assertEqual(its["r1"]["flag"]["by"], "check")
        V.set_flag(["r1"], "odd_faces", self.cov)
        its = {i["id"]: i for i in V.items(self.cov)}
        self.assertEqual(its["r1"]["flag"], dict(its["r1"]["flag"], issue="odd_faces", by="admin"))
        V.set_flag(["r1"], None, self.cov)
        self.assertNotIn("flag", {i["id"]: i for i in V.items(self.cov)}["r1"])
        with self.assertRaises(ValueError):
            V.set_flag(["r1"], "nonsense", self.cov)

    def test_a_cover_an_admin_flagged_is_judged(self):
        """2 Jan 2027: "flagging them still shows up in the like havent judged category"."""
        V.update_notes(self.cov, {v: {"check": {"issues": ["seam"], "t": int(time.time()) - 5}} for v in ("r1", "r2")})
        V.set_flag(["r1"], "odd_faces", self.cov)
        its = V.items(self.cov)
        self.assertEqual([i["id"] for i in V.select(its, "review")], ["r3", "r2"])
        self.assertEqual([i["id"] for i in V.select(its, "review", flag="yes")], ["r2"])        # a check's flag is only a hint
        self.assertEqual([i["id"] for i in V.select(its, "flagged")], ["r1"])
        self.assertEqual([i["id"] for i in V.select(its, "")].count("r1"), 1)
        c = V.counts(its)
        self.assertEqual((c["status"]["review"], c["status"]["flagged"], c["flagged"], sum(c["kind"].values())), (2, 1, 1, 2))
        self.assertEqual(V.decide(["r1"], "approve", self.cov, lib=self.lib)["done"], ["r1"])   # it can still be used

    def test_undo_of_a_flag_brings_the_check_back_and_clearing_it_does_not(self):
        V.update_notes(self.cov, {"r1": {"check": {"issues": ["seam"], "t": int(time.time()) - 5}}})
        V.set_flag(["r1"], "odd_faces", self.cov)
        V.set_flag(["r1"], None, self.cov, undo=True)
        self.assertEqual({i["id"]: i for i in V.items(self.cov)}["r1"]["flag"]["by"], "check")
        V.set_flag(["r1"], None, self.cov)
        self.assertNotIn("flag", {i["id"]: i for i in V.items(self.cov)}["r1"])


class DecideTest(Base):
    def test_approve_writes_backs_up_and_undo_restores(self):
        res = V.decide(["r1", "ok1", "w1"], "approve", self.cov, lib=self.lib)
        self.assertEqual(res["done"], ["r1"])
        self.assertEqual(sorted(res["not_waiting"]), ["ok1", "w1"])        # only covers waiting for review are touched
        self.assertEqual(A.load_state(self.cov)["r1"]["status"], "applied")
        self.assertNotEqual(apic(self.lib / "Main" / "r1.mp3"), self.old)
        self.assertEqual((self.cov / "backup" / "r1.jpg").read_bytes(), self.old)
        ok, _ = V.undo("r1", self.cov, lib=self.lib)
        self.assertTrue(ok)
        self.assertEqual(apic(self.lib / "Main" / "r1.mp3"), self.old)
        self.assertEqual(A.load_state(self.cov)["r1"]["status"], "review")

    def test_skip_and_undo_never_touch_the_song(self):
        before = (self.lib / "Main" / "r2.mp3").read_bytes()
        self.assertEqual(V.decide(["r2"], "skip", self.cov, lib=self.lib)["done"], ["r2"])
        self.assertEqual(A.load_state(self.cov)["r2"]["status"], "rejected")
        self.assertEqual(V.undo("r2", self.cov, lib=self.lib)[0], True)
        self.assertEqual(A.load_state(self.cov)["r2"]["status"], "review")
        self.assertEqual((self.lib / "Main" / "r2.mp3").read_bytes(), before)

    def test_missing_song_and_missing_backup(self):
        self.assertEqual(V.decide(["r3"], "approve", self.cov, lib=Path(self.tmp.name) / "empty")["missing"], ["r3"])
        self.assertEqual(A.load_state(self.cov)["r3"]["status"], "review")
        ok, msg = V.undo("ok1", self.cov, lib=self.lib)                 # applied, but no backup was ever kept
        self.assertFalse(ok)
        self.assertIn("backup", msg)

    def test_night_job_save_does_not_undo_a_decision(self):
        # the night job holds an old copy of ai-state.json; its next write must keep the admin's decision
        V.decide(["r2"], "skip", self.cov, lib=self.lib)
        A.update_state(self.cov, {"w1": {"status": "review", "t": 1}})
        st = A.load_state(self.cov)
        self.assertEqual(st["r2"]["status"], "rejected")
        self.assertEqual(st["w1"]["status"], "review")

    def test_run_merges_state_per_cover(self):
        calls = []
        real = A.update_state
        with mock.patch.object(A, "update_state", side_effect=lambda c, ch: calls.append(dict(ch)) or real(c, ch)):
            A.update_state(self.cov, {"x": {"status": "review"}})
        self.assertEqual(calls, [{"x": {"status": "review"}}])
        src = (ROOT / "sonomill" / "covers" / "ai.py").read_text(encoding="utf-8")
        run_src = src[src.index("def run("):src.index("def approve(")]
        self.assertNotIn("save_state(covers, st)", run_src)               # run() writes per cover through update_state


class ThumbTest(Base):
    def test_previews_and_cache(self):
        for which in ("orig", "ai", "now"):
            data = V.thumb("r1", which, 256, self.cov, lib=self.lib)
            self.assertTrue(data and data[:2] == b"\xff\xd8", which)
            self.assertLessEqual(max(Image.open(io.BytesIO(data)).size), 256)
        self.assertTrue((self.cov / V.THUMBS / "r1-orig-256.jpg").exists())
        self.assertIsNone(V.thumb("r1", "evil", 256, self.cov, lib=self.lib))
        self.assertIsNone(V.thumb("../x", "orig", 256, self.cov, lib=self.lib))
        self.assertIsNone(V.thumb("zz", "ai", 256, self.cov, lib=self.lib))
        R.save_original("stray", jpeg(64, 64), covers=self.cov)                 # a picture, but never queued for AI
        self.assertIsNone(V.thumb("stray", "orig", 256, self.cov, lib=self.lib))


class VisionTest(Base):
    def test_parse_answer(self):
        self.assertEqual(CV.parse_answer('<think>hmm</think> ```json\n{"verdict": "problem", "issues": ["seam", "bogus"], "note": "edge"}\n```'),
                         {"verdict": "problem", "issues": ["seam"], "note": "edge"})
        self.assertEqual(CV.parse_answer('{"verdict": "problem", "issues": []}')["issues"], ["other"])
        self.assertEqual(CV.parse_answer('{"verdict": "ok", "issues": ["seam"]}')["issues"], [])
        self.assertIsNone(CV.parse_answer("looks great"))
        self.assertIsNone(CV.parse_answer('{"verdict": "maybe"}'))

    def test_model_judges_check_verifies(self):
        seam = {"issues": ["seam"], "seam": {}, "text": 0}
        clean = {"issues": [], "seam": {}, "text": 0}
        p = {"verdict": "problem", "issues": ["seam"], "note": ""}
        self.assertEqual(CV.combine(p, seam)["verdict"], "problem")          # confirmed
        self.assertEqual(CV.combine(p, clean)["verdict"], "unsure")          # the check did not see it
        self.assertEqual(CV.combine({"verdict": "ok", "issues": [], "note": ""}, clean)["verdict"], "fine")
        self.assertEqual(CV.combine({"verdict": "ok", "issues": [], "note": ""}, seam)["verdict"], "unsure")
        self.assertEqual(CV.combine({"verdict": "problem", "issues": ["odd_faces"], "note": ""}, clean)["verdict"], "problem")
        self.assertEqual(CV.combine(None, clean)["verdict"], "unsure")

    def test_run_checks_then_asks_only_flagged(self):
        Image.new("RGB", (A.SIDE, A.SIDE), (40, 90, 160)).save(self.cov / "ai-out" / "r2.png")
        keep = A.look("r1", A.queue_rows(self.cov)["r1"], self.cov, Image.new("RGB", (A.SIDE, A.SIDE)))[2]
        img = Image.new("RGB", (A.SIDE, A.SIDE), (40, 90, 160))
        ImageDraw.Draw(img).rectangle((0, 0, A.SIDE, keep[1] - 1), fill=(250, 250, 250))   # a white band up to the kept picture
        img.save(self.cov / "ai-out" / "r1.png")
        asked = []

        def post(url, body):
            asked.append(body["messages"][0]["content"][1]["image_url"]["url"][:30])
            return {"choices": [{"message": {"content": '{"verdict": "problem", "issues": ["seam"], "note": "a white band"}'}}]}

        with mock.patch.object(CV, "text_in_painted", return_value=0):
            s = CV.run(self.cov, post=post, cfg={"cover_vision_model": "test-vlm"}, base="http://x/v1", log=lambda *_: None)
        self.assertEqual(s["checked"], 3)
        self.assertEqual(s["check_flags"], 1)
        self.assertEqual(s["asked"], 1)                                     # only the flagged cover goes to the model
        self.assertTrue(asked[0].startswith("data:image/jpeg;base64,"))
        notes = V.load_notes(self.cov)
        self.assertEqual(notes["r1"]["vision"]["verdict"], "problem")
        self.assertEqual(notes["r1"]["vision"]["confirmed"], ["seam"])
        self.assertNotIn("vision", notes.get("r2", {}))
        self.assertIsNone(CV.running(self.cov))
        self.assertEqual(CV.last_result(self.cov)["problem"], 1)
        # a second run checks nothing new and asks nothing
        with mock.patch.object(CV, "text_in_painted", return_value=0):
            s2 = CV.run(self.cov, post=post, cfg={"cover_vision_model": "test-vlm"}, base="http://x/v1", log=lambda *_: None)
        self.assertEqual((s2["checked"], s2["asked"]), (0, 0))

    def test_no_model_runs_the_cpu_check_only(self):
        with mock.patch.object(CV, "text_in_painted", return_value=None):
            s = CV.run(self.cov, cfg={}, base=None, log=lambda *_: None)
        self.assertIsNone(s["model"])
        self.assertEqual(s["asked"], 0)


class PanelTest(Base):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("panel_cover_review_ai", ROOT / "dashboard" / "panels" / "cover_review_ai.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)
        p = mock.patch.object(self.P, "_covers", return_value=self.cov)
        p.start(); self.addCleanup(p.stop)
        V._MP3.update(t=time.time(), lib="x", map={p.stem: p for p in (self.lib / "Main").glob("*.mp3")})
        p2 = mock.patch.object(V, "mp3_index", return_value=V._MP3["map"])
        p2.start(); self.addCleanup(p2.stop)
        self.ctx = mock.Mock()

    def test_list_decide_flag_and_bad_input(self):
        code, r = self.P.act("list", {"status": "review", "limit": 2}, self.ctx)
        self.assertEqual((code, r["total"], len(r["items"])), (200, 3, 2))
        self.assertEqual(len(r["all_ids"]), 3)
        code, r = self.P.act("decide", {"ids": ["r1", "../x"], "action": "skip"}, self.ctx)
        self.assertEqual((code, r["done"]), (200, ["r1"]))
        self.assertEqual(self.P.act("decide", {"ids": ["r2"], "action": "delete"}, self.ctx)[0], 400)
        self.assertEqual(self.P.act("flag", {"ids": ["r2"], "issue": "seam"}, self.ctx)[0], 200)
        self.assertEqual(self.P.act("flag", {"ids": ["r2"], "issue": "bad"}, self.ctx)[0], 400)
        self.assertEqual(self.P.act("undo", {"ids": ["r1"]}, self.ctx)[0], 200)
        self.assertEqual(self.P.act("undo", {"ids": ["w1"]}, self.ctx)[0], 409)
        self.assertEqual(self.P.act("list", {"offset": "x"}, self.ctx)[0], 400)

    def test_batch_is_capped_per_request(self):
        code, r = self.P.act("decide", {"ids": ["r%d" % i for i in range(200)], "action": "skip"}, self.ctx)
        self.assertEqual(code, 200)
        self.assertEqual(len(r["done"]) + len(r["not_waiting"]), self.P.BATCH_MAX)

    def test_get_summary(self):
        with mock.patch("sonomill.covers.vision.model_name", return_value=""):
            g = self.P.get()
        self.assertIn("3 ready for review", g["summary"])
        self.assertEqual(g["data"]["counts"]["status"]["waiting"], 2)

    def test_the_numbers_leave_out_what_an_admin_flagged(self):
        V.set_flag(["r1"], "seam", self.cov)
        with mock.patch.object(V, "gone_covers", return_value=set()):
            self.assertEqual(self.P.feed()["metrics"]["covers_to_review"], 2)
        with mock.patch("sonomill.covers.vision.model_name", return_value=""):
            self.assertIn("2 ready for review; 1 you flagged", self.P.get()["summary"])
        spec = importlib.util.spec_from_file_location("panel_cover_settings_flagged", ROOT / "dashboard" / "panels" / "cover_settings.py")
        CS = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(CS)
        self.assertEqual(CS._ai_status(self.cov)["review"], 2)

    def test_checks_refuse_while_running(self):
        (self.cov / CV.RUNNING).write_text(json.dumps({"t": int(time.time())}), encoding="utf-8")
        self.assertEqual(self.P.act("checks", {}, self.ctx)[0], 409)


class FrontEndTest(unittest.TestCase):
    def test_tab_route_and_settings_link(self):
        app = ROOT / "dashboard" / "static" / "app"
        self.assertIn("{ id: 'review', title: 'Cover review'", (app / "js" / "pages.js").read_text(encoding="utf-8"))
        self.assertIn("import('./coverreview.js')", (app / "js" / "pages" / "library.js").read_text(encoding="utf-8"))
        self.assertIn("#/library/review", (app / "js" / "pages" / "coversettings.js").read_text(encoding="utf-8"))
        svg = (app / "icons.svg").read_text(encoding="utf-8")
        js = (app / "js" / "pages" / "coverreview.js").read_text(encoding="utf-8")
        import re
        for name in set(re.findall(r"icon\('([a-z0-9-]+)'", js)):
            self.assertIn('id="%s"' % name, svg, name)
        self.assertIn("'/api/cover-review/img", js.replace("`/api/cover-review/img", "'/api/cover-review/img"))


if __name__ == "__main__":
    unittest.main()
