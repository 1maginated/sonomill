r"""tests/test_plain_headings.py - no screen of the app puts words in capitals (owner, 24 Dec 2026), and the logo and icons take the
text's colour, so they show on light and dark.

    python -m unittest tests.test_plain_headings
"""
import json
import re
import shutil
import subprocess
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

    def test_groups_inside_a_page_stand_apart(self):
        # the owner couldn't tell that To check, Add and make and Tidy up are groups inside Library (24 Dec 2026)
        css = (ROOT / "dashboard/static/app/css/refined.css").read_text("utf-8")
        head = re.search(r"\.subnav \.grp \{([^}]*)\}", css).group(1)
        self.assertIn("border-top: 1px solid var(--line-strong)", head)
        self.assertRegex(css, r"\.subnav \.grp ~ a \{ margin-left: var\(--s3\)")
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        script = """
import { sectionItems } from '%s';
console.log(JSON.stringify(sectionItems([{ id: 'a', title: 'A' }, { id: 'b', title: 'B', group: 'G' }, { id: 'c', title: 'C', group: 'G' }], 'a', t => t.id)
  .map(x => x.sep ? '-' : x.header ? '# ' + x.header : (x.inset ? '  ' : '') + x.label)));
""" % (ROOT / "dashboard/static/app/js/ui/tabs.js").as_uri()
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ["A", "-", "# G", "  B", "  C"])


if __name__ == "__main__":
    unittest.main()
