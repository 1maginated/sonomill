"""Two small things the owner found on the Settings pages (9 and 10 Dec 2026). That every setting is reachable from plain navigation
is tested in test_settings_menu.py since the menu replaced the All settings index (24 Dec 2026, roadmap 78c).
"""
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "dashboard" / "static" / "app"


class CoverPageLinkTest(unittest.TestCase):
    def test_cover_page_links_to_cover_settings(self):
        covers = (APP / "js" / "pages" / "covers.js").read_text(encoding="utf-8")
        self.assertIn('href="#/settings/covers"', covers)


class IconTileCentringTest(unittest.TestCase):
    """The round .ico tiles centre their glyph with display:grid + place-items:center (blocks.css). A rule that
    switches a tile to flex without centring it pushes the glyph to the tile's left edge (owner, 10 Dec 2026:
    the All settings icons were off-centre)."""

    def test_no_ico_rule_breaks_centring(self):
        rule = re.compile(r"([^{}]*\.ico\b[^{}]*)\{([^}]*)\}")
        bad = []
        for css in sorted((APP / "css").glob("*.css")):
            for sel, body in rule.findall(css.read_text(encoding="utf-8")):
                m = re.search(r"display:\s*([\w-]+)", body)
                if m and "grid" not in m.group(1) and "justify-content" not in body:
                    bad.append(f"{css.name}: {sel.strip()} {{ display: {m.group(1)} }}")
        self.assertEqual(bad, [], "icon tiles must stay centred")


if __name__ == "__main__":
    unittest.main()
