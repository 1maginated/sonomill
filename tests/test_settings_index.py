"""Every dashboard setting is reachable from plain navigation, not only from the command bar (9 Dec 2026).

The owner found Settings > Covers only by searching: on wide screens the tab row under the title steps aside for the
sidebar's sections, and Settings (drawn apart from the sidebar groups) had no sections. These checks read the static
files, so they run without a browser.
"""
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "dashboard" / "static" / "app"


def page_tabs(src):
    """page id -> list of tab ids, from the PAGES registry in pages.js"""
    body = src.split("export const PAGES = {", 1)[1].split("\n};", 1)[0]
    parts = re.split(r"^  (\w+): \{", body, flags=re.M)
    out = {}
    for pid, block in zip(parts[1::2], parts[2::2]):
        tabs = re.search(r"tabs: \[(.*?)\]", block, re.S)
        out[pid] = re.findall(r"id: '([\w-]+)'", tabs.group(1)) if tabs else []
    return out


class SettingsIndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = page_tabs((APP / "js" / "pages.js").read_text(encoding="utf-8"))
        src = (APP / "js" / "pages" / "settings.js").read_text(encoding="utf-8")
        idx = src.split("export const SETTINGS_INDEX = [", 1)[1].split("\n];", 1)[0]
        cls.entries = re.findall(r"page: '(\w+)', tab: '([\w-]+)'", idx)

    def test_all_settings_is_the_first_tab(self):
        self.assertEqual(self.pages["settings"][0], "all")

    def test_every_settings_tab_is_listed(self):
        listed = {t for p, t in self.entries if p == "settings"}
        for tab in self.pages["settings"][1:]:
            self.assertIn(tab, listed, f"Settings > {tab} is missing from All settings")

    def test_entries_point_at_real_tabs(self):
        for page, tab in self.entries:
            self.assertIn(page, self.pages, page)
            self.assertIn(tab, self.pages[page], f"{page}/{tab}")

    def test_settings_link_draws_its_sections(self):
        app = (APP / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="setnav"', app)
        self.assertIn("tabsFor('settings')", app)
        self.assertIn('aria-label="Settings sections"', app)

    def test_cover_page_links_to_cover_settings(self):
        covers = (APP / "js" / "pages" / "covers.js").read_text(encoding="utf-8")
        self.assertIn('href="#/settings/covers"', covers)


if __name__ == "__main__":
    unittest.main()
