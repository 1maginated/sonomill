r"""Roadmap 65b (22 Dec 2026): preview the onboarding. The admin's Get started and a listener's first sign-in can be walked
through with made-up data; nothing is read from the install, saved or sent. The walks run the real page code in node with a
small fake page (skipped where node is not installed)."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "dashboard" / "panels"))

from sonomill.settings import admin_setup as A  # noqa: E402
import test_admin_setup_page as page  # noqa: E402

STATIC = ROOT / "sonoweb" / "static"
LINK = ROOT / "dashboard" / "static" / "app" / "js" / "ui" / "previewlink.js"


class AdminPreview(unittest.TestCase):
    def setUp(self):
        for name in ("facts", "write_state", "read_state"):          # the preview may touch none of these
            p = mock.patch.object(A, name, side_effect=AssertionError(name + " used by the preview"))
            p.start()
            self.addCleanup(p.stop)

    def test_starts_as_a_new_install(self):
        d = A.preview()
        self.assertTrue(d["preview"])
        self.assertEqual((d["summary"]["required_done"], d["summary"]["next"]["id"]), (1, "me"))

    def test_every_step_can_be_pressed_through(self):
        done, st = [], {}
        for sid, kind, *_rest in A.STEPS:
            if kind != A.LATER:
                done, st = A.preview_step(done, st, "finish", sid)
        for do in ("kept_password", "alert_seen"):
            done, st = A.preview_step(done, st, do)
        d = A.preview(done, st)
        self.assertTrue(d["summary"]["done"])
        self.assertEqual([s["id"] for s in d["steps"] if s["status"] not in ("done", "later")], [])

    def test_skip_follows_the_real_rules(self):
        done, st = A.preview_step([], {}, "skip", "phone")
        self.assertEqual(next(s for s in A.preview(done, st)["steps"] if s["id"] == "phone")["status"], "skipped")
        for do, step in (("skip", "me"), ("finish", "nope"), ("finish", "worker")):
            with self.assertRaises(ValueError):
                A.preview_step(done, st, do, step)

    def test_the_panel_action(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("panel_setup_pv", ROOT / "dashboard" / "panels" / "setup.py")
        p = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(p)
        code, d = p.act("preview", {"done": ["me", 7, "x"], "state": {"hidden": 1}, "do": "finish", "step": "playlist"}, None)
        self.assertEqual((code, d["done"], d["sample_state"]), (200, ["me", "playlist"], {}))
        self.assertEqual(d["summary"]["required_done"], 3)
        self.assertEqual(p.act("preview", {"do": "skip", "step": "me"}, None)[0], 400)
        self.assertEqual(p.act("preview", None, None)[0], 200)


@unittest.skipUnless(page.NODE, "node is not installed")
class AdminPage(unittest.TestCase):
    def html(self, d):
        return page.run("out.h = m.guideHtml(%s);" % json.dumps(d))["h"]

    def test_the_real_guide_offers_both_previews(self):
        h = self.html(dict(page.status(), listener_page={"enabled": True, "host": "0.0.0.0", "port": 4541, "public_url": ""}))
        self.assertIn('data-preview="open"', h)
        self.assertIn(":4541/?preview=welcome", h)
        self.assertNotIn("sg-preview", h)

    def test_the_preview_says_so_and_can_be_closed(self):
        h = self.html(A.preview())
        self.assertLess(h.index("sg-preview"), h.index("Needed"))
        self.assertIn('data-preview="close"', h)
        self.assertNotIn('data-do="hide"', h)

    def test_a_walk_calls_only_the_preview_address(self):
        steps = r"""
const calls = [];
const li = id => ({ id: 'sg-' + id });
let click, submit;
const body = { innerHTML: '', contains: () => true, querySelector: () => null, querySelectorAll: () => [] };
const root = { innerHTML: '', querySelector: () => body, scrollIntoView() {},
  addEventListener(k, f) { if (k === 'click') click = f; else submit = f; }, removeEventListener() {} };
globalThis.fetch = async (u, o) => { const b = o && o.body ? JSON.parse(o.body) : null; calls.push([String(u), b]);
  const d = String(u).includes('/panel/') ? { data: REAL } : Object.assign({}, SAMPLE, { done: ['me'], sample_state: {} });
  return { ok: true, status: 200, headers: { get: () => 'application/json' }, json: async () => d, text: async () => JSON.stringify(d) }; };
