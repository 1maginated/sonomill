r"""A heart is one thing everywhere on the listener page (roadmap 79l, sonoweb/static/love.js): run in node with a few stand-in buttons.
    python -m unittest tests.test_love -v
"""
import json
import pathlib
import re
import shutil
import subprocess
import unittest
from unittest import mock

from sonoweb import mydash, ndclient, stationweb

STATIC = pathlib.Path(__file__).resolve().parents[1] / "sonoweb" / "static"
NODE = shutil.which("node")
PAGE = r"""
class B {
  constructor(id, o = {}) { this.dataset = { love: id }; this.a = { "aria-pressed": "false" }; this.title = o.title || ""; this.words = o.words ? { textContent: "Love" } : null; this.cls = new Set(); if (o.say) this.a["data-say"] = "";
    this.classList = { toggle: (c, on) => (on ? this.cls.add(c) : this.cls.delete(c)) }; }
  setAttribute(n, v) { this.a[n] = v; } getAttribute(n) { return this.a[n]; } hasAttribute(n) { return n in this.a; } querySelector() { return this.words; } closest() { return this; }
}
let press = null; const ALL = []; globalThis.window = globalThis; globalThis.CSS = { escape: String };
globalThis.document = { querySelectorAll: (q) => ALL.filter((b) => q === `[data-love="${b.dataset.love}"]`), addEventListener: (n, f) => { if (n === "click") press = f; } };
const TOASTS = [], CALLS = [], SHELF = []; globalThis.toast = (m) => TOASTS.push(m); globalThis.SonoShelf = { loved: (id, on) => SHELF.push([id, on]) };
let answer = async (p, b) => ({ message: b.on ? "Added." : "Taken out." }); globalThis.api = (p, b) => { CALLS.push([p, b]); return answer(p, b); };
const wait = (ms = 5) => new Promise((r) => setTimeout(r, ms)), on = (b) => b.a["aria-pressed"] === "true", hit = (b) => press({ target: b });
"""


