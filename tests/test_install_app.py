"""Sonomill on a home screen or a taskbar (roadmap 79f, 2 Jan 2027; sonoweb/static/install.js).
    python -m unittest tests.test_install_app -v
"""
import http.client
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urljoin

from sonoweb import listenweb
from tests.test_sonoweb import ServerTest as Server

ST = Path(__file__).resolve().parents[1] / "sonoweb" / "static"
NODE = shutil.which("node")
WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
ANDROID = "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Safari/605.1.15"
IN_AN_APP = IPHONE.replace(" Version/26.1", "").replace(" Safari/604.1", "")

PRE = r"""
const O = %s, seen = {}, store = {}, did = [];
globalThis.window = globalThis; globalThis.location = new URL(O.at || "https://pc.tail1.ts.net/sonomill/");
Object.defineProperty(globalThis, "navigator", { value: { userAgent: O.ua, maxTouchPoints: O.touch || 0, standalone: O.standalone }, configurable: true });
globalThis.matchMedia = (q) => ({ matches: !!O.app && /: standalone/.test(q) });
globalThis.localStorage = { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } };
globalThis.history = { state: null, replaceState: (a, b, u) => { did.push("address " + u); } };
const node = (buttons) => ({ hidden: true, innerHTML: "", href: "", classList: { toggle() {} }, replaceChildren() { this.innerHTML = ""; }, focus() {},
  querySelector(s) { return s === ".row" ? { children: { length: (this.innerHTML.split('class="row"')[1] || "").split("data-app").length - 1 } }
    : s === "[data-app=go]" && this.innerHTML.includes('"go"') ? (this.link = this.link || {}) : s === ".appsteps" && this.innerHTML.includes("appsteps") ? {} : null; } });
const you = node(), home = node(), title = node();
const box = { "#appCard": you, "#appOffer": home, "#homeHello": title };
globalThis.document = { querySelector: (s) => box[s] || null, querySelectorAll: () => [], addEventListener: (n, f) => { seen[n] = f; } };
globalThis.addEventListener = (n, f) => { seen[n] = f; };
globalThis.U = (p) => p; globalThis.toast = (m) => did.push("says " + m);
globalThis.fetch = async (u) => ({ json: async () => ({ at: O.lasting || null }) });
globalThis.SonoPlaying = { get: () => ({ on: !!O.plays }), press: (f) => did.push("station") };
let waiting = ""; globalThis.SonoShare = { put: (s) => { waiting = new URLSearchParams(s).get("share-text") || waiting; } };
globalThis.VIEW = O.view || "home"; globalThis.sharedSong = () => { if (!waiting) return false; did.push("find " + waiting); waiting = ""; return true; };
globalThis.placeOf = (h) => h; globalThis.openPlace = (p) => did.push("open " + p);
let launch = null; globalThis.launchQueue = { setConsumer: (f) => { launch = f; } };
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setImmediate(r)); };
const offer = () => { const e = { asked: 0, stopped: 0, preventDefault() { this.stopped++; }, async prompt() { this.asked++; } }; seen.beforeinstallprompt(e); return e; };
const press = async (what) => { await seen.click({ target: { closest: () => ({ dataset: { app: what } }) } }); await settle(); };
const words = (n) => (n.hidden ? null : n.innerHTML.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim());
"""