globalThis.sessionStorage = globalThis.localStorage;
const tick = () => new Promise(r => setTimeout(r, 5));
const target = found => ({ closest: s => found[s] || null });
m.mount(root); await tick();
const at = () => /class="sg-preview"/.test(body.innerHTML);
out.real = at(); calls.length = 0;
click({ target: target({ '[data-preview]': { dataset: { preview: 'open' } } }) }); await tick();
out.open = at();
let prevented = 0;
submit({ target: target({ 'form[data-me]': {} }), preventDefault() { prevented++; } }); await tick();
const btn = { dataset: { runJob: 'backup' }, type: 'button', closest: () => li('backups'), hasAttribute: () => false };
click({ target: target({ button: btn }) }); await tick();
const a = { closest: () => li('alerts') };
click({ target: target({ 'a[data-guide-open]': a }), preventDefault() { prevented++; } }); await tick();
out.prevented = prevented; out.calls = calls.slice();
click({ target: target({ '[data-preview]': { dataset: { preview: 'close' } } }) }); await tick();
out.closed = at();
""".replace("REAL", json.dumps(page.status())).replace("SAMPLE", json.dumps(A.preview(["me"])))
        r = page.run(steps)
        self.assertEqual((r["real"], r["open"], r["closed"], r["prevented"]), (False, True, False, 2))
        self.assertEqual({u.split("?")[0].split("/api/")[-1] for u, _b in r["calls"]}, {"action/setup/preview"})
        self.assertEqual([(b["do"], b.get("step")) for _u, b in r["calls"]],
                         [("", None), ("finish", "me"), ("finish", "backups"), ("finish", "alerts")])


@unittest.skipUnless(page.NODE, "node is not installed")
class ListenerLink(unittest.TestCase):
    def test_where_the_link_goes(self):
        def url(host, here, public="", admin=None, enabled=True, **more):
            pg = dict({"enabled": enabled, "host": host, "port": 4541, "public_url": public}, **more)
            js = "const l = await import(%s); out.u = l.previewUrl(%s, {hostname: %s}, %s);" % (
                json.dumps(LINK.as_uri()), json.dumps(pg), json.dumps(here), json.dumps(admin))
            return page.run(js)["u"]
        q = "?preview=welcome"
        self.assertEqual(url("127.0.0.1", "localhost"), "http://localhost:4541/" + q)
        self.assertEqual(url("0.0.0.0", "192.168.1.9"), "http://192.168.1.9:4541/" + q)
        self.assertEqual(url("127.0.0.1", "192.168.1.9", "https://m.example.com/sonomill"), "https://m.example.com/sonomill/" + q)
        self.assertEqual(url("127.0.0.1", "192.168.1.9"), "")
        self.assertEqual(url("127.0.0.1", "x", admin={"home": "/sonomill/"}), "/sonomill/" + q)
        self.assertEqual(url("127.0.0.1", "localhost", enabled=False), "")
        self.assertEqual(url("127.0.0.1", "localhost", player=True), "http://localhost:4541/" + q + "&player")
        self.assertEqual(url("127.0.0.1", "x", admin={"home": "/sonomill/"}, player=False), "/sonomill/" + q)


WALK = r"""
const fs = require('fs'), vm = require('vm');
const app = fs.readFileSync(process.argv[2], 'utf8'), pv = fs.readFileSync(process.argv[3], 'utf8');
const cut = (a, b) => app.slice(app.indexOf(a), app.indexOf(b));
const els = {}; let nav = [], fetched = 0, shown = [];
const uses = [1, 0].map(n => ({ dataset: { use: String(n) } }));
const el = s => els[s] || (els[s] = { innerHTML: '', style: {}, dataset: {}, pause() {}, play() { throw new Error('played'); }, prepend() {}, append() {},
  setAttribute() {}, closest: () => el('li') });
