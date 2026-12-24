r"""Only one screen is called Access (roadmap 66, finding A5, 21 Dec 2026): Settings > "Access and devices" is now "About
this dashboard" at the same address. Listeners > Access went on 24 Dec (roadmap 78d): "Logins that may never sign in here" and
the other sign-in settings are in Settings > Sign-in and security, saved through the same Connections panel (which asks first and alerts the owner).
    python -m unittest tests.test_access_names -v
"""
import re, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "dashboard" / "static" / "app" / "js"
sys.path.insert(0, str(ROOT))


def read(rel):
    return (JS / rel).read_text(encoding="utf-8")


class Names(unittest.TestCase):
    def test_settings_tab_renamed_same_address(self):
        self.assertIn("{ id: 'access', title: 'About this dashboard',", read("pages.js"))
        for rel in ("pages.js", "app.js", "pages/settings.js"):
            code = "\n".join(l for l in read(rel).splitlines() if not l.lstrip().startswith("//"))
            self.assertNotIn("Access & devices", code, rel)
            self.assertNotIn("Access and devices", code, rel)
        self.assertIn("href: '#/settings/access'", read("app.js"))

    def test_blocked_logins_live_with_the_other_sign_in_settings(self):
        ex = read("pages/exposuresettings.js")
        self.assertNotIn("textRow(d, draft, 'listener_web.blocked_logins'", ex)
        self.assertIn('href="#/settings/security"', ex)
        sec = read("pages/securitysettings.js")
        self.assertIn("textRow(d, draft, 'listener_web.blocked_logins'", sec)
        self.assertIn("ask(URL_ACT('save')", sec)                  # same panel: confirm first, owner alert (admin_alert.GUARD)
        self.assertIn("/api/action/exposure/", read("pages/exposureform.js"))
        self.assertIn("needs_confirm", read("pages/listenershared.js"))

    def test_the_menu_says_where_it_is(self):
        sys.path.insert(0, str(ROOT))
        from sonomill.settings import catalogue, menu
        e = next(x for x in catalogue.entries() if x["key"] == "listener_web.blocked_logins")
        self.assertEqual((e["page"], e["tab"], menu.row_of(e)), ("settings", "security", "security"))

    def test_still_guarded(self):
        sys.path.insert(0, str(ROOT / "dashboard"))
        import admin_alert
        self.assertIn("listener_web.blocked_logins", admin_alert.GUARD)


if __name__ == "__main__":
    unittest.main()
