r"""The classic dashboard (/legacy) and the To do tab are gone (14 Dec 2026, owner's decision).

Before: roadmap item 23 (13 Dec 2026) pointed the "Classic dashboard" link at Navidrome in the Admin tab. Now there is no
classic page at all, so no link, route or file may name it.
    python -m unittest tests.test_admin_classic_link -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from tests.repofiles import present  # noqa: E402  (live installs: only tracked files count)
JS = ROOT / "dashboard" / "static" / "app" / "js"
sys.path.insert(0, str(ROOT))


class ClassicPageGoneTest(unittest.TestCase):
    def test_no_file_and_no_route(self):
        self.assertFalse(present(ROOT / "dashboard" / "static" / "index.html"))
        self.assertNotIn('"/legacy"', (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8"))

    def test_no_link_in_the_app(self):
        hits = [p.relative_to(JS).as_posix() for p in JS.rglob("*.js")
                if "/legacy" in p.read_text(encoding="utf-8") or "classicLink" in p.read_text(encoding="utf-8")]
        self.assertEqual(hits, [])
        self.assertNotIn("/legacy", (ROOT / "dashboard" / "static" / "app" / "index.html").read_text(encoding="utf-8"))

    def test_no_classic_only_blocks(self):
        # blocks marked "legacy" were drawn only by the classic page
        # git_sync.py is removed whole by PR 147 (git sync); skipping it keeps this test right whichever merges first
        for p in (ROOT / "dashboard" / "panels").glob("*.py"):
            if p.name == "git_sync.py":
                continue
            self.assertNotIn('"legacy": True', p.read_text(encoding="utf-8"), p.name)


class ToDoGoneTest(unittest.TestCase):
    def test_tab_page_and_panel_are_gone(self):
        self.assertFalse((JS / "pages" / "todo.js").exists())
        self.assertFalse(present(ROOT / "dashboard" / "panels" / "next.py"))
        pages = (JS / "pages.js").read_text(encoding="utf-8")
        self.assertNotIn("title: 'To do'", pages)
        self.assertNotIn("#/overview/todo", pages)
        self.assertIn("todo: { '': ['overview', ''] }", pages)      # old #/todo links land on Home

    def test_admin_proxy_hides_no_tabs(self):
        src = (ROOT / "sonoweb" / "adminproxy.py").read_text(encoding="utf-8")
        self.assertIn('"hideTabs": {}', src)


if __name__ == "__main__":
    unittest.main()
