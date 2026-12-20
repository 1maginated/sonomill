"""Roadmap 62 (bug, 20 Dec 2026): covers the Worker laptop painted (the server's older runner writes <covers>\\out\\<id>.png)
never reached Library > Cover review, which reads only <covers>\\ai-out. adopt_outside() brings them in as ready for review.
Temporary folders only; no song or real covers folder is touched."""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import ai_review as V  # noqa: E402


class Adopt(unittest.TestCase):
    def setUp(self):
        self.cov = Path(tempfile.mkdtemp(prefix="cover-adopt-"))
        self.addCleanup(shutil.rmtree, self.cov, True)
        (self.cov / "out").mkdir()
        self.queued = time.time() - 3600
        rows = [{"id": vid, "t": self.queued, "shape": "wide", "method": "ai_outpaint"}
                for vid in ("workerPaint", "alreadyHere", "rejectedOne", "brokenFile", "noPicture", "redoneLater")]
        rows[-1]["t"] = time.time() + 60                      # queued again (Redo) after its old picture was made
        (self.cov / "ai-queue.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        A.save_state(self.cov, {"rejectedOne": {"status": "rejected", "t": int(self.queued) + 10}})
        for vid in ("workerPaint", "alreadyHere", "rejectedOne", "redoneLater"):
            Image.new("RGB", (64, 64), (200, 40, 40)).save(self.cov / "out" / (vid + ".png"))
        (self.cov / "out" / "brokenFile.png").write_bytes(b"\x89PNG half written")
        (self.cov / "ai-out").mkdir()
        Image.new("RGB", (64, 64), (0, 0, 200)).save(self.cov / "ai-out" / "alreadyHere.png")

    def test_worker_painted_cover_shows_as_ready_for_review(self):
        before = {i["id"]: i for i in V.items(self.cov)}
        self.assertEqual((before["workerPaint"]["status"], before["workerPaint"]["has_ai"]), ("waiting", False))
        got = A.adopt_outside(self.cov)
        self.assertEqual(got, ["workerPaint"])
        it = {i["id"]: i for i in V.items(self.cov)}["workerPaint"]
        self.assertEqual((it["status"], it["has_ai"]), ("review", True))
        self.assertIn("workerPaint", [i["id"] for i in V.select(V.items(self.cov), status="review")])
        self.assertTrue((self.cov / "out" / "workerPaint.png").exists())          # the original stays where it was
        self.assertEqual(A.load_state(self.cov)["workerPaint"]["painted"], "out")

    def test_leaves_decided_redone_broken_and_existing_covers_alone(self):
        A.adopt_outside(self.cov)
        st = A.load_state(self.cov)
        self.assertEqual(st["rejectedOne"]["status"], "rejected")
        for vid in ("alreadyHere", "brokenFile", "noPicture", "redoneLater"):
            self.assertNotIn(vid, st)
        with Image.open(self.cov / "ai-out" / "alreadyHere.png") as im:
            self.assertEqual(im.getpixel((0, 0)), (0, 0, 200))                    # not overwritten
        self.assertEqual(A.adopt_outside(self.cov), [])                            # a second pass takes nothing

    def test_panel_list_brings_them_in(self):
        spec = importlib.util.spec_from_file_location("cover_review_panel_62", ROOT / "dashboard" / "panels" / "cover_review_ai.py")
        P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(P)
        P._covers = lambda: self.cov
        logs = []
        ctx = type("Ctx", (), {"log": lambda self, m: logs.append(m)})()
        code, res = P.act("list", {"status": "review"}, ctx)
        self.assertEqual(code, 200)
        self.assertEqual([i["id"] for i in res["items"]], ["workerPaint"])
        self.assertTrue(any("ready for review" in m for m in logs))


if __name__ == "__main__":
    unittest.main()