def run(steps):
    js = PAGE + (STATIC / "love.js").read_text(encoding="utf-8") + "\n(async () => { const out = {}; %s; process.stdout.write(JSON.stringify(out)); })().catch((e) => { console.error(e); process.exit(1); });" % steps
    r = subprocess.run([NODE, "-"], input=js, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class Hearts(unittest.TestCase):
    def test_every_heart_of_the_song_changes_at_once(self):
        o = run("""const bar = new B("s1", { title: "Love", say: true }), row = new B("s1"), home = new B("s1", { words: true }), other = new B("s2"); ALL.push(bar, row, home, other);
            const heard = []; SonoLove.on((id, yes) => heard.push([id, yes])); hit(bar); out.now = [bar, row, home, other].map(on); out.words = [bar.title, home.words.textContent]; out.given = bar.cls.has("given");
            await wait(); out.calls = CALLS; out.toasts = TOASTS; out.heard = heard; out.shelf = SHELF; hit(row); await wait(); out.back = [on(bar), bar.title, home.words.textContent, bar.cls.has("given")]; out.quiet = TOASTS.length""")
        self.assertEqual(o["now"], [True, True, True, False])
        self.assertEqual((o["words"], o["given"]), (["Loved", "Loved"], True))
        self.assertEqual(o["calls"][0], ["/api/home/love", {"id": "s1", "on": True}])
        self.assertEqual((o["heard"][0], o["shelf"][0]), (["s1", True], ["s1", True]))
        self.assertEqual(o["back"], [False, "Love", "Love", False])
        self.assertEqual((o["toasts"][0], o["quiet"]), ("Added.", 1))                # a row changes without a message

    def test_quick_presses_end_at_the_last_one(self):
        o = run("""const b = new B("s1"); ALL.push(b); answer = async () => { await wait(20); return {}; }; hit(b); hit(b); hit(b); await wait(5); out.one = CALLS.length; await wait(80);
            out.sent = CALLS.map((c) => c[1].on); out.on = on(b); CALLS.length = 0; hit(b); hit(b); await wait(80); out.again = CALLS.map((c) => c[1].on); out.still = on(b)""")
        self.assertEqual((o["one"], o["sent"], o["on"]), (1, [True], True))
        self.assertEqual((o["again"], o["still"]), ([False, True], True))

    def test_a_no_puts_the_hearts_back(self):
        o = run("""const b = new B("s1"); ALL.push(b); answer = async () => { throw new Error("The music server isn't answering."); }; hit(b); out.now = on(b); await wait(); out.then = on(b); out.toasts = TOASTS;
            answer = async () => ({}); hit(b); await wait(); out.later = [on(b), CALLS.length]""")
        self.assertEqual((o["now"], o["then"], o["later"]), (True, False, [True, 2]))
        self.assertIn("isn't answering", o["toasts"][0])

    def test_what_the_server_says_never_undoes_a_press(self):
        o = run("""const b = new B("s1"); ALL.push(b); let was = SonoLove.turn(); SonoLove.heard("s1", true, was); out.a = [on(b), b.cls.has("given"), CALLS.length];
            was = SonoLove.turn(); hit(b); SonoLove.heard("s1", true, was); out.b = on(b); out.is = [{ loved: false, starred: true }, { starred: true }, {}, null].map(SonoLove.is)""")
        self.assertEqual(o, {"a": [True, False, 0], "b": False, "is": [False, True, False, False]})


class OnlyLoveWearsAHeart(unittest.TestCase):
    """2 Jan 2027, the owner: "Loved and more like this are confusing, and why is loving a song hidden behind a menu?" """
    def read(self, name):
        return (STATIC / name).read_text(encoding="utf-8")

    def test_the_player_has_a_heart_in_the_bar_and_in_the_full_view(self):
        view = self.read("playerview.js")
        self.assertEqual(view.count("${HEART}"), 2)
        self.assertNotIn('["Love"', view)                                            # not in the menu behind the dots any more
        icons = dict(re.findall(r"^    (heart|more): '([^']+)'", view, re.M))
        self.assertNotIn("M12 20s", icons["more"])                                   # a heart's path
        self.assertIn("M12 20s", icons["heart"])

    def test_like_this_says_what_it_is_about(self):
        words = [w for f in ("playerview.js", "mixes.js", "home.js") for w in re.findall(r'(?:Play m|M|m)ore (?:\w+ )?like this|(?:Less|Fewer) (?:\w+ )?like this', self.read(f))]
        self.assertEqual(set(words), {"Play more like this", "More mixes like this", "Fewer mixes like this"})

    def test_rows_keep_their_heart_on_a_phone(self):
        css = self.read("style.css")
        self.assertIsNone(re.search(r"\.heart[^{}]*\{[^}]*display: none", css))

    def test_love_is_there_before_the_lists(self):
        html = self.read("index.html")
        self.assertLess(html.index("static/love.js"), html.index("static/mixes.js"))

    def test_the_movement_stops_with_calm_motion(self):
        css = self.read("style.css")
        for line in css.splitlines():
            if "animation: heart" in line:
                self.assertIn(":root:not([data-calm])", line)


class WhatTheServerSays(unittest.TestCase):
    USER = {"id": "1", "uid": "u7", "username": "lis"}

    def test_a_song_is_asked_as_the_listener(self):
        sub = mock.Mock()
        sub.return_value.call.return_value = {"song": {"id": "s1", "starred": "2027-01-01T00:00:00Z"}}
        with mock.patch.object(ndclient, "Subsonic", sub):
            self.assertEqual(stationweb.is_loved(self.USER, {"song": "s1"}, ValueError), {"loved": True})
            sub.return_value.call.return_value = {"song": {"id": "s1"}}
            self.assertEqual(stationweb.is_loved(self.USER, {"song": "s1"}, ValueError), {"loved": False})
            for bad in ("", "../x", None):
                with self.assertRaises(ValueError):
                    stationweb.is_loved(self.USER, {"song": bad}, ValueError)
            sub.return_value.call.side_effect = ndclient.NDError("gone", 70)
            with self.assertRaises(ValueError) as e:
                stationweb.is_loved(self.USER, {"song": "s1"}, ValueError)
            self.assertEqual(e.exception.args[0], 404)
        sub.assert_called_with(self.USER)

    def test_home_knows_whether_the_song_that_plays_has_a_heart(self):
        sub = mock.Mock()
        for star in (None, "2027-01-01T00:00:00Z"):
            sub.call.return_value = {"nowPlaying": {"entry": [dict({"id": "s9", "title": "Mine", "username": "lis"}, **({"starred": star} if star else {}))]}}
            self.assertEqual(mydash.now(self.USER, sub, browser=(None, None))["loved"], bool(star))


if __name__ == "__main__":
    unittest.main()
