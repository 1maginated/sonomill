"""The listener page's side list and where the cards went (roadmap 79, 30 Dec 2026).

Side list: the four places, every playlist and mix in the order picked in Library, folded or not. Library: three cards on top say what
waits; New songs to try, Where your music comes from, On the way and Describe a playlist are pages of their own under it.
    python -m unittest tests.test_side_list -v
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ST = Path(__file__).resolve().parents[1] / "sonoweb" / "static"
NODE = shutil.which("node")
read = lambda f: (ST / f).read_text(encoding="utf-8")

PAGE = r"""
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const kept = {}, els = {}, clicks = [], shown = [], menus = [], out = {};
const el = (id) => els[id] ||= { id, innerHTML: '', textContent: '', hidden: true, dataset: {}, attrs: {}, on: {}, scrollTop: 0, title: '',
  setAttribute(k, v) { this.attrs[k] = v; }, addEventListener(n, f) { this.on[n] = f; } };
const wide = { matches: process.env.WIDE === '1', addEventListener(_n, f) { this.f = f; } }, body = new Set();
const document = { documentElement: { dataset: {} }, body: { classList: { toggle: (c, on) => (on ? body.add(c) : body.delete(c)) } }, getElementById: el, querySelector: () => null, querySelectorAll: () => [],
  addEventListener: (n, f) => { if (n === 'click') clicks.push(f); } };
const window = { SonoMenu: { icon: (n) => `<svg ${n}>`, open: (_b, m) => menus.push(m) } };
const ctx = { window, document, console, matchMedia: () => wide, U: (p) => p.slice(1), ME: null, show: (v) => shown.push(v), CSS: { escape: String },
  localStorage: { getItem: (k) => kept[k] ?? null, setItem: (k, v) => { kept[k] = v; } } };
vm.createContext(ctx);
for (const f of ['library.js', 'shell.js']) vm.runInContext(readFileSync(process.env.ST + '/' + f, 'utf8'), ctx);
const S = window.SonoShell, L = window.SonoLibrary, press = () => clicks.forEach((f) => f({ target: { closest: (s) => (s === '[data-addmusic]' ? {} : null) } }));
"""
LISTS = [{"id": "d1", "name": "Daily - Radio", "kind": "daily", "songs": 40, "at": "2026-12-30T04:00:00Z"},
         {"id": "g", "name": "YouTube - Gym", "kind": "other", "songs": 100, "at": "2026-12-28T04:00:00Z"},
         {"id": "b1", "name": "[Box] Rainy <Sunday>", "kind": "box", "songs": 30, "at": "2026-12-29T04:00:00Z"}]
SOURCES = [{"id": "s1", "name": "Gym", "platform_name": "YouTube", "state": "ok", "songs": 100, "downloaded": 98}]


@unittest.skipUnless(NODE, "node is not installed")
class Side(unittest.TestCase):
    def run_js(self, js, wide=True):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "t.mjs"
            f.write_text(PAGE + "const D = " + json.dumps({"mixes": LISTS, "sources": SOURCES, "self_sources": True, "playlist_files": True}) + ";\n" + js
                         + "\nconsole.log(JSON.stringify(out));", encoding="utf-8")
            r = subprocess.run([NODE, str(f)], capture_output=True, text=True, encoding="utf-8", timeout=30, env=dict(os.environ, ST=str(ST), WIDE="1" if wide else ""))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_every_list_in_the_order_picked_in_library(self):
        o = self.run_js("S.lists(D); out.new = els.sideUl.innerHTML; kept['sono.lists.'] = 'name'; S.lists(D); out.name = els.sideUl.innerHTML;")
        ids = lambda h: re.findall(r'data-mix="(\w+)"', h)
        self.assertEqual((ids(o["new"]), ids(o["name"])), (["d1", "b1", "g"], ["d1", "b1", "g"]))
        self.assertIn("Rainy &lt;Sunday&gt;", o["new"])                    # its own name, without the mark, and never as HTML
        self.assertNotIn("[Box]", o["new"])
        self.assertEqual(o["new"].count('class="dot'), 1)
        self.assertIn('class="dot warn"', o["new"])                          # two of its songs are still on the way

    def test_waiting_empty_and_unavailable_say_so(self):
        o = self.run_js("for (const [k, m] of [['wait', { loading: true }], ['none', []], ['bad', { error: 'x' }]]) { S.lists({ mixes: m }); out[k] = els.sideUl.innerHTML; }")
        self.assertNotIn("unavailable", o["wait"])
        self.assertIn("after your first few days", o["none"])
        self.assertIn("unavailable", o["bad"])

    def test_a_wide_window_remembers_and_a_narrow_one_starts_folded(self):
        js = """const side = () => document.documentElement.dataset.side;
