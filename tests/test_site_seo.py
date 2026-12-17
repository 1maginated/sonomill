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


GUIDES = ("existing-library", "back-up-navidrome", "daily-mixes-navidrome", "navidrome-for-family", "synced-lyrics-navidrome", "genre-tags-navidrome", "youtube-playlist-to-navidrome", "yt-dlp-navidrome", "soundcloud-bandcamp-to-navidrome")


class GuidePages(unittest.TestCase):
    """Search landing pages under site/guides (10 Dec 2026): each one is unique, linked, in the sitemap and self-contained."""

    def pages(self):
        yield "guides/", (SITE / "guides" / "index.html").read_text(encoding="utf-8")
        for slug in GUIDES:
            yield f"guides/{slug}/", (SITE / "guides" / slug / "index.html").read_text(encoding="utf-8")

    def test_unique_titles_descriptions_and_canonicals(self):
        titles, descs = set(), set()
        for path, page in self.pages():
            title = re.search(r"<title>(.*?)</title>", page).group(1)
            desc = re.search(r'<meta name="description" content="([^"]+)"', page).group(1)
            self.assertLessEqual(len(title), 60, title)
            self.assertTrue(120 <= len(desc) <= 165, (path, len(desc)))
            self.assertIn(f'<link rel="canonical" href="https://1maginated.github.io/sonomill/{path}">', page)
            titles.add(title)
            descs.add(desc)
        self.assertEqual(len(titles), len(GUIDES) + 1)
        self.assertEqual(len(descs), len(GUIDES) + 1)

    def test_headings_images_and_structured_data(self):
        for path, page in self.pages():
            p = _Headings()
            p.feed(page)
            self.assertEqual(p.levels.count(1), 1, path)
            for a, b in zip(p.levels, p.levels[1:]):
                self.assertLessEqual(b - a, 1, f"{path}: h{a} to h{b}")
            for img in p.imgs:
                self.assertIn("alt", img)
            m = re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
            types = {n["@type"] for n in json.loads(m.group(1))["@graph"]}
            self.assertIn("BreadcrumbList", types)
            if path != "guides/":
                self.assertIn("TechArticle", types)

    def test_faq_schema_matches_visible_questions(self):
        page = (SITE / "guides" / "youtube-playlist-to-navidrome" / "index.html").read_text(encoding="utf-8")
        visible = re.findall(r'<h3 class="q">(.*?)</h3>', page)
        graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))["@graph"]
        faq = next(n for n in graph if n["@type"] == "FAQPage")
        self.assertEqual([q["name"] for q in faq["mainEntity"]], visible)

    def test_linked_from_home_and_listed_in_sitemap(self):
        sitemap = (SITE / "sitemap.xml").read_text(encoding="utf-8")
        for slug in GUIDES:
            self.assertIn(f'href="guides/{slug}/"', HTML)
            self.assertIn(f"https://1maginated.github.io/sonomill/guides/{slug}/</loc>", sitemap)

    def test_internal_links_resolve_and_nothing_loads_from_other_servers(self):
        for path, page in self.pages():
            here = SITE / path
            for ref in re.findall(r'(?:href|src)="([^"#]+)"', page):
                if ref.startswith(("http://", "https://")):
                    self.assertFalse(re.search(r'<(script|link|img)[^>]+(src|href)="https?://(?!1maginated)', page),
                                     f"{path} loads something from another server")
                    continue
                target = (here / ref).resolve()
                if ref.endswith("/"):
                    target = target / "index.html"
                self.assertTrue(target.exists(), f"{path}: broken link {ref}")
