r"""Get started offers Lidarr as a later step (roadmap 65, finding A2, 21 Dec 2026).
    python -m unittest tests.test_admin_setup_lidarr -v
"""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.settings import admin_setup as A  # noqa: E402


class LidarrStep(unittest.TestCase):
    def test_later_step_links_following(self):
        step = {s[0]: s for s in A.STEPS}["lidarr"]
        self.assertEqual(step[1], A.LATER)
        self.assertEqual(step[4], "library/follow")
        self.assertIn("Services and keys", step[3])

    def test_it_never_blocks_setup(self):
        out = {s["id"]: s for s in A.evaluate({}, {})}
        self.assertEqual(out["lidarr"]["status"], "later")
        out = {s["id"]: s for s in A.evaluate({}, {"skipped": ["lidarr"]})}
        self.assertEqual(out["lidarr"]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
