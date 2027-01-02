r"""Home opens at once whatever is slow (roadmap 69, 22 Dec 2026).

Measured with a made-up library of 2,700 songs: asking the disk about each song on its own (twice) took 9.6 s where one look
costs 1 ms, and Navidrome's two calls in a row held the whole page. Now a folder is listed once, the first answer waits at
most FIRST_ANSWER_S for a slow part, and the page asks for the late ones and draws only their cards again.
    python -m unittest tests.test_home_first_answer -v
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from sonomill.fetch import sources  # noqa: E402
from sonomill.core import users  # noqa: E402
from sonomill.listening import listenstats, ytlistens  # noqa: E402
from sonoweb import mydash  # noqa: E402

NODE = shutil.which("node")
USER = {"uid": "u7", "id": "nd-7", "username": "lis", "name": "Lis"}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)


class OnDisk(Tmp):
    def setUp(self):
        super().setUp()
        self.a, self.b, self.trial = self.dir / "a", self.dir / "b", self.dir / "trial"
        for d in (self.a, self.b, self.trial):
            d.mkdir()
        for p in (mock.patch.object(sources, "STORES", (self.a, self.b)), mock.patch.object(users, "all", return_value=[{"uid": "u7"}]),
                  mock.patch.object(users, "trial_dir", return_value=self.trial)):
            p.start()
            self.addCleanup(p.stop)
        sources._NAMES.clear()
        self.addCleanup(sources._NAMES.clear)

    def put(self, folder, vid, age=100):
        (folder / (vid + ".mp3")).touch()
        os.utime(folder, (time.time() - age,) * 2)

    def test_the_same_count_as_one_song_at_a_time(self):
        ids = ["song%07d" % i for i in range(6)]
        self.put(self.a, ids[0]); self.put(self.b, ids[1]); self.put(self.trial, ids[2]); self.put(self.a, ids[2])
        (self.a / (ids[3] + ".mp3.part")).touch()
        self.assertEqual(sources.count_on_disk(ids + ids[:1]), 3)
        self.assertEqual(sum(1 for v in ids if sources._on_disk(v)), 3)
        self.assertEqual(sources.count_on_disk([]), 0)

    def test_a_folder_is_listed_once_until_it_changes(self):
        self.put(self.a, "song0000001")
        os.utime(self.b, (time.time() - 100,) * 2); os.utime(self.trial, (time.time() - 100,) * 2)
        with mock.patch.object(sources.os, "scandir", side_effect=os.scandir) as sd:
            for _ in range(3):
                self.assertEqual(sources.count_on_disk(["song0000001", "song0000002"]), 1)
            self.assertEqual(sd.call_count, 3)                              # one look per folder, not per song or load
            self.put(self.a, "song0000002", age=50)                         # a download arrived
            self.assertEqual(sources.count_on_disk(["song0000001", "song0000002"]), 2)

    def test_a_folder_that_just_changed_is_listed_again(self):
        self.put(self.a, "song0000001", age=0)
        self.assertEqual(sources.count_on_disk(["song0000001", "song0000002"]), 1)
        stamp = os.stat(self.a).st_mtime_ns
        (self.a / "song0000002.mp3").touch()
        os.utime(self.a, ns=(stamp, stamp))                                 # the same clock tick
        self.assertEqual(sources.count_on_disk(["song0000001", "song0000002"]), 2)

    def test_a_missing_folder_counts_as_empty(self):
        shutil.rmtree(self.b)
        self.put(self.a, "song0000001")
        self.assertEqual(sources.count_on_disk(["song0000001"]), 1)

    def test_pages_ask_for_the_whole_list(self):
        one = mock.Mock(side_effect=AssertionError("asked about one song"))
        self.assertEqual(listenstats.on_disk(types.SimpleNamespace(count_on_disk=len, _on_disk=one), ["a", "b"]), 2)
        self.assertIsNone(listenstats.on_disk(types.SimpleNamespace(count_on_disk=mock.Mock(side_effect=OSError)), ["a"]))


class Listens(Tmp):
    def test_the_newest_listen_is_read_once_until_the_file_changes(self):
        f = self.dir / "listens.jsonl"
        row = lambda t, at: json.dumps({"title": t, "listened_at": at, "user": "u7"}) + "\n"
        f.write_text(row("Old", 5) + row("New", 9) + row("Mid", 7), encoding="utf-8")
        with mock.patch.object(ytlistens, "read_listens", side_effect=lambda p, uid: ytlistens_read(p, uid)) as rl:
            self.assertEqual(ytlistens.newest_listen("u7", f)["title"], "New")
            self.assertEqual(ytlistens.newest_listen("u7", f)["title"], "New")
            self.assertEqual(rl.call_count, 1)
            f.write_text(f.read_text(encoding="utf-8") + row("Newest", 12), encoding="utf-8")
            self.assertEqual(ytlistens.newest_listen("u7", f)["title"], "Newest")
        self.assertIsNone(ytlistens.newest_listen("u8", f))                 # nobody else's
        self.assertIsNone(ytlistens.newest_listen("u7", self.dir / "none.jsonl"))


ytlistens_read = ytlistens.read_listens


class FirstAnswer(unittest.TestCase):
    """mixes hangs until it is let go; everything else is quick."""

    def setUp(self):
        self.go, self.calls = threading.Event(), []
        self.answer = [{"name": "Daily Mix 1"}]
        self.clear(); self.addCleanup(self.clear); self.addCleanup(self.go.set)

        def slow(user, sub):
            self.calls.append(user["uid"])
            self.go.wait(10)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
        for name, fn in {"mixes": slow, "now": lambda u, s: {"playing": False}, "numbers": lambda u: {"plays_7d": 3}, "sources": lambda u: []}.items():
            p = mock.patch.object(mydash, name, side_effect=fn)
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def clear():
        mydash._HOME["runs"].clear(); mydash._HOME["kept"].clear()

    def first(self, user=USER, wait=0.05):
        t = {}
        out = mydash.overview(user, mock.Mock(), timing=t, wait=wait)
        self.assertLess(t["total"], 3000)
        return out

    def test_a_slow_part_is_named_and_fetched_after(self):
        out = self.first()
        self.assertEqual((out["late"], out["mixes"]), (["mixes"], {"loading": True}))
        self.assertEqual(out["numbers"], {"plays_7d": 3})
        threading.Timer(0.1, self.go.set).start()
        self.assertEqual(mydash.late(USER, mock.Mock(), ["mixes"]), {"mixes": self.answer})
        self.assertEqual(self.calls, ["u7"])                                # the second question joined the first read

    def test_refreshing_does_not_stack_up_reads(self):
        for _ in range(5):
            self.first()
        self.assertEqual(self.calls, ["u7"])

    def test_the_last_good_copy_shows_meanwhile(self):
        self.go.set()
        self.assertNotIn("late", self.first(wait=5))
        self.go.clear()
        out = self.first()
        self.assertEqual((out["late"], out["mixes"]), (["mixes"], self.answer))

    def test_only_your_own_copy(self):
        self.go.set(); self.first(wait=5); self.go.clear()
        self.assertEqual(self.first(dict(USER, uid="u8", id="nd-8"))["mixes"], {"loading": True})
        self.assertEqual(self.first(dict(USER, id="nd-other"))["mixes"], {"loading": True})

    def test_an_error_is_answered_but_never_kept(self):
        self.answer = OSError("down")
        self.first()
        self.go.set()
        self.assertIn("OSError", mydash.late(USER, mock.Mock(), ["mixes"])["mixes"]["error"])
        self.assertNotIn(("u7", "nd-7", "mixes"), mydash._HOME["kept"])

    def test_a_change_drops_the_copies(self):
        self.go.set(); self.first(wait=5); self.go.clear()
        self.first()                                                        # a read from before the change still runs
        mydash._fresh()
        self.assertEqual(mydash._HOME["kept"], {})
        self.go.set(); time.sleep(0.2)
        self.assertNotIn(("u7", "nd-7", "mixes"), mydash._HOME["kept"])       # and it isn't kept when it ends

    def test_an_old_now_playing_is_not_shown(self):
        mydash._HOME["kept"][("u7", "nd-7", "now")] = (time.time() - 600, {"playing": True, "title": "Old"})
        with mock.patch.object(mydash, "now", side_effect=lambda u, s: self.go.wait(10)):
            self.assertEqual(self.first()["now"], {"loading": True})

    def test_without_a_limit_it_waits_for_everything(self):
        self.go.set()
        self.assertNotIn("late", mydash.overview(USER, mock.Mock()))


PAGE = r"""
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const swapped = {}, calls = [], out = {};
const el = (html = '') => ({ html, innerHTML: html, textContent: '', dataset: {}, hidden: false, style: {}, classList: { remove() {}, add() {} },
  setAttribute() {}, addEventListener() {}, append() {}, querySelector: () => null, querySelectorAll: () => [] });
