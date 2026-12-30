r"""Library and a list's own page on the listener page (roadmap 79, 30 Dec 2026): the addresses of the pages, the lists and their order, a
list's songs and the menu. The server side is in tests/test_mix_tracklist.py.
    python -m unittest tests.test_library_page -v
"""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ST = Path(__file__).resolve().parent.parent / "sonoweb" / "static"
NODE = shutil.which("node")

HEAD = r"""
const fs = require('fs'), vm = require('vm'), out = {};
const read = (f) => fs.readFileSync(process.env.ST + '/' + f, 'utf8');
const plain = (html) => html.replace(/<svg.*?<\/svg>/gs, '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
const store = {};
const ctx = { console, Date, JSON, setTimeout, clearTimeout, URL, encodeURIComponent, innerWidth: 1200, innerHeight: 800, skel: () => 'bars', U: (p) => '/x' + p, ME: { user: { username: 'lis' } },
  localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } }, matchMedia: () => ({ matches: false }),
  document: { addEventListener() {}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] } };
ctx.window = ctx; vm.createContext(ctx);
for (const f of ['menu.js', 'library.js', 'mixes.js']) vm.runInContext(read(f), ctx);
"""


def run(body, last=False):
    """last: the steps wait for something and write `out` themselves."""
    r = subprocess.run([NODE, "-e", HEAD + body + ("" if last else "\nconsole.log(JSON.stringify(out));")], capture_output=True, text=True, encoding="utf-8", timeout=30,
                       env=dict(os.environ, ST=str(ST), LC_ALL="en_US.UTF-8", TZ="America/Port_of_Spain"))
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, "node is not installed")
class Places(unittest.TestCase):
    """app.js between places:start and places:end, with a browser history of its own."""
    def go(self, steps):
        return run(r"""
const js = read('app.js'), part = js.slice(js.indexOf('// places:start'), js.indexOf('// places:end'));
const hist = [{ state: null, url: '/sonomill/?funnel' }]; let at = 0, pop = null; const shown = [];
const location = { pathname: '/sonomill/', search: '?funnel', get hash() { const i = hist[at].url.indexOf('#'); return i < 0 ? '' : hist[at].url.slice(i); } };
const history = { get state() { return hist[at].state; }, pushState(s, _t, url) { hist.splice(++at); hist.push({ state: s, url }); }, replaceState(s, _t, url) { hist[at] = { state: s, url }; },
  back() { at--; pop({ state: hist[at].state }); }, scrollRestoration: 'auto' };
const box = { location, history, console, ALIAS: { mixes: 'library', me: 'you' }, UNDER: { list: 'library', sources: 'library' }, ME: { user: { listener: true } }, VIEW: '', AT: '', adminHidden: true,
  $: () => ({ hidden: box.adminHidden }), $$: () => [], addEventListener: (n, f) => { if (n === 'popstate') pop = f; } };
box.show = (view, o = {}) => { box.VIEW = view; box.AT = o.id || ''; if (!o.back) box.putPlace(view, box.AT); shown.push([view, box.AT, !!o.back]); };
box.window = box; vm.createContext(box); vm.runInContext(part, box);
out.r = """ + steps + r""";
out.shown = shown; out.urls = hist.map((h) => h.url); out.at = at;""")

    def test_addresses(self):
        r = self.go("['#/library', '#/mixes', '#/list/ab-1', '#/list', '#/list/a b', '#/list/../x', '#/onb', '#/settings/mail', '', '#x'].map((h) => box.placeOf(h))")["r"]
        self.assertEqual(r[:3], [{"view": "library", "id": ""}, {"view": "library", "id": ""}, {"view": "list", "id": "ab-1"}])
        self.assertEqual(r[3:], [None] * 7)

    def test_the_first_page_takes_the_address_and_the_next_ones_add_to_it(self):
        d = self.go("(box.show('home'), box.show('library'), box.show('list', { id: 'd1' }), box.show('list', { id: 'd1' }))")
        self.assertEqual(d["urls"], ["/sonomill/?funnel#/home", "/sonomill/?funnel#/library", "/sonomill/?funnel#/list/d1"])

    def test_back_goes_one_page_back(self):
        d = self.go("(box.show('home'), box.show('library'), box.show('list', { id: 'd1' }), history.back())")
        self.assertEqual(d["shown"][-1], ["library", "", True])
        self.assertEqual((d["at"], len(d["urls"])), (1, 3))

    def test_the_button_on_a_list_always_ends_in_library(self):
        same = self.go("(box.show('library'), box.show('list', { id: 'd1' }), box.goBack('library'))")
        self.assertEqual((same["shown"][-1], same["at"]), (["library", "", True], 0))
        home = self.go("(box.show('home'), box.show('list', { id: 'd1' }), box.goBack('library'))")
        self.assertEqual(home["shown"][-1], ["library", "", False])
        self.assertEqual(home["urls"], ["/sonomill/?funnel#/home", "/sonomill/?funnel#/library"])      # the list isn't left in between
        alone = self.go("(box.show('list', { id: 'd1' }), box.goBack('library'))")
        self.assertEqual(alone["shown"][-1][0], "library")

    def test_an_address_opens_only_what_the_account_has(self):
        d = self.go("(() => { const r = ['#/library', '#/list/d1', '#/find', '#/admin', '#/lookback', ''].map((h) => box.openPlace(box.placeOf(h))); box.ME.user.listener = false;"
                    " return r.concat(['#/library', '#/you'].map((h) => box.openPlace(box.placeOf(h)))); })()")
        self.assertEqual(d["r"], [True, True, True, False, False, False, False, True])


