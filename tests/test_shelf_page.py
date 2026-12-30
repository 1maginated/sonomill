"""Songs, Artists and Albums on the listener page (sonoweb/static/shelf.js, roadmap 79, 30 Dec 2026): the parts of Library, more rows as the end
comes near, and the page of an artist or an album. The server's side is in tests/test_shelf.py.
    python -m unittest tests.test_shelf_page -v
"""
import json
import re
import shutil
import unittest
from pathlib import Path

from tests.test_library_page import run

ST = Path(__file__).resolve().parent.parent / "sonoweb" / "static"
read = lambda f: (ST / f).read_text(encoding="utf-8")

# A small stand-in for the page: elements that keep what is put in them, and a server that answers in pages
PAGE = r"""
class El {
  constructor() { this.dataset = {}; this.kids = []; this._h = ''; this.attrs = {}; }
  set innerHTML(v) { this._h = v; this.kids = []; if (/^<(ol|ul)/.test(v)) { const k = new El(); k._h = ''; this.kids = [k]; } } get innerHTML() { return this._h + this.kids.map((k) => k._h).join(''); }
  get firstChild() { return this._h || this.kids[0] || null; } get firstElementChild() { return this.kids[0]; }
  insertAdjacentHTML(_w, v) { if (/^<div class="sh(more|bad)/.test(v)) this.tail = v; else this._h += v; }
  querySelectorAll(s) { const m = this; return /shmore/.test(s) && this.tail ? [{ remove() { m.tail = ''; } }] : []; }
  querySelector(s) { return s === '#lBody' ? els.lBody : s === 'h1' ? null : new El(); }
  replaceChildren(k) { this.kids.forEach((x) => { x.parentNode = null; }); this.kids = [k]; k.parentNode = this; } addEventListener() {} closest() { return null; } focus() {} setAttribute() {}
}
const els = {}, el = (id) => (els[id] ||= new El()), calls = [], shown = []; el('lBody'); el('lCount');
ctx.document.createElement = () => new El(); ctx.document.getElementById = el; const clicks = []; ctx.document.addEventListener = (n, f) => { if (n === 'click') clicks.push(f); };
let answer = null; ctx.SonoMixes.call = async (p) => { calls.push(p); const d = answer(p); if (d instanceof Error) throw d; return d; };
ctx.show = (v, o) => shown.push([v, o.id]); ctx.goBack = () => shown.push('back');
vm.runInContext(read('shelf.js'), ctx); const S = ctx.SonoShelf, wait = () => new Promise((r) => setTimeout(r, 5));
const rows = (n, from = 0) => Array.from({ length: n }, (_x, i) => ({ id: 's' + (from + i), title: 'T' + (from + i), artist: 'A', album: 'Low <Tide>', added: '', people: [], duration: 60 }));
const press = async (o, has) => { clicks.forEach((f) => f({ target: { closest: () => ({ dataset: o, hasAttribute: (n) => n === has, closest: () => ({ dataset: o }) }) } })); await wait(); };
const part = async (p, back) => { S.part(p, back); S.mount(el('library')); await wait(); }, at = () => els.lBody.kids[0];
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Parts(unittest.TestCase):
    def go(self, js):
        return run(PAGE + "(async () => { " + js + "; out.calls = calls; out.shown = shown; console.log(JSON.stringify(out)); })();", last=True)

    def test_songs_come_in_pages_and_never_twice(self):
        o = self.go("""answer = (p) => { const f = +p.split('from=')[1]; return { total: 230, songs: f === 0 ? rows(100) : f === 100 ? rows(100, 99) : rows(30, 200) }; };
