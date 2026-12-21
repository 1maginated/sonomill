"""15 Dec 2026: Get started shows whether the second computer (the Worker) is connected, on its Later line. The state comes
from the laptop panel's own check (on, off, unreachable, none); nothing is shown when no Worker is set up or it can't be read."""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_admin_setup_page as page  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_setup_worker_test", ROOT / "dashboard" / "panels" / "setup.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


def worker(d):
    return next(s for s in d["steps"] if s["id"] == "worker")


class PanelTest(unittest.TestCase):
    def test_states_become_short_labels(self):
        for state, tone, label in (("on", "ok", "Connected"), ("off", "info", "Switched off"), ("unreachable", "warn", "Not reachable")):
            w = worker(P._with_worker(page.status(), state))
            self.assertEqual((w["tone"], w["badge"]), (tone, label))

    def test_no_worker_or_unknown_adds_nothing(self):
        for state in ("none", None, "weird"):
            self.assertNotIn("badge", worker(P._with_worker(page.status(), state)))

    def test_get_carries_the_state(self):
        with mock.patch.object(P, "_worker_state", return_value="unreachable"), \
                mock.patch.object(P, "_mod", return_value=mock.Mock(status=lambda: page.status())):
            self.assertEqual(worker(P.get()["data"])["badge"], "Not reachable")

    def test_a_broken_laptop_panel_reads_as_unknown(self):
        P._LAP["m"] = mock.Mock(feed=mock.Mock(side_effect=RuntimeError("x")))
        try:
            self.assertIsNone(P._worker_state())
        finally:
            P._LAP.clear()


@unittest.skipUnless(page.NODE, "node is not installed")
class PageTest(unittest.TestCase):
    def test_later_line_shows_the_state(self):
        d = P._with_worker(page.status(), "unreachable")
        out = page.run("out.html = m.guideHtml(%s);" % __import__("json").dumps(d))
        self.assertIn("Not reachable", out["html"])
        self.assertIn("pill warn", out["html"])
        plain = page.run("out.html = m.guideHtml(%s);" % __import__("json").dumps(page.status()))
        self.assertNotIn("sg-badge", plain["html"])


if __name__ == "__main__":
    unittest.main()