@unittest.skipUnless(NODE, "node is not installed")
class Cards(unittest.TestCase):
    def js(self, body, **o):
        code = PRE % json.dumps(o) + (ST / "install.js").read_text(encoding="utf-8") + \
            "\n(async () => { console.log(JSON.stringify(await (async () => { %s })())); process.exit(0); })();" % body
        r = subprocess.run([NODE, "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def test_a_computer_and_android_show_it_once_the_browser_offers_it(self):
        go = "SonoInstall.start(); await settle(); const none = [you.hidden, home.hidden]; const e = offer(); await settle(); const both = [words(you), words(home)];" \
             "await press('install'); return [none, both, e.asked, e.stopped, you.hidden, home.hidden];"
        none, (you, home), asked, stopped, *after = self.js(go, ua=WIN, plays=True)
        self.assertEqual((none, asked, stopped, after), ([True, True], 1, 1, [True, True]))
        self.assertIn("Sonomill on this computer", you); self.assertIn("play and skip keys", you); self.assertNotIn("Not now", you)
        self.assertIn("Not now", home)
        you = self.js(go, ua=ANDROID)[1][0]
        self.assertIn("Sonomill on this phone", you); self.assertIn("Share menu", you); self.assertNotIn("keyboard", you)

    def test_an_offer_before_the_sign_in_waits_for_it(self):
        self.assertEqual(self.js("offer(); await settle(); const a = you.hidden; SonoInstall.start(); await settle(); return [a, you.hidden];", ua=WIN), [True, False])

    def test_an_iphone_gets_the_three_presses(self):
        you, home = self.js("SonoInstall.start(); await settle(); return [words(you), words(home)];", ua=IPHONE, touch=5)
        self.assertIn("Sonomill on this iPhone", you); self.assertIn("Add to Home Screen", you)
        self.assertIn("Show me how", home); self.assertNotIn("three dots", home)                    # short, until it is asked for
        self.assertIn("this iPad", self.js("SonoInstall.start(); await settle(); return words(you);", ua=MAC, touch=5))      # an iPad says it is a Mac
        self.assertIn("Add to Dock", self.js("SonoInstall.start(); await settle(); return words(you);", ua=MAC))

    def test_no_card_where_it_cannot_be_done_or_is_done(self):
        for o in (dict(ua=WIN), dict(ua=IN_AN_APP, touch=5), dict(ua=IPHONE, touch=5, standalone=True), dict(ua=IPHONE, touch=5, app=True)):
            with self.subTest(o):
                self.assertEqual(self.js("SonoInstall.start(); await settle(); return [you.hidden, home.hidden];", **o), [True, True])

    def test_not_now_takes_the_one_on_home_away_for_good(self):
        self.assertEqual(self.js("SonoInstall.start(); await settle(); await press('away'); SonoInstall.draw(); return [you.hidden, home.hidden, did];", ua=IPHONE, touch=5),
                         [False, True, ["says You'll find it under You."]])

    def test_an_address_that_comes_and_goes_leads_to_the_lasting_one(self):
        usual = "https://pc.tail1.ts.net/sonomill/?funnel#/you"
        go = "SonoInstall.start(); await settle(); return [words(you), (you.link || {}).href || null];"
        words, href = self.js(go, ua=IPHONE, touch=5, at="https://pc.tail1.ts.net:12813/sonomill/", lasting=usual)
        self.assertEqual(href, usual); self.assertIn("Open the usual address", words); self.assertNotIn("Add to Home Screen .", words)
        self.assertIsNone(self.js(go, ua=IPHONE, touch=5, lasting=usual)[1])                         # it is there already

    def test_a_second_start_leaves_the_music_alone(self):
        go = "SonoInstall.start(); launch({ targetURL: location.href }); seen.load(); await new Promise((r) => setTimeout(r, 600)); did.length = 0;" \
             "const b = location.origin + '/sonomill/'; for (const u of ['#/find', '?play=station', '?share-text=abc', '']) launch({ targetURL: b + u }); return did;"
        self.assertEqual(self.js(go, ua=WIN, app=True), ["open #/find", "station", "find abc", "open "])
        self.assertEqual(self.js(go, ua=WIN, app=True, view="onb"), [])                             # a new listener finishes the first steps; the song waits

    def test_the_station_starts_by_itself_only_in_the_app(self):
        go = "SonoInstall.start(); return did;"
        at = "https://pc.tail1.ts.net/sonomill/?play=station"
        gone = "address https://pc.tail1.ts.net/sonomill/"
        self.assertEqual(self.js(go, ua=WIN, at=at, app=True), [gone, "station"])
        self.assertEqual(self.js(go, ua=WIN, at=at), [gone])                                        # any website could link to it


class Manifest(unittest.TestCase):
    def test_a_second_start_uses_the_open_window_and_the_shortcuts_stay_inside(self):
        m = json.loads((ST / "app.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual(m["launch_handler"]["client_mode"][0], "focus-existing")
        for at in ("https://pc.example.ts.net/sonomill/", "https://music.example.org/"):
            for s in m["shortcuts"]:
                self.assertTrue(urljoin(urljoin(at, "static/app.webmanifest"), s["url"]).startswith(at))
        self.assertIn('searchParams.get("play") === "station"', (ST / "install.js").read_text(encoding="utf-8"))

    def test_the_page_loads_it_early_and_has_both_places(self):
        html = (ST / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("static/install.js"), html.index("static/app.js"))
        self.assertTrue(re.search(r'id="home".*id="appOffer".*id="homeBody"', html, re.S))
        self.assertTrue(re.search(r'id="you".*id="appCard".*id="youBody"', html, re.S))


class Lasting(unittest.TestCase):
    def at(self, host, public="", page=None):
        with mock.patch.dict(listenweb._PAGE, v=page, t=9e12):
            return listenweb.lasting(SimpleNamespace(headers={"Host": host}), {"public_url": public})

    def test_the_address_to_install_from(self):
        page = "https://pc.tail1.ts.net/sonomill/"
        self.assertEqual(self.at("pc.tail1.ts.net:12813", page=page), page + "?funnel#/you")
        self.assertEqual(self.at("192.168.1.5:4541", "https://music.example.org"), "https://music.example.org/#/you")
        self.assertIsNone(self.at("192.168.1.5:4541", page=page))


class Served(Server):
    def test_only_for_someone_signed_in(self):
        self.assertEqual(self.call("GET", "/api/install")[0], 401)
        st, d, _ = self.call("GET", "/api/install", cookie=self.login()[0])
        self.assertEqual((st, d), (200, {"at": None}))

    def test_android_keeps_opening_shared_songs_the_way_it_did(self):
        for ua, there in ((WIN, True), (ANDROID, False), (IPHONE, True)):
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            c.request("GET", "/static/app.webmanifest", headers={"User-Agent": ua})
            m = json.loads(c.getresponse().read()); c.close()
            self.assertEqual("launch_handler" in m, there)
            self.assertIn("share_target", m)


# only these two: the rest of ServerTest runs in its own file
for _n in [n for n in dir(Server) if n.startswith("test_")]:
    setattr(Served, _n, None)
del Server


if __name__ == "__main__":
    unittest.main()