const by = { '#homeBody': el(), '#libraryBody': el(), '#youBody': el(), '#homeHello': el(), '#app': el(), '#srcBody': el() };
for (const s of ['.nowcard', '.weekcard', '.shelfwrap', '#hMixes']) by[s] = Object.assign(el(), { replaceWith(n) { swapped[s] = n.html; } });
const document = { documentElement: { hasAttribute: () => true }, body: { append() {} }, addEventListener() {}, getElementById: () => null,
  querySelector: s => by[s] || null, querySelectorAll: () => [],
  createElement: t => t === 'template' ? { content: {}, set innerHTML(v) { this.content.firstElementChild = el(v); } } : el() };
const answers = JSON.parse(process.env.ANSWERS);
const window = { addEventListener() {} };
window.SonoLibrary = { panel: (m) => `<section>${JSON.stringify(m)}</section>`, wire() {} };
const ctx = { window, document, console, performance, matchMedia: () => ({ matches: true }), Date, JSON,
  skel: n => '<div class="skel">bars</div>', requestAnimationFrame() {},
  fetch: async u => { calls.push(u); const d = answers[u]; return { ok: !!d, json: async () => d || { error: 'No answer.' } }; } };
vm.runInNewContext(readFileSync(process.env.PAGE, 'utf8'), ctx);
await window.loadHome('home');
out.first = by['#homeBody'].innerHTML;
for (let i = 0; i < 100; i++) await Promise.resolve();
await new Promise(r => setTimeout(r, 20));
console.log(JSON.stringify({ ...out, swapped, calls, src: by['#srcBody'].innerHTML }));
"""


@unittest.skipUnless(NODE, "node is not installed")
class Page(Tmp):
    def load(self, answers):
        f = self.dir / "t.mjs"
        f.write_text(PAGE, encoding="utf-8")
        r = subprocess.run([NODE, str(f)], capture_output=True, text=True, encoding="utf-8", timeout=30,
                           env=dict(os.environ, ANSWERS=json.dumps(answers), PAGE=str(ROOT / "sonoweb" / "static" / "home.js")))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def home(self, **more):
        return dict({"enabled": True, "name": "Lis", "now": {"playing": False}, "mixes": [], "numbers": {"plays_7d": 1}, "stats": {}, "taste": {},
                     "discovery": {}, "sources": [], "prefs": {"video_asked": True}, "platforms": [], "self_sources": True}, **more)

    def test_late_cards_are_drawn_on_their_own(self):
        d = self.home(now={"loading": True}, sources={"loading": True}, late=["now", "sources"])
        r = self.load({"/api/home": d, "/api/home?late=now": {"now": {"playing": True, "title": "Tide", "artist": "Nova"}},
                       "/api/home?late=sources": {"sources": [{"id": "p2", "name": "Gym", "platform_name": "YouTube", "state": "ok", "text": "Last read just now."}]}})
        self.assertIn("skel", r["first"])
        self.assertNotIn("Unavailable", r["first"].split("On the way")[0])
        self.assertEqual(sorted(r["swapped"]), ["#hMixes", ".nowcard"])     # Library's lists say how each source is doing; the rest is left alone
        self.assertIn("Tide", r["swapped"][".nowcard"])
        self.assertIn("Gym", r["src"])

    def test_a_right_copy_is_not_drawn_twice_and_a_failure_says_so(self):
        mixes = [{"id": "m1", "name": "Daily Mix 1", "kind": "daily", "songs": 30}]
        d = self.home(mixes=mixes, now={"loading": True}, late=["mixes", "now"])
        r = self.load({"/api/home": d, "/api/home?late=mixes": {"mixes": mixes}})
        self.assertEqual(list(r["swapped"]), [".nowcard"])
        self.assertIn("No answer.", r["swapped"][".nowcard"])

    def test_nothing_late_asks_once(self):
        r = self.load({"/api/home": self.home()})
        self.assertEqual([c for c in r["calls"] if "home" in c], ["/api/home"])


BOOT = r"""
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const src = readFileSync(process.env.PAGE, 'utf8'), kept = {}, calls = [];
const go = src.slice(src.indexOf('async function goDirect()'), src.indexOf('function onbPreview()'));
const box = m => ({ getItem: k => m[k] ?? null, setItem: (k, v) => { m[k] = v; } });
const ctx = { URL, location: { hostname: 'pc.tail1.ts.net', host: 'pc.tail1.ts.net:12813', search: '', hash: '', replace() {} }, sessionStorage: box({}), localStorage: box(kept), U: p => p,
  AbortController, setTimeout, clearTimeout, Date, String, console, matchMedia: () => ({ matches: !!process.env.APP }),
  fetch: async u => { calls.push(u); if (u === '/api/route') return { json: async () => ({ direct: process.env.DIRECT || null }) }; throw new Error('no way through'); } };
