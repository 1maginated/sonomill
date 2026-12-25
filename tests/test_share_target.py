"""The listener page as an app on Android, and in its Share menu (roadmap 84c, 25 Dec 2026).
    python -m unittest tests.test_share_target -v
"""
import json
import re
import shutil
import struct
import subprocess
import unittest
from pathlib import Path
from urllib.parse import urljoin

ST = Path(__file__).resolve().parents[1] / "sonoweb" / "static"
NODE = shutil.which("node")
PRE = """
const seen = {}, opened = [];
globalThis.location = { search: %s, pathname: "/sonomill/", hash: "#x" };
Object.defineProperty(globalThis, "navigator", { value: { userAgent: %s }, configurable: true });
globalThis.history = { replaceState: (a, b, u) => opened.push(u) };
const card = { hidden: true };
globalThis.window = { addEventListener: (n, f) => { seen[n] = f; } };
globalThis.document = { addEventListener: (n, f) => { seen[n] = f; }, querySelector: () => card };
"""


class Manifest(unittest.TestCase):
    def setUp(self):
        self.m = json.loads((ST / "app.webmanifest").read_text(encoding="utf-8"))

    def test_addresses_hold_under_any_publishing_path(self):
        for at in ("https://pc.example.ts.net/sonomill/", "https://music.example.org/"):
            me = urljoin(at, "static/app.webmanifest")
            for u in (self.m["start_url"], self.m["scope"], self.m["share_target"]["action"]):
                self.assertEqual(urljoin(me, u), at)

    def test_icons_are_there_in_the_sizes_it_says(self):
        for i in self.m["icons"]:
            data = (ST / i["src"]).read_bytes()
            self.assertEqual("%dx%d" % struct.unpack(">II", data[16:24]), i["sizes"])
        self.assertEqual({i["sizes"] for i in self.m["icons"] if i["purpose"] == "any"}, {"192x192", "512x512"})     # what Chrome asks for

    def test_the_page_names_it_and_reads_the_same_words(self):
        html, js = (ST / "index.html").read_text(encoding="utf-8"), (ST / "share.js").read_text(encoding="utf-8")
        self.assertIn('<link rel="manifest" href="static/app.webmanifest"', html)
        self.assertLess(html.index("static/share.js"), html.index("static/app.js"))
        p = self.m["share_target"]["params"]
        self.assertEqual(json.loads(re.search(r"PARAMS = (\[.*?\])", js).group(1)), [p["title"], p["text"], p["url"]])


@unittest.skipUnless(NODE, "node is not installed")
class Shared(unittest.TestCase):
    def js(self, body, search="", agent="Mozilla/5.0 (Linux; Android 16) Chrome/140"):
        code = PRE % (json.dumps(search), json.dumps(agent)) + (ST / "share.js").read_text(encoding="utf-8") + \
            "\nconst S = window.SonoShare; (async () => { console.log(JSON.stringify(await (async () => { %s })())); })();" % body
        r = subprocess.run([NODE, "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_the_words_for_the_box(self):
        yt, sz = "https://youtu.be/abc123DEF45", "https://www.shazam.com/track/1/x"
        for q, want in (({"share-text": yt, "share-title": "Watch this on YouTube"}, yt),
                        ({"share-url": yt}, yt), ({"share-text": yt, "share-url": yt}, yt),
                        ({"share-text": "Neon Harbor by Vela\n", "share-url": sz}, "Neon Harbor by Vela " + sz),
                        ({"share-title": "Neon Harbor"}, "Neon Harbor"), ({"share-text": "a" * 2000}, "a" * 500), ({"funnel": ""}, ""), ({}, "")):
            with self.subTest(q):
                self.assertEqual(self.js("return S.words('?' + new URLSearchParams(%s))" % json.dumps(q)), want)

    def test_it_is_given_once_and_leaves_the_address(self):
        got = self.js("return [S.take(), S.take(), opened]", "?funnel&share-title=T&share-text=https%3A%2F%2Fyoutu.be%2Fabc123DEF45")
        self.assertEqual(got, ["https://youtu.be/abc123DEF45", "", ["/sonomill/?funnel#x"]])
        self.assertEqual(self.js("return [S.take(), opened]", "?youtube"), ["", []])

    def test_install_shows_only_while_the_phone_offers_it(self):
        press = "const e = { asked: 0, stopped: 0, preventDefault() { this.stopped++; }, async prompt() { this.asked++; } };" \
                "const out = [card.hidden]; seen.beforeinstallprompt(e); out.push(card.hidden);" \
                "await seen.click({ target: { closest: s => s === '#appInstall' } }); return [...out, card.hidden, e.asked, e.stopped];"
        self.assertEqual(self.js(press), [True, False, True, 1, 1])
        self.assertEqual(self.js("return Object.keys(seen)", agent="Mozilla/5.0 (Windows NT 10.0) Chrome/140"), ["click"])     # a computer keeps its browser's own button


if __name__ == "__main__":
    unittest.main()
