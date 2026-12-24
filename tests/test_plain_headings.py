r"""tests/test_plain_headings.py - no screen of the app puts words in capitals (owner, 24 Dec 2026), and the logo and icons take the
text's colour, so they show on light and dark.

    python -m unittest tests.test_plain_headings
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCREENS = [p for d in ("dashboard/static", "sonoweb/static") for p in sorted((ROOT / d).rglob("*")) if p.suffix in (".css", ".html", ".js")]


class PlainHeadings(unittest.TestCase):
    def test_nothing_is_set_in_capitals(self):
        self.assertGreater(len(SCREENS), 40)
        bad = [str(p.relative_to(ROOT)) for p in SCREENS if re.search(r"text-transform:\s*uppercase|font-variant(-caps)?:\s*[\w-]*small-caps", p.read_text("utf-8"))]
        self.assertEqual(bad, [])

    def test_the_logo_takes_the_text_colour(self):
        js = (ROOT / "dashboard/static/app/js/app.js").read_text("utf-8")
        for name in ("MARK", "WORDMARK"):
            svg = re.search(r"const %s = '(.*?)';" % name, js).group(1)
            drawn = re.sub(r"<defs>.*?</defs>", "", svg)
            self.assertEqual(set(re.findall(r'(?:fill|stroke)="([^"]+)"', drawn)), {"currentColor"}, name)


if __name__ == "__main__":
    unittest.main()
