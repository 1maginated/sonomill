r"""Listeners > Sources shows the main and Gym rows' song counts (roadmap item 21; server check 21 Dec 2026: the panel sent
2341 and 919 but the row only said "read by the main playlist sync").
    python -m unittest tests.test_sources_main_counts -v
"""
import re, unittest
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "dashboard" / "static" / "app" / "js" / "pages" / "listeners.js"


class MainCounts(unittest.TestCase):
    def test_managed_row_has_its_own_songs_cell(self):
        js = JS.read_text(encoding="utf-8")
        row = re.search(r"\(s\.managed \? `(.*?)`\s*\n\s*: `", js, re.S).group(1)
        self.assertNotIn('colspan="2"', row)
        self.assertIn('data-h="Songs">${s.count != null ? num(s.count)', row)
        self.assertIn("when(s.accepted)", row)
        self.assertIn("read by the main playlist sync", row)        # still says who reads it when it never ran


if __name__ == "__main__":
    unittest.main()