await part('songs'); out.count = els.lCount.textContent; out.more = !!at().tail; await press({ part: 'songs' }, 'data-shmore'); await press({ part: 'songs' }, 'data-shmore'); await press({ part: 'songs' }, 'data-shmore');
const ol = at().firstElementChild; out.ids = [...ol._h.matchAll(/data-song="(\\w+)"/g)].map((m) => m[1]); out.at = ol._h.match(/data-at="\\d+"/g).length; out.end = !!at().tail; out.list = [ol.songsOf.id, ol.songsOf.songs.length];""")
        self.assertEqual((o["count"], o["more"], o["end"]), ("230 songs", True, False))
        self.assertEqual(len(o["ids"]), len(set(o["ids"])))                                  # one song moved up a place in between
        self.assertEqual(o["calls"], ["/api/library/songs?sort=new&from=%d" % n for n in (0, 100, 200)])
        self.assertEqual(o["list"], ["library/songs", len(o["ids"])])                        # what a press on a song plays on with

    def test_a_press_in_songs_hands_over_the_rest_of_the_library(self):
        o = self.go("""answer = (p) => { const f = +/from=(\\d+)/.exec(p)[1]; return { total: 2150, songs: /all=1/.test(p) ? rows(Math.min(1000, 2150 - f), f) : rows(100, f) }; }; await part('songs');
const m = at().firstElementChild.songsOf, got = []; await m.rest((x) => got.push(x.length)); out.got = got; await m.rest(() => false);""")
        self.assertEqual(o["got"], [1000, 1000, 50])
        self.assertEqual(o["calls"][1:], ["/api/library/songs?sort=new&from=%d&all=1" % n for n in (100, 1100, 2100, 100)])      # no more once something else plays

    def test_a_heart_shows_on_the_pages_that_are_kept(self):
        o = self.go("""ctx.CSS = { escape: String }; answer = (p) => (/artist/.test(p) ? { id: 'a1', name: 'N', songs: rows(2), albums: [] } : { total: 1, songs: rows(1) }); await part('songs'); await S.load('artist', 'a1');
S.loved('s0', true); await S.load('artist', 'a1'); out.r = [at().firstElementChild.songsOf.songs[0].loved, /aria-pressed="true"/.test(els.artist._h), calls.length];""")
        self.assertEqual(o["r"], [True, True, 2])

    def test_the_order_is_kept_and_starts_the_part_anew(self):
        o = self.go("""answer = (p) => ({ total: 1, artists: [{ id: 'a1', name: '<i>Nova</i>', songs: 1, cover: null }] }); await part('artists'); S.sort('plays'); await wait(); out.html = at().firstElementChild._h; out.kept = store['sono.artists.lis']; out.now = S.order('artists');""")
        self.assertEqual(o["calls"], ["/api/library/artists?sort=name&from=0", "/api/library/artists?sort=plays&from=0"])
        self.assertEqual((o["kept"], o["now"]), ("plays", "plays"))
        self.assertIn('data-artist="a1"', o["html"]); self.assertIn("&lt;i&gt;Nova", o["html"]); self.assertIn("1 song<", o["html"])

    def test_a_part_stays_as_it_was_left(self):
        o = self.go("""answer = (p) => (/albums/.test(p) ? { total: 0, albums: [] } : { total: 1, songs: rows(1) }); await part('songs'); const a = at(); await part('albums'); out.empty = plain(at()._h); await part('songs', true); out.same = at() === a; await part('songs'); out.still = at() === a;""")
        self.assertEqual((o["same"], o["still"], len(o["calls"])), (True, True, 2))
        self.assertIn("No albums yet", o["empty"])

    def test_an_error_can_be_tried_again(self):
        o = self.go("""answer = () => new Error('Navidrome is <away>.'); await part('songs'); out.bad = at().tail; answer = () => ({ total: 1, songs: rows(1) }); await press({ part: 'songs' }, 'data-shmore'); out.good = [at().tail, /T0/.test(at().firstElementChild._h)];""")
        self.assertIn("Navidrome is &lt;away&gt;.", o["bad"]); self.assertIn("Try again", o["bad"])
        self.assertEqual(o["good"], ["", True])

    def test_the_middle_says_when_it_was_added_or_which_album(self):
        o = self.go("""const s = rows(1); s[0].added = new Date().toISOString(); out.a = plain(S._drawn('songs', s, 0, 'new')); out.b = plain(S._drawn('songs', s, 0, 'name'));""")
        self.assertIn("Added today", o["a"]); self.assertIn("Low &lt;Tide&gt;", o["b"])

    def test_presses_lead_to_the_pages(self):
        o = self.go("await press({ libpart: 'songs' }); await press({ libpart: '' }); await press({ artist: 'a1' }); await press({ album: 'b1' }); await press({}, 'data-shback')")
        self.assertEqual(o["shown"], [["library", "songs"], ["library", ""], ["artist", "a1"], ["album", "b1"], "back"])

    def test_the_page_of_an_artist_and_of_an_album(self):
        o = self.go("""answer = (p) => (/artist/.test(p) ? { id: 'a1', name: 'Nova <Q>', cover: 'c', songs: rows(28), albums: [{ id: 'b1', name: 'Low Tide', songs: 3, year: 2019 }] }
  : { id: 'b1', name: 'Low Tide', artist: 'Nova', artist_id: 'a1', year: 2019, songs: rows(3).map((s, i) => Object.assign(s, { track: i + 4 })) });
