r"""gap-notice.py (23 Nov 2026, LST-01): outages when phone plays could not reach Navidrome.

Synthetic minute-by-minute health samples in a temporary folder; nothing reads or writes digest\.
Covered: a hole in the samples (the PC off) is reported as before; Navidrome not answering while samples continue (the
20 Nov case, nav_ms null) is now reported; a short blip is not; a Navidrome outage touching a PC-off hole is one merged
gap; a window recorded as handled stays handled; an outage still running at the newest sample is reported.
"""
import json, os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402

T0 = 1795000000            # any fixed epoch; samples every 60 s
H = 3600


class GapNoticeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-gap-"))
        self.g = load_script("sonomill/ops/gap_notice.py", "gap_notice_under_test")
        self.g.HIST = self.tmp / "metrics-history.jsonl"
        self.g.OUT_JSON, self.g.OUT_MD = self.tmp / "gap-notice.json", self.tmp / "gap-notice.md"
        self.g.HANDLED = self.tmp / "gap-notice-handled.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, spans):
        """spans: [(start_h, end_h, nav_ms or None, present)]; absent spans leave no samples (the PC off)."""
        with open(self.g.HIST, "w", encoding="utf-8") as f:
            for a, b, nav, present in spans:
                if present:
                    for t in range(int(T0 + a * H), int(T0 + b * H), 60):
                        f.write(json.dumps({"t": t, "cpu": 3, "nav_ms": nav}) + "\n")

    def run_notice(self, *args):
        with mock.patch.object(sys, "argv", ["gap-notice.py"] + list(args)), mock.patch("builtins.print"):
            self.assertEqual(self.g.main(), 0)
        return json.loads(self.g.OUT_JSON.read_text(encoding="utf-8"))

    def test_pc_off_is_reported_as_before(self):
        self.write([(0, 2, 12, True), (2, 8, 12, False), (8, 10, 12, True)])
        r = self.run_notice()
        self.assertEqual([(g["hours"], g["kind"]) for g in r["gaps_to_deal_with"]], [(6.0, "pc")])

    def test_navidrome_down_while_pc_runs_is_reported(self):
        self.write([(0, 2, 12, True), (2, 16.5, None, True), (16.5, 18, 15, True)])
        r = self.run_notice()
        self.assertEqual([(g["hours"], g["kind"]) for g in r["gaps_to_deal_with"]], [(14.5, "navidrome")])
        self.assertIn("Navidrome did not answer while the PC ran", self.g.OUT_MD.read_text(encoding="utf-8"))

    def test_short_blip_is_not_a_gap(self):
        self.write([(0, 2, 12, True), (2, 2.5, None, True), (2.5, 4, 12, True)])
        self.assertEqual(self.run_notice()["gaps_total"], 0)

    def test_outage_touching_pc_off_is_one_gap(self):
        # Navidrome stops answering, then the PC goes off, then it comes back with Navidrome still down for a while
        self.write([(0, 1, 12, True), (1, 3, None, True), (3, 6, None, False), (6, 7, None, True), (7, 9, 12, True)])
        r = self.run_notice()
        self.assertEqual([(g["hours"], g["kind"]) for g in r["gaps_to_deal_with"]], [(6.0, "navidrome+pc")])

    def test_two_short_pc_holes_one_sample_apart_stay_separate(self):
        self.write([(0, 1, 12, True), (4, 4 + 1 / 60.0, 12, True), (7, 8, 12, True)])     # 3 h off, 1 sample, 3 h off
        self.assertEqual(self.run_notice()["gaps_total"], 0)

    def test_handled_window_stays_handled(self):
        self.write([(0, 2, 12, True), (2, 16.5, None, True), (16.5, 18, 15, True)])
        first = self.run_notice()["gaps_to_deal_with"][0]
        with mock.patch("builtins.print"), mock.patch.object(sys, "argv", ["gap-notice.py", "--handled", first["from"][:14] + "00",
                                                                           first["to"][:14] + "59", "test"]):
            self.g.main()
        r = self.run_notice()
        self.assertEqual((len(r["gaps_to_deal_with"]), len(r["gaps_handled"])), (0, 1))

    def test_outage_still_running_is_reported(self):
        self.write([(0, 2, 12, True), (2, 7, None, True)])
        r = self.run_notice()
        self.assertEqual([g["kind"] for g in r["gaps_to_deal_with"]], ["navidrome"])


if __name__ == "__main__":
    unittest.main()
