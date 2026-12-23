"""Design and marketing audit, quick wins (16 Dec 2026): the site and README changes stay in place."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "site" / "site.js").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
FEATURES = (ROOT / "docs" / "FEATURES.md").read_text(encoding="utf-8")


def _meta(name):
    m = re.search(r'<meta (?:name|property)="%s" content="([^"]+)">' % re.escape(name), HTML)
    return m and m.group(1)


class SiteQuickWins(unittest.TestCase):
    def test_ai_note_in_faq_and_footer(self):
        self.assertIn("<h3>How is Sonomill built?</h3>", HTML)
        footer = HTML[HTML.index("<footer>"):]
        self.assertIn("Claude", footer)

    def test_share_text_matches_the_page(self):
        self.assertEqual(_meta("twitter:description"), _meta("description"))

    def test_playlist_walkthrough_comes_after_the_features(self):
        self.assertLess(HTML.index('id="features"'), HTML.index('id="how"'))

    def test_switches_are_static_labels(self):
        sw = HTML[HTML.index('class="sw"'):HTML.index("</ul>", HTML.index('class="sw"'))]
        self.assertEqual(sw.count("<li"), 12)
        self.assertNotIn("<input", sw)
        self.assertNotIn('role="switch"', JS)

    def test_settings_map_folds_away(self):
        self.assertRegex(HTML, r'<details class="more">\s*<summary[^>]*>.*?</summary>\s*<div class="smap">')

    def test_promo_render_row_is_gone(self):
        self.assertNotIn("Promo video render", HTML)

    def test_leaning_headings_read_as_one_phrase(self):
        self.assertIn('sr.className = "sr"', JS)
        self.assertIn('w.setAttribute("aria-hidden", "true")', JS)

    def test_phone_menu_wraps_instead_of_scrolling(self):
        nav_rules = HTML[HTML.index("@media(max-width:940px)"):]
        nav_rules = nav_rules[:nav_rules.index("}\n\n")]
        self.assertNotIn("overflow-x:auto", nav_rules)
        self.assertIn("flex-wrap:wrap", nav_rules)


class ReadmeQuickWins(unittest.TestCase):
    def test_screenshots_open_the_readme(self):
        first = README.index("docs/media/sonomill-banner.webp")
        self.assertLess(first, README.index("## Quick start"))
        self.assertGreater(FEATURES.index("media/sonomill-hero.gif"), FEATURES.index("## What it does"))

    def test_diagram_starts_from_your_music(self):
        fits = FEATURES[FEATURES.index("## How it fits together"):]
        self.assertTrue(fits.split("```")[1].strip().startswith("Your music folder"))


if __name__ == "__main__":
    unittest.main()