vm.runInNewContext(go + '\nglobalThis.go = goDirect;', ctx);
const r = [await ctx.go(), await ctx.go()];
if (process.env.LATER) { kept['sono.nodirect'] = String(Date.now() - 700000); r.push(await ctx.go()); }
console.log(JSON.stringify({ r, calls }));
"""


@unittest.skipUnless(NODE, "node is not installed")
class Direct(Tmp):
    def go(self, **env):
        f = self.dir / "b.mjs"
        f.write_text(BOOT, encoding="utf-8")
        r = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30,
                           env=dict(os.environ, PAGE=str(ROOT / "sonoweb" / "static" / "app.js"), **env))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_a_path_that_does_not_answer_is_tried_once_in_ten_minutes(self):
        d = "https://pc.example:8443/"
        self.assertEqual(self.go(DIRECT=d), {"r": [False, False], "calls": ["/api/route", d + "api/ping"]})
        self.assertEqual(len(self.go(DIRECT=d, LATER="1")["calls"]), 4)

    def test_the_direct_page_does_not_move_to_itself(self):
        """2 Jan 2027: it did, by reading the code, and a page that replaces itself with its own address loads for ever."""
        self.assertEqual(self.go(DIRECT="https://pc.tail1.ts.net:12813/sonomill/")["calls"], ["/api/route", "/api/route"])

    def test_no_direct_path_is_not_remembered(self):
        self.assertEqual(self.go()["calls"], ["/api/route", "/api/route"])

    def test_the_installed_app_stays_at_its_own_address(self):
        """84c: another address would open outside the app, with the browser's bar over it."""
        self.assertEqual(self.go(DIRECT="https://pc.example:8443/", APP="1"), {"r": [False, False], "calls": []})


if __name__ == "__main__":
    unittest.main()
