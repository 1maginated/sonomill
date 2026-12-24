"""The Library, System and Listeners menus are ordered by what people come for (24 Dec 2026, roadmap 86d and 86e).

Library had eleven tabs in one flat list. They now sit under three headings, Navidrome moved to System, and Cover review
and Requests show how many things wait. Every old address must still open the right page."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
APP = ROOT / "dashboard" / "static" / "app"
JS = APP / "js"
# every section address that worked before the move -> where it opens now
OLD = {"library/tagging": "library/tagging", "library/covers": "library/covers", "library/review": "library/review",
       "library/navidrome": "system/navidrome", "library/talk": "library/talk", "library/playlist": "library/playlist",
       "library/tags": "library/tags", "library/health": "library/health", "library/names": "library/names",
       "library/follow": "library/follow", "library/recognise": "library/recognise", "library/": "library/",
       "system/health": "system/health", "system/ask": "system/ask", "system/jobs": "system/jobs",
       "system/machines": "system/machines", "system/backups": "system/backups", "system/logs": "system/logs",
       "listeners/people": "listeners/people", "listeners/requests": "listeners/requests",
       "listeners/collections": "listeners/collections", "listeners/add": "listeners/add", "listeners/access": "settings/security",
       "navidrome/": "system/navidrome", "navidrome/listening": "listening/", "covers/": "library/covers"}


def node(script):
    out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Menus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = node("""
import { PAGES, resolve, shownAt, tabsFor } from %s;
import { tabsHtml, sectionItems } from %s;
const old = %s, opens = {};
for (const a of Object.keys(old)) { const [p, t] = a.split('/'); const r = resolve(p, t); opens[a] = r.page + '/' + r.tab; }
const lib = tabsFor('library'), ppl = tabsFor('listeners'), href = t => '#/x/' + t.id;
const waits = t => ({ review: 7, requests: 2 }[t.id] || 0);
console.log(JSON.stringify({ opens, tabs: Object.fromEntries(['library', 'system', 'listeners', 'settings'].map(p => [p, PAGES[p].tabs])),
  nav: shownAt({ id: 'navidrome', page: 'navidrome' }), button: tabsHtml(lib, 'covers', href, waits), quiet: tabsHtml(lib, 'covers', href),
  items: sectionItems(lib, 'covers', href, waits), row: tabsHtml(ppl, 'people', href, waits) }));
""" % (json.dumps((JS / "pages.js").as_uri()), json.dumps((JS / "ui" / "tabs.js").as_uri()), json.dumps(OLD)))

    def test_every_old_address_opens_the_right_page(self):
        self.assertEqual(self.r["opens"], OLD)
        for to in set(OLD.values()):
            page, tab = to.split("/")
            if tab:
                self.assertIn(tab, [t["id"] for t in self.r["tabs"][page]], to)

    def test_library_sits_under_three_headings(self):
        groups = {}
        for t in self.r["tabs"]["library"]:
            groups.setdefault(t.get("group", ""), []).append(t["title"])
        self.assertEqual(list(groups.items()), [
            ("", ["Overview"]), ("To check", ["Cover review", "File check", "Recognise", "Talk"]),
            ("Add and make", ["Following", "Playlist box", "Activity tags"]), ("Tidy up", ["Covers", "Tidy names"])])

    def test_system_and_listeners_order(self):
        self.assertEqual([t["title"] for t in self.r["tabs"]["system"]],
                         ["Health", "Machines", "Navidrome", "Jobs", "Backups", "Logs", "Ask"])
        self.assertEqual([t["title"] for t in self.r["tabs"]["listeners"]],
                         ["People", "Requests", "Add someone", "Collections"])
        self.assertEqual(self.r["nav"], {"href": "#/system/navidrome", "label": "System, Navidrome"})

    def test_a_phone_gets_one_button_with_every_section_behind_it(self):
        self.assertIn('class="btn secbtn"', self.r["button"])
        self.assertIn("Covers, open another section, 7 waiting", self.r["button"])
        self.assertNotIn('role="tab"', self.r["button"])
        self.assertNotIn("badge", self.r["quiet"])
        items = self.r["items"]
        self.assertEqual([i["header"] for i in items if "header" in i], ["To check", "Add and make", "Tidy up"])
        self.assertEqual([i["label"] for i in items if "label" in i], [t["title"] for t in self.r["tabs"]["library"]])
        self.assertEqual([i["label"] for i in items if i.get("current")], ["Covers"])
        self.assertEqual([i["small"] for i in items if i.get("label") == "Cover review"], ["7 waiting"])

    def test_requests_shows_its_count_in_the_row(self):
        self.assertIn('Requests<span class="badge">2</span>', self.r["row"])
        self.assertEqual(self.r["row"].count("badge"), 1)


class Wiring(unittest.TestCase):
    def test_system_draws_navidrome_and_library_does_not(self):
        self.assertIn("import { navidrome } from './navidrome.js';", (JS / "pages" / "system.js").read_text(encoding="utf-8"))
        self.assertRegex((JS / "pages" / "system.js").read_text(encoding="utf-8"), r"const views = \{[^}]*\bnavidrome\b")
        self.assertNotIn("function navidrome", (JS / "pages" / "library.js").read_text(encoding="utf-8"))

    def test_headings_look_like_the_other_sidebar_headings(self):
        self.assertIn('<div class="grp">${esc(t.group)}</div>', (JS / "app.js").read_text(encoding="utf-8"))

    def test_ask_box_links_to_the_new_address(self):
        import askbox
        self.assertEqual(askbox.HREF["navidrome"], "#/system/navidrome")

    def test_no_text_names_a_section_that_is_gone(self):
        for top in ("sonomill", "dashboard", "sonoweb"):
            for f in (ROOT / top).rglob("*"):
                if f.suffix in (".py", ".js", ".html"):
                    s = f.read_text(encoding="utf-8", errors="replace")
                    self.assertNotIn("Library > Tagging", s, f)
                    self.assertNotIn("Library > Navidrome", s, f)

    def test_the_new_styles_use_the_theme_only(self):
        css = (APP / "css" / "refined.css").read_text(encoding="utf-8")
        rules = [x for x in css.splitlines() if ".subnav .end" in x or ".secbtn" in x]
        self.assertGreaterEqual(len(rules), 2)
        for x in rules:
            self.assertNotRegex(x, r"#[0-9a-fA-F]{3,8}\b(?!:)|rgb|font-family")


class Counts(unittest.TestCase):
    def test_covers_waiting_for_a_look(self):
        from panels import cover_review_ai as P
        with tempfile.TemporaryDirectory() as d:
            from sonomill.covers import ai as A
            A.save_state(Path(d), {"a": {"status": "review"}, "b": {"status": "approved"}, "c": {"status": "review"}})
            with mock.patch.object(P, "_covers", return_value=Path(d)):
                self.assertEqual(P.feed(), {"metrics": {"covers_to_review": 2}})
        with mock.patch.object(P, "_covers", return_value=None):
            self.assertEqual(P.feed(), {})

    def test_requests_waiting_for_an_ok(self):
        from panels import song_requests as P
        with mock.patch.object(P, "get", return_value={"data": {"counts": {"waiting": 3}}, "alerts": [{"level": "info", "text": "x"}]}):
            f = P.feed()
        self.assertEqual(f["metrics"], {"requests_waiting": 3})
        self.assertEqual(f["alerts"][0]["tier"], "attention")
        with mock.patch.object(P, "get", return_value={"summary": "No requests yet."}):
            self.assertEqual(P.feed(), {"alerts": []})     # the listener page was never used: no count at all


if __name__ == "__main__":
    unittest.main()
