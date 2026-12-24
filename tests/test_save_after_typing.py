"""Settings forms save on the first click after typing (24 Dec 2026).

A box says "change" when it loses focus, and pressing Save takes the focus away. The four forms that keep a draft drew
themselves again at that moment, so Save was gone before the click arrived. These tests type into a box, leave it, and check
that the very same Save button is still there and awake.
    python -m unittest tests.test_save_after_typing -v
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

PAGES = ROOT / "dashboard" / "static" / "app" / "js" / "pages"

# A page in miniature: an element finds "#id" and ".cs-actions button" in its own HTML, and gives the same object back until the
# HTML is set again. That is all these four pages need.
DOM = r"""
const attr = (tag, name) => { const m = tag.match(new RegExp('\\s' + name + '="([^"]*)"')); return m ? m[1] : ''; };
class El {
  constructor(tag = '<div>') { this.tag = tag; this.html = ''; this.kept = new Map(); this.drawn = 0; this.on = {}; this.dataset = {}; this.textContent = '';
    this.id = attr(tag, 'id'); this.type = attr(tag, 'type') || 'text'; this.tagName = tag.match(/<(\w+)/)[1].toUpperCase(); this.value = attr(tag, 'value');
    this.disabled = /\sdisabled/.test(tag); this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false }; this.style = {};
    for (const m of tag.matchAll(/\sdata-([\w-]+)="([^"]*)"/g)) this.dataset[m[1]] = m[2]; }
  get innerHTML() { return this.html; }
  set innerHTML(h) { this.html = h; this.kept.clear(); this.drawn++; }
  tags(re) { return (this.html.match(re) || []).map(t => { if (!this.kept.has(t)) this.kept.set(t, new El(t)); return this.kept.get(t); }); }
  querySelector(s) { for (const k of this.kept.values()) { const x = k.html && k.querySelector(s); if (x) return x; }
    return s[0] === '#' ? this.tags(/<\w+[^>]*\sid="[^"]*"[^>]*>/g).find(e => e.id === s.slice(1)) || null : null; }
  querySelectorAll(s) { return s === '.cs-actions button' ? this.tags(/<button[^>]*id="[\w]+-(?:save|reset)"[^>]*>/g) : []; }
  addEventListener(k, f) { this.on[k] = f; } removeEventListener() {} contains() { return false; } insertAdjacentHTML() {} remove() {} focus() {} closest() { return this; }
}
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.location = { hash: '', hostname: 'localhost', origin: '' };
globalThis.document = { addEventListener() {}, documentElement: { dataset: {} }, createElement: () => new El(), activeElement: null };
globalThis.window = globalThis;
const data = %s;
globalThis.fetch = async u => { const d = { data: String(u).includes('listeners') ? null : data }; return { ok: true, status: 200, headers: { get: () => 'application/json' }, json: async () => d, text: async () => JSON.stringify(d) }; };
const m = await import(%s), root = new El(), wait = () => new Promise(r => setTimeout(r, 20));
const stop = m.mount(root); await wait();
const [form, box, save, typed] = %s, out = {};
const b = root.querySelector('#' + form), t = b.querySelector('#' + box), s = b.querySelector('#' + save), drawn = b.drawn;
out.before = s.disabled;
t.value = typed; root.on.input({ type: 'input', target: t }); out.typing = s.disabled;
root.on.change({ type: 'change', target: t });
out.same = b.querySelector('#' + save) === s; out.after = s.disabled; out.drawn = b.drawn - drawn; out.shows = t.value;
console.log(JSON.stringify(out)); stop(); process.exit(0);
"""


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class SaveAfterTyping(unittest.TestCase):
    def typed(self, page, panel, *how):
        import importlib
        data = importlib.import_module("panels." + panel).get()["data"]
        code = DOM % (json.dumps(data, default=str), json.dumps((PAGES / page).as_uri()), json.dumps(how))
        r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def check(self, got, shows):
        self.assertEqual(got, {"before": True, "typing": False, "same": True, "after": False, "drawn": 0, "shows": shows})

    def test_connections(self):
        self.check(self.typed("exposuresettings.js", "exposure", "sx-cx-set-b", "cx-listener-web-public-url", "cx-save", "https://a.test/sonomill/"),
                   "https://a.test/sonomill/")

    def test_covers(self):
        self.check(self.typed("coversettings.js", "cover_settings", "sx-cs-style-b", "cs-night", "cs-save", "99999"), "10000")     # as it will be saved

    def test_lyrics(self):
        self.check(self.typed("lyricssettings.js", "lyrics", "sx-ly-rules-b", "ly-window", "ly-save", " 01:00-07:00 "), "01:00-07:00")

    def test_worker(self):
        self.check(self.typed("workersettings.js", "worker", "sx-wk-rules-b", "wk-unload", "wk-save", "7"), "7")


if __name__ == "__main__":
    unittest.main()