S.at(true, ''); out.r = [side()]; els.foldBtn.on.click(); out.r.push(side(), els.foldBtn.attrs['aria-expanded']); S.at(true, ''); out.r.push(side()); out.kept = { ...kept };"""
        o = self.run_js(js)
        self.assertEqual((o["r"], o["kept"]), (["open", "fold", "false", "fold"], {"sono.side": "fold"}))
        o = self.run_js(js, wide=False)
        self.assertEqual((o["r"], o["kept"]), (["fold", "open", "true", "open"], {}))      # and the choice there isn't kept for wide ones

    def test_only_with_somebody_signed_in(self):
        self.assertEqual(self.run_js("S.at(true, ''); out.r = [body.has('sided')]; S.at(false, ''); out.r.push(body.has('sided'));")["r"], [True, False])

    def test_the_number_on_library(self):
        o = self.run_js("S.count(1); out.one = els.libCount.innerHTML; S.count(140); out.many = els.libCount.innerHTML; S.count(0); out.none = els.libCount.hidden;"
                        "out.n = [L.toTry({ picks: [{}, { kept: true }, { hidden: true }, {}] }), L.toTry({ error: 'x' }), L.toTry(null)];")
        self.assertIn("new song to try", o["one"])
        self.assertTrue(o["many"].startswith("99+"))
        self.assertTrue(o["none"])
        self.assertEqual(o["n"], [2, 0, 0])

    def test_add_music_offers_only_what_this_server_has(self):
        o = self.run_js("S.lists(D); window.SonoBox = { on: true }; press(); S.lists({ mixes: [] }); window.SonoBox.on = false; press(); menus[1].items[0].run(); out.r = menus.map((m) => m.items.map((i) => i.label)); out.shown = shown;")
        self.assertEqual(o["r"], [["Find or request a song", "Add a playlist by its link", "Add playlists from a file", "Describe a playlist"], ["Find or request a song"]])
        self.assertEqual(o["shown"], ["find"])

    def test_the_three_cards_say_what_waits(self):
        o = self.run_js("""const t = (d) => (L.todo(d).match(/<b>.*?<\\/span>/g) || []).map((x) => x.replace(/<[^>]+>/g, '|'));
out.a = t({ way: 1, discovery: { on: true, picks: [{}, {}] }, sources: [{ state: 'ok' }, { state: 'bad' }] });
out.b = t({ way: 0, discovery: { on: true, picks: [] }, radar: { allowed: true, on: true, muted: ['Nova'], songs: [{ by: 'nova' }, { by: 'Juno' }] }, sources: [{ state: 'ok' }] });
out.c = t({ discovery: { on: false }, sources: { loading: true } });""")
        said = lambda rows: [r.split("|")[-2] for r in rows]
        self.assertEqual(said(o["a"]), ["1 song you asked for", "2 picks to keep or drop", "1 of 2 needs a look"])
        self.assertEqual(said(o["b"]), ["Nothing waiting", "1 song by artists you play", "1 playlist kept in step"])
        self.assertEqual(said(o["c"]), ["Songs you asked for", "Off. You can switch it on under You", "Loading..."])


class Wiring(unittest.TestCase):
    def test_every_page_has_its_section_its_address_and_its_tab(self):
        html, app = read("index.html"), read("app.js")
        views = re.search(r"const VIEWS = \[(.*?)\];", app).group(1)
        for v in re.findall(r'"(\w+)"', views):
            self.assertIn('<section id="%s"' % v, html)
        for v in ("coming", "tryout", "sources", "describe"):
            self.assertRegex(app, r"const UNDER = .*%s: \"library\"" % v)
            self.assertRegex(app, r"const PLACES = .*\"%s\"" % v)
            self.assertRegex(html, r'<section id="%s"[^>]*>\s*<div class="subtop rise"><button type="button" class="linkbtn backbtn" data-listback>' % v)
        self.assertIn('onway: "find"', app)                                  # old links still work

    def test_the_cards_are_where_the_plan_says(self):
        home = read("home.js")
        page = lambda a, z: home[home.index(a):home.index(z)]
        self.assertIn("tryout.innerHTML = discoveryCard(d.discovery) + radarCard(d.radar)", home)
        self.assertIn("src.innerHTML = sourcesCard(d.sources, d)", home)
        front = page("function homePage(", "function render(")
        self.assertNotIn("detailCards(", front)
        self.assertNotIn("weekCard(", front[front.index("if (plays())"):front.index("const mini")])      # with a player the week is on You
        self.assertIn("tryMini(d.discovery)", front)

    def test_buttons_of_other_parts_are_left_alone(self):
        """app.js has a data-go button without a page, and the queue's rows are data-jump (playerview.js)."""
        home = read("home.js")
        self.assertIn("if (b && b.dataset.go) show(b.dataset.go)", home)
        self.assertNotIn("data-jump", home)

    def test_drawn_without_inline_styles(self):
        for f in ("shell.js", "library.js", "home.js"):
            self.assertNotRegex(read(f), r'<[^>]* style="')
        self.assertIn("static/shell.css", read("index.html"))


if __name__ == "__main__":
    unittest.main()