@unittest.skipUnless(NODE, "node is not installed")
class Lists(unittest.TestCase):
    LISTS = json.dumps([
        {"id": "r", "name": "New in your rotation", "kind": "rotation", "songs": 25, "at": "2026-12-28T08:00:00Z", "changed": "2026-12-28"},
        {"id": "d", "name": "Daily - Radio", "kind": "daily", "songs": 40, "at": "2026-12-30T08:00:00Z", "changed": "2026-12-30"},
        {"id": "q", "name": "Requested", "kind": "sonomill", "songs": 1, "at": "2026-12-29T08:00:00Z", "changed": "2026-12-29"},
        {"id": "g", "name": "YouTube - Gym", "kind": "other", "songs": 100, "at": "", "changed": ""},
        {"id": "a", "name": "<b>afro</b>", "kind": "other", "songs": 3, "at": "2026-12-01T08:00:00Z", "changed": "2026-12-01"}])

    def test_order(self):
        r = run("const L = window = ctx.window.SonoLibrary, x = %s; for (const h of ['new', 'name', 'mixes']) out[h] = L._sorted(x, h).map((p) => p.id).join('');" % self.LISTS)
        self.assertEqual(r, {"new": "dqrag", "name": "adrqg", "mixes": "rdqga"})

    def test_a_row_says_what_it_is_and_opens_the_list(self):
        r = run("out.html = ctx.SonoLibrary.panel(%s, [{ name: 'Gym', platform_name: 'YouTube', state: 'ok', songs: 103, downloaded: 100 }]); out.text = plain(out.html);" % self.LISTS)
        for words in ("Daily - Radio Mix, 40 songs", "Requested Your playlist, 1 song", "YouTube - Gym Your playlist, 100 songs YouTube, 3 on the way"):
            self.assertIn(words, r["text"])
        self.assertIn('data-mix="d" data-name="Daily - Radio"', r["html"])
        self.assertIn("&lt;b&gt;afro&lt;/b&gt;", r["html"])
        self.assertNotIn("<b>afro", r["html"])

    def test_source_words(self):
        r = run("const s = (o) => plain(ctx.SonoLibrary._stateOf(Object.assign({ platform_name: 'YouTube' }, o)));"
                "out.w = [s({ state: 'ok', songs: 5, downloaded: 5 }), s({ state: 'waiting' }), s({ state: 'bad' }), ctx.SonoLibrary._stateOf(null)];"
                "out.m = [['Gym', 'other'], ['YouTube - Gym', 'other'], ['Gym days', 'other'], ['Gym', 'daily']].map(([name, kind]) => !!ctx.SonoLibrary._sourceOf({ name, kind }, [{ name: 'gym' }]));")
        self.assertEqual(r["w"], ["YouTube, up to date", "YouTube, not read yet", "YouTube, needs a look", ""])
        self.assertEqual(r["m"], [True, True, False, False])

    def test_days_follow_the_listeners_own_clock(self):
        # 11 PM on the 29th in Trinidad is already the 30th in UTC
        r = run("const n = new Date('2026-12-30T16:00:00Z'), w = (t) => ctx.SonoLibrary.when(t, n);"
                "out.w = ['2026-12-30T08:00:00Z', '2026-12-30T03:00:00Z', '2026-12-26T12:00:00Z', '2026-12-20T12:00:00Z', '2026-12-12T12:00:00Z', '2026-11-02T12:00:00Z', '2025-11-02T12:00:00Z', '', null].map(w);")
        self.assertEqual(r["w"][:5], ["Today", "Yesterday", "4 days ago", "Last week", "2 weeks ago"])
        self.assertIn("Nov", r["w"][5]); self.assertNotIn("2026", r["w"][5]); self.assertIn("2025", r["w"][6])
        self.assertEqual(r["w"][7:], ["", ""])

    def test_a_described_playlist_goes_by_its_own_name(self):
        r = run("out.w = [['[Box] Rainy Sunday', 'box'], ['[box]', 'box'], ['[Box] mine', 'other']].map(([name, kind]) => ctx.SonoLibrary.nameOf({ name, kind }));"
                "out.html = ctx.SonoLibrary.panel([{ id: 'b', name: '[Box] Rainy Sunday', kind: 'box', songs: 3 }], []);")
        self.assertEqual(r["w"], ["Rainy Sunday", "[box]", "[Box] mine"])
        self.assertNotIn("[Box]", r["html"])

    def test_loading_empty_and_broken(self):
        r = run("out.r = [{ loading: true }, [], { error: 'Navidrome is <away>.' }].map((m) => ctx.SonoLibrary.panel(m, []));")
        self.assertIn("bars", r["r"][0]); self.assertIn("No playlists yet", r["r"][1]); self.assertIn("Navidrome is &lt;away&gt;.", r["r"][2])
        for html in r["r"]:
            self.assertIn('id="hMixes"', html)               # home.js puts the late answer in its place