const ctx = { console, setTimeout: f => 0, clearTimeout() {}, encodeURIComponent, URLSearchParams,
  $: s => (s === '#onbNav' ? { set innerHTML(v) { nav = []; }, append: b => nav.push(b) } : el(s)), $$: s => (s === '#onbBody .use' ? uses : []),
  document: { createElement: () => ({ style: {}, setAttribute() {}, append() {} }) }, fetch: () => { fetched++; throw new Error('fetched'); },
  esc: s => String(s), U: p => p, toast() {}, sharedSong: () => false, ALIAS: {}, VIEW: '', BASE: '/', location: { replace() {}, search: process.argv[4] || '' } };
ctx.window = ctx; ctx.close = () => { ctx.closed = true; };
vm.createContext(ctx);
vm.runInContext(`let ME = null;
${cut('async function api(', '// 11 Dec 2026: toast(')}
function show(view) { if (window.SonoPreview && view !== "onb") return window.SonoPreview.end(); }
${cut('const ONB = {', '// ------------------------------------------------------------------------------------------- search')}
${pv}`, ctx);
const tick = () => new Promise(r => setTimeout(r, 2));
const press = async label => { const b = nav.find(x => x.textContent === label); if (!b) throw new Error(label + ' not in ' + nav.map(x => x.textContent)); b.onclick(); await tick(); };
const h = () => (/<h1>(.*?)<\/h1>/.exec(el('#onbBody').innerHTML) || [])[1];
(async () => {
  const seen = [], out = {};
  ctx.SonoPreview.start(); await tick(); seen.push(h());
  if (process.argv[4]) {      // the player's question comes first, Back leads to it again, and it is asked once
    const pressed = () => el('#onbBody').innerHTML.match(/aria-pressed="(true|false)"/g);
    out.before = pressed(); out.nav = nav.map(x => x.textContent); await uses[0].onclick(); await tick(); seen.push(h()); await press('Back'); out.back = [h(), pressed()];
    await uses[1].onclick(); await tick(); await press('Skip setup'); await press('Start again'); seen.push(h());
    console.log(JSON.stringify(Object.assign(out, { seen, fetched }))); return;
  }
  await press('Next'); seen.push(h()); await press('Next'); seen.push(h()); await press('Next'); seen.push(h());
  for (let i = 0; i < 3; i++) { el('#keepBtn').onclick(); await tick(); }
  seen.push(h()); await press('Search for songs'); seen.push(h());
  await press('Start again'); seen.push(h()); await press('Skip setup'); seen.push(h());
  await press('Close preview');
  console.log(JSON.stringify({ seen, fetched, closed: !!ctx.closed }));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(page.NODE, "node is not installed")
class ListenerPreview(unittest.TestCase):
    def walk(self, *search):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "walk.cjs"
            f.write_text(WALK, encoding="utf-8")
            r = subprocess.run([page.NODE, str(f), str(STATIC / "app.js"), str(STATIC / "preview.js"), *search], capture_output=True,
                               text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_where_the_player_is_on_the_first_question_is_about_this_page(self):
        d = self.walk("?preview=welcome&player")
        ask = "How do you want to use this page?"
        self.assertEqual(d["seen"], [ask, "What do you like?", "What do you like?"])
        self.assertEqual((d["before"], d["nav"]), (None, ["Skip setup"]))                 # neither is chosen beforehand
        self.assertEqual(d["back"], [ask, ['aria-pressed="true"', 'aria-pressed="false"']])
        self.assertEqual(d["fetched"], 0)

    def test_the_whole_first_sign_in_without_the_server(self):
        d = self.walk()
        end = "That's the whole preview"
        self.assertEqual(d["seen"], ["What do you like?", "Pick some artists", "Bring your listening history", "Keep or skip",
                                     "You're all set", end, "What do you like?", end])
        self.assertEqual((d["fetched"], d["closed"]), (0, True))


class Wiring(unittest.TestCase):
    def test_only_the_address_turns_it_on(self):
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        boot = app[app.index("// ---", app.index("$(\"#logout\")")):]
        self.assertLess(boot.index("preview=welcome"), boot.index('U("/api/me")'))
        self.assertNotIn("preview.js", (STATIC / "index.html").read_text(encoding="utf-8"))
        self.assertIn('if (window.SonoPreview && view !== "onb") return window.SonoPreview.end();', app)

    def test_people_has_the_link(self):
        self.assertIn("previewLink(d.listener_page", (LINK.parent.parent / "pages" / "listeners.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
