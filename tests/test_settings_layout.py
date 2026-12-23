"""Settings pages use the width of a wide screen, and one column below it (22 Dec 2026, roadmap 60).

The look itself is checked in a browser; these read the static files, so the rules can't quietly fall out again.
"""
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "dashboard" / "static" / "app"
PAGES = APP / "js" / "pages"


def read(p):
    return p.read_text(encoding="utf-8")


def rule(css, selector):
    m = re.search(r"(?:^|[}\s])" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    return m.group(1) if m else ""


class SettingsLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.redesign = read(APP / "css" / "redesign.css")

    def test_short_sections_share_a_row(self):
        for page, halves in (("workersettings", ("wk-now", "wk-pair")), ("updatesettings", ("up-now", "up-rules")),
                             ("storagesettings", ("st-guard", "st-backup")), ("modelsettings", ("md-pc", "md-set"))):
            src = read(PAGES / (page + ".js"))
            self.assertRegex(src, r'class="cs [^"]*sys-grid duo"', page)
            for sid in halves:
                line = next(x for x in src.splitlines() if f"section({{ id: '{sid}'" in x)
                self.assertNotIn("cls: 'full'", line, f"{page}: {sid} takes a whole row again")

    def test_two_columns_only_from_1024_px(self):
        base = rule(self.redesign, ".sys-grid.duo")
        self.assertIn("minmax(0, 1fr)", base)
        self.assertNotIn("repeat(2", base)
        wide = self.redesign.split("@media (min-width: 1024px) {", 1)[1]
        self.assertIn(".sys-grid.duo { grid-template-columns: repeat(2, minmax(0, 1fr)); }", wide)

    def test_schedule_times_are_not_clipped(self):
        # 8em cut "03:30 AM" short; a time box is as wide as the browser needs for its own clock format
        self.assertIn("width: auto", rule(self.redesign, '.sc-how input[type="time"]'))
        self.assertIn("width: auto", rule(self.redesign, ".sc-how select.inp"))

    def test_backticks_become_code(self):
        self.assertIn("export const codeText", read(APP / "js" / "util.js"))
        self.assertIn("codeText(d.sentence", read(PAGES / "startupsettings.js"))
        for x in ("codeText(r.get_hint", "codeText(r.what)"):
            self.assertIn(x, read(PAGES / "keys.js"))

    def test_calm_line_keeps_its_sentence_together(self):
        # .calm is a flex row, so a bare <b> in the sentence became a column of its own on a phone
        self.assertIn('<p class="calm"><span>Pick a route', read(PAGES / "exposuresettings.js"))


if __name__ == "__main__":
    unittest.main()
