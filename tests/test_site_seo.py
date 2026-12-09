"""Findability checks for the GitHub Pages site (roadmap G3b)."""
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
HTML = (SITE / "index.html").read_text(encoding="utf-8")


class _Headings(HTMLParser):
    def __init__(self):
        super().__init__()
        self.levels, self.summaries, self._in_summary_h3, self.imgs = [], [], False, []
        self._in_summary = False

    def handle_starttag(self, tag, attrs):
        if re.fullmatch(r"h[1-6]", tag):
            self.levels.append(int(tag[1]))
            self._in_summary_h3 = self._in_summary and tag == "h3"
            if self._in_summary_h3:
                self.summaries.append("")
        if tag == "summary":
            self._in_summary = True
        if tag == "img":
            self.imgs.append(dict(attrs))

    def handle_endtag(self, tag):
        if tag == "summary":
            self._in_summary = False
        if tag == "h3":
            self._in_summary_h3 = False

    def handle_data(self, data):
        if self._in_summary_h3:
            self.summaries[-1] += data


def _jsonld():
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', HTML, re.S)
    return json.loads(m.group(1))


class SiteSeo(unittest.TestCase):
    def setUp(self):
        self.p = _Headings()
        self.p.feed(HTML)

    def test_title_and_description(self):
        title = re.search(r"<title>(.*?)</title>", HTML).group(1)
        desc = re.search(r'<meta name="description" content="([^"]+)"', HTML).group(1)
        self.assertLessEqual(len(title), 65)
        self.assertIn("Navidrome", title)
        self.assertTrue(120 <= len(desc) <= 165, len(desc))

    def test_one_h1_and_no_skipped_levels(self):
        self.assertEqual(self.p.levels.count(1), 1)
        for a, b in zip(self.p.levels, self.p.levels[1:]):
            self.assertLessEqual(b - a, 1, f"heading jumps from h{a} to h{b}")

    def test_every_image_has_alt(self):
        for img in self.p.imgs:
            self.assertIn("alt", img, img.get("src"))

    def test_structured_data(self):
        graph = {n["@type"]: n for n in _jsonld()["@graph"]}
        app = graph["SoftwareApplication"]
        for key in ("name", "description", "applicationCategory", "operatingSystem", "offers", "softwareVersion"):
            self.assertTrue(app.get(key), key)
        init = (SITE.parent / "sonomill" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn(f'"{app["softwareVersion"]}"', init, "softwareVersion should match sonomill.__version__")
        asked = [q["name"] for q in graph["FAQPage"]["mainEntity"]]
        self.assertEqual(asked, [s.strip() for s in self.p.summaries], "FAQ schema must match the visible questions")

    def test_crawl_files(self):
        self.assertIn("Sitemap: https://1maginated.github.io/sonomill/sitemap.xml", (SITE / "robots.txt").read_text())
        self.assertTrue((SITE / "llms.txt").read_text(encoding="utf-8").startswith("# Sonomill"))
        self.assertIn('name="robots" content="noindex"', (SITE / "404.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
