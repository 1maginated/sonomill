"""The website's pictures come from the real pages with demo data, and its settings map is the menu (roadmap 78n, 25 Dec 2026).
    python -m unittest tests.test_website_pictures -v
"""
import html
import importlib.util
import json
import re
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from sonomill.settings import menu  # noqa: E402

spec = importlib.util.spec_from_file_location("site_demo", ROOT / "design-system/scripts/site-screens/demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


class SettingsMap(unittest.TestCase):
    def test_the_map_has_the_menus_groups_and_rows(self):
        page = (ROOT / "site/index.html").read_text(encoding="utf-8")
        part = page[page.index('<div class="smap">'):page.index("</details>", page.index('<div class="smap">'))]
        got = [(html.unescape(g), [html.unescape(r) for r in re.findall(r"<li><b>(.*?)</b>", body)])
               for g, body in re.findall(r"<h3>(.*?)</h3>(.*?)</ul>", part, re.S)]
        self.assertEqual(got, [(title, [label for _key, label, _icon in rows]) for title, rows in menu.GROUPS])
        self.assertIn("in %d rows." % len(menu.ROWS), page)


class DemoPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), demo.Demo)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as r:
            return r.headers.get_content_type(), r.read()

    def test_both_pages_and_their_files_are_the_real_ones(self):
        for page, script, real in (("/dash/", "/app/js/app.js", "dashboard/static/app/js/app.js"), ("/listen/", "/listen/static/home.js", "sonoweb/static/home.js")):
            kind, body = self.get(page)
            self.assertEqual(kind, "text/html")
            self.assertIn(b"sono.look", body)
            self.assertEqual(self.get(script), ("text/javascript", (ROOT / real).read_bytes()))

    def test_each_page_gets_its_own_answers(self):
        self.assertEqual(json.loads(self.get("/api/feed")[1])["health"]["state"], "ok")
        self.assertEqual(json.loads(self.get("/listen/api/home")[1])["name"], "Alex")

    def test_every_cover_in_the_demo_data_exists(self):
        names = re.findall(r'"cover": "([a-z0-9-]+)"', json.dumps([demo.HOME, demo.LISTENER["/api/search"]]))
        self.assertGreaterEqual(len(names), 8)
        for name in names:
            self.assertEqual(self.get("/listen/api/cover/" + name)[0], "image/webp")

    def test_nothing_outside_the_pages_is_served(self):
        for path in ("/listen/static/../server.py", "/app/%2e%2e/%2e%2e/server.py", "/listen/static/nope.js"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.get(path)
            self.assertEqual(e.exception.code, 404)
            e.exception.close()


if __name__ == "__main__":
    unittest.main()
