r"""22 Dec 2026, from the live test of beta 43: Following says that Find is working and shows the answer at once, File check
says when its list is older than what the page can offer, and Update plugin says that it replaces the older one."""
import json
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import test_admin_setup_page as page  # noqa: E402
import test_bridge as tb  # noqa: E402
import test_library_health_panel as th  # noqa: E402
from sonomill.ops import library_health  # noqa: E402

PAGES = ROOT / "dashboard" / "static" / "app" / "js" / "pages"

FIND = r"""
document.head = { appendChild() {} };
const data = { artists: [], items: [], more: 0, at: null, failed: [], running: false, log: [], getting: '', lidarr: { configured: false, on: false, states: {} }, disco: {}, filling: '' };
const calls = [], later = [];
globalThis.setTimeout = (f, ms) => { later.push([f, ms]); return later.length; };
globalThis.clearTimeout = n => { if (later[n - 1]) later[n - 1] = null; };
let answer;
globalThis.fetch = (u, o) => { calls.push(String(u).split('?')[0]);
  const ok = d => ({ ok: true, status: 200, headers: { get: () => 'application/json' }, json: async () => d, text: async () => JSON.stringify(d) });
  return String(u).includes('/panel/') ? Promise.resolve(ok({ data })) : new Promise(r => { answer = d => r(ok(d)); }); };
let submit; const line = { textContent: '' };
const form = { addEventListener(k, f) { submit = f; }, querySelector: () => ({ value: ' Nova ' }) };
const root = { innerHTML: '', querySelector(s) { return s === '[data-find]' ? form : s === '[data-finding]' && this.innerHTML.includes('data-finding') ? line : null; }, querySelectorAll: () => [] };
const tick = async () => { for (let i = 0; i < 30; i++) await Promise.resolve(); };
const stop = m.mount(root); await tick();
submit({ preventDefault() {} }); await tick();
out.busy = root.innerHTML;
submit({ preventDefault() {} }); await tick();
const four = later.find(x => x && x[1] === 4000); four[0](); out.later = line.textContent;
answer({ ok: true, artists: [{ id: 'a1', name: 'Nova', about: '' }] }); await tick();
out.done = root.innerHTML; out.calls = calls; stop();
"""


@unittest.skipUnless(page.NODE, "node is not installed")
class Find(unittest.TestCase):
    def test_it_says_that_it_is_looking_and_shows_the_answer_at_once(self):
        with mock.patch.object(page, "GUIDE", PAGES / "following.js"):
            r = page.run(FIND)
        self.assertIn("Asking MusicBrainz", r["busy"])
        self.assertIn("Looking", r["busy"])
        self.assertIn('value="Nova"', r["busy"])
        self.assertIn("asking again", r["later"])
        self.assertNotIn("Asking MusicBrainz", r["done"])
        self.assertIn("data-follow", r["done"])
        self.assertEqual(r["calls"], ["/api/panel/follow_artists", "/api/action/follow_artists/find"])     # one look-up, no second page read


class FileCheck(th.Panel):          # th.Panel gives the temp folder; its own tests run again here, which is harmless
    def test_an_older_scan_is_named(self):
        self.report([])
        self.assertTrue(th.P.get()["data"]["old_scan"])
        f = self.dir / "library-health.json"
        f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), checks=library_health.CHECKS)), encoding="utf-8")
        self.assertFalse(th.P.get()["data"]["old_scan"])
        js = (PAGES / "libraryhealth.js").read_text(encoding="utf-8")
        self.assertIn("d.old_scan && !d.running", js)


class Bridge(unittest.TestCase):
    def test_the_question_says_when_a_plugin_is_replaced(self):
        for old, words in ((True, "older Sonomill plugin. Replace it"), (False, "Put the Sonomill plugin into Navidrome")):
            with mock.patch.object(tb.bridge, "status", return_value={"state": "outdated" if old else "off", "sentence": "x", "outdated": old}):
                with self.assertRaises(RuntimeError) as e:
                    tb.P.act("connect", {}, tb.Ctx())
            self.assertIn(words, str(e.exception))
            self.assertIn("save its address", str(e.exception))


if __name__ == "__main__":
    unittest.main()