await S.load('artist', 'a1'); out.artist = els.artist._h; await S.load('album', 'b1'); out.album = plain(els.album._h); out.link = /data-artist="a1"/.test(els.album._h); out.gone = els.artist._h; await S.load('artist', 'a1');""")
        self.assertIn("Nova &lt;Q&gt;", o["artist"]); self.assertIn("Show all 28 songs", o["artist"]); self.assertEqual(o["artist"].count("data-song="), 8)
        self.assertIn("2019. 3 songs", o["artist"])
        self.assertRegex(o["album"], r"Low Tide .*Nova.* 2019\. 3 songs, 3 min\..* 4 T0 A")
        self.assertEqual((o["link"], o["gone"], len(o["calls"])), (True, "", 2))              # Back has it at once

    def test_the_menu_of_a_song_leads_to_its_artists_and_album(self):
        r = run(r"""const ol = {}, li = { dataset: { at: '0' }, closest: () => ol }; let menu = null; ctx.SonoMenu.rows = (_r, f) => { menu = f; }; ctx.document.getElementById = () => ({ addEventListener() {}, querySelector: () => null });
vm.runInContext(read('mixes.js'), ctx); const s = { id: 's1', title: 'T', artist: 'Nova, Guest', people: [{ id: 'a1', name: 'Nova' }, { id: 'a2', name: 'Guest' }], album: 'Low', album_id: 'b1' };
const names = (id, x = s) => { ol.songsOf = { id, name: 'x', kind: 'library', songs: [x] }; return menu(li).items.filter(Boolean).map((i) => i.label).slice(2); };
out.r = [names('library/songs'), names('artist/a1'), names('album/b1'), names('p1', { id: 's2', title: 'T', artist: 'Nova', people: [], album_id: null })];""")
        self.assertEqual(r["r"], [["Go to Nova", "Go to Guest", "Go to the album"], ["Go to Guest", "Go to the album"], ["Go to Nova", "Go to Guest"], ["Find more by Nova"]])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Head(unittest.TestCase):
    def test_library_shows_four_parts_and_the_order_of_the_open_one(self):
        r = run(r"""vm.runInContext(read('shelf.js'), ctx); const L = ctx.SonoLibrary, m = [{ id: 'a', name: 'Gym', kind: 'other', songs: 1 }, { id: 'b', name: 'B', kind: 'other', songs: 1 }]; out.lists = L.panel(m, []); ctx.SonoShelf.part('albums', true); out.albums = L.panel(m, []);""")
        said = lambda h: re.findall(r'data-libpart="(\w*)" aria-pressed="(\w+)"', h)
        self.assertEqual(said(r["lists"]), [("", "true"), ("songs", "false"), ("artists", "false"), ("albums", "false")])
        self.assertEqual(said(r["albums"])[3], ("albums", "true"))
        self.assertIn("Gym", r["lists"]); self.assertIn("2 lists", r["lists"]); self.assertNotIn("Gym", r["albums"])
        self.assertIn('id="hMixT">Albums</h2>', r["albums"]); self.assertIn("By artist", r["albums"]); self.assertNotIn("Mixes first", r["albums"])


class Files(unittest.TestCase):
    def test_no_inline_styles_and_no_colours(self):
        self.assertNotIn("style=", read("shelf.js"))
        css = read("style.css"); block = css[css.index("Library's four parts"):]
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(", block[:block.index(".round .shtile .cover { width: 52px; }")]))

    def test_it_comes_after_the_rows_and_before_the_page(self):
        html = read("index.html")
        order = [html.index("static/%s.js" % n) for n in ("library", "mixes", "shelf", "home")]
        self.assertEqual(order, sorted(order))


if __name__ == "__main__":
    unittest.main()
