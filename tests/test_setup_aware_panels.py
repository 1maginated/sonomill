"""Admin > Listeners panels follow the install's own setup (10 Dec 2026, owner: "settings need to shift based on users' needs").

The Tailscale grant box and the checklist rows for Tailscale sharing and the fast song path only show when they apply to this
install; Listeners > Requests draws on the same frosted section cards as every other page.
"""
import importlib
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "dashboard"))
JS = REPO / "dashboard/static/app/js/pages"


def _L():
    if (REPO / "dashboard" / "common.py").exists():
        sys.modules.setdefault("common", importlib.import_module("common"))
    from panels import listeners as L
    return L


MINE = {"ip": "100.64.0.1", "mine": True}
THEIRS = {"ip": "100.64.0.9", "mine": False}
ROWS = [{"id": i, "level": "info", "name": i, "text": ""} for i in ("funnel", "direct", "failed", "tailscale", "sharing", "devices", "pool", "admins")]


class SetupView(unittest.TestCase):
    def test_no_tailscale_hides_grant_and_tailnet_rows(self):
        L = _L()
        s = L._setup([], {"on": False}, {"configured": False})
        self.assertFalse(s["tailscale"])
        self.assertFalse(s["grant"])
        ids = [r["id"] for r in L._for_setup(ROWS, s)]
        self.assertNotIn("tailscale", ids)
        self.assertNotIn("direct", ids)
        self.assertIn("sharing", ids)
        self.assertIn("admins", ids)

    def test_public_link_on_and_nobody_shared_in_hides_grant(self):
        L = _L()
        s = L._setup([MINE], {"on": True}, {"configured": True})
        self.assertTrue(s["tailscale"])
        self.assertFalse(s["grant"])
        ids = [r["id"] for r in L._for_setup(ROWS, s)]
        self.assertNotIn("tailscale", ids)
        self.assertIn("direct", ids)

    def test_grant_shows_when_guests_need_tailscale(self):
        L = _L()
        s = L._setup([MINE], {"on": False}, {"configured": False})
        self.assertTrue(s["grant"])
        self.assertIn("tailscale", [r["id"] for r in L._for_setup(ROWS, s)])

    def test_grant_shows_when_someone_is_already_shared_in(self):
        L = _L()
        s = L._setup([MINE, THEIRS], {"on": True}, {"configured": False})
        self.assertEqual(s["shared_in"], 1)
        self.assertTrue(s["grant"])

    def test_funnel_row_without_tailscale_does_not_say_guests_need_it(self):
        L = _L()
        row = L._funnel_row({"on": False, "extra": [], "url": None}, has_tailscale=False)
        self.assertNotIn("need Tailscale", row["text"])
        self.assertIn("need Tailscale", L._funnel_row({"on": False, "extra": [], "url": None}, has_tailscale=True)["text"])


class PageUsesSetup(unittest.TestCase):
    def test_security_screen_gates_grant_on_setup(self):
        js = (JS / "securitysettings.js").read_text(encoding="utf-8")
        self.assertIn("setup.grant", js)

    def test_requests_tab_uses_section_cards(self):
        js = (JS / "requests.js").read_text(encoding="utf-8")
        self.assertIn("section(", js)
        self.assertNotIn("class=\"rq-card", js)     # the old unfrosted card
        self.assertNotIn("var(--card", js)         # a token that never existed, so the fallback grey showed through

    def test_chart_axis_class_does_not_style_the_listeners_page(self):
        import re
        css = (REPO / "dashboard/static/app/css/blocks.css").read_text(encoding="utf-8")
        bare = [l for l in css.splitlines() if re.match(r"\s*\.lx\s*\{", l)]
        self.assertEqual(bare, [], "a bare .lx rule also hits <div class=\"sys-grid lx\"> on Listeners")


if __name__ == "__main__":
    unittest.main()