@unittest.skipUnless(NODE, "node is not installed")
class AList(unittest.TestCase):
    def test_songs(self):
        r = run("const m = { kind: 'other', songs: [{ id: 's1', title: '<i>One</i>', artist: 'A & B', duration: 187, cover: 'c1', loved: true, played: null }, { id: 's2', title: 'Two', artist: '', duration: 0, loved: false }] };"
                "out.html = ctx.SonoMixes._songs(m); out.text = plain(out.html); out.empty = plain(ctx.SonoMixes._songs({ kind: 'daily', songs: [] }));")
        self.assertIn("&lt;i&gt;One&lt;/i&gt; A &amp; B 3:07", r["text"])
        self.assertEqual(r["html"].count("data-menu"), 2)
        self.assertEqual(re.findall(r'class="heart" aria-pressed="(\w+)"', r["html"]), ["true", "false"])
        self.assertIn('src="/x/api/cover/c1"', r["html"])
        self.assertIn("fills again", r["empty"])

    def test_the_last_play(self):
        r = run("const n = new Date('2026-12-30T16:00:00Z'); out.w = ['2026-12-30T12:00:00Z', '2026-12-26T12:00:00Z', '2026-10-05T12:00:00Z', '2024-10-05T12:00:00Z', null].map((t) => ctx.SonoMixes._lastPlayed(t, n));")
        self.assertEqual(r["w"], ["Played today", "Played 4 days ago", "Not since October", "Not since October 2024", ""])

    def test_the_line_under_the_name(self):
        r = run("const s = (n, d) => Array.from({ length: n }, () => ({ duration: d }));"
                "out.w = [{ kind: 'daily', name: 'Daily - Radio', songs: s(40, 219) }, { kind: 'other', name: 'Gym', songs: s(1, 200) }, { kind: 'box', name: '[box] x', songs: [] }].map(ctx.SonoMixes._about);")
        self.assertEqual(r["w"], ["A mix by Sonomill. 40 songs, 2 h 26 min. New songs every morning.", "Your playlist. 1 song, 3 min.", "Your playlist. 0 songs."])

    def test_a_very_long_list_says_how_much_of_it_is_here(self):
        r = run("const m = (total) => ({ kind: 'other', name: 'Everything', total, songs: Array.from({ length: 2000 }, () => ({ duration: 200 })) }); out.w = [m(5000), m(2000)].map(ctx.SonoMixes._about);")
        self.assertEqual(r["w"], ["Your playlist. The first 2,000 songs of 5,000.", "Your playlist. 2,000 songs, 111 h 7 min."])

    def test_a_sign_in_that_is_over_shows_the_form(self):
        r = run("(async () => { ctx.fetch = async () => ({ ok: false, status: 401, json: async () => ({ error: 'Please sign in.' }) }); out.shown = []; ctx.show = (v) => out.shown.push(v);"
                "try { await ctx.SonoMixes._call('/api/playlists/tracks?id=d1'); } catch (e) { out.said = e.message; } console.log(JSON.stringify(out)); })();", last=True)
        self.assertEqual(r, {"shown": ["login"], "said": "Please sign in."})


class Files(unittest.TestCase):
    def test_every_page_has_its_place(self):
        html, app = ((ST / f).read_text(encoding="utf-8") for f in ("index.html", "app.js"))
        for view in re.search(r"const VIEWS = \[(.+?)\]", app)[1].replace('"', "").split(", "):
            self.assertIn('id="%s"' % view, html)
        for tab in re.findall(r'data-view="(\w+)"', html):
            self.assertIn('"%s"' % tab, re.search(r"const VIEWS = .+", app)[0])
        self.assertNotIn("mixDlg", html)

    def test_scripts_are_loaded_in_order(self):
        html = (ST / "index.html").read_text(encoding="utf-8")
        order = [html.index("static/%s.js" % n) for n in ("app", "sheets", "addto", "menu", "library", "mixes", "home")]
        self.assertEqual(order, sorted(order))

    def test_the_styles_have_no_colour_of_their_own_and_nothing_is_inline(self):
        css = (ST / "style.css").read_text(encoding="utf-8")
        block = css[css.index("/* 30 Dec 2026 (roadmap 79): Library's lists"):]
        block = block[:block.index("/* ", 10 + block.index("max-width: 767px"))]
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(", block))
        for f in ("menu.js", "library.js", "mixes.js"):
            self.assertNotIn("style=", (ST / f).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
