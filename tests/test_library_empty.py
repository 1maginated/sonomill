"""Library > Tagging with no songs (roadmap 86, 24 Dec 2026): the page names the next step in place of zeros and "n/a"."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "dashboard" / "static" / "app" / "js" / "pages" / "library.js"
NODE = shutil.which("node")
PRE = """
const el = () => ({ style: {}, dataset: {}, classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, append() {},
  addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] });
globalThis.window = globalThis; globalThis.addEventListener = () => {};
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.document = Object.assign(el(), { createElement: el, documentElement: el(), body: el(), getElementById: () => null });
"""


@unittest.skipUnless(NODE, "node is not installed")
class Empty(unittest.TestCase):
    def run_js(self, expr, arg):
        code = PRE + ("import(%s).then(m => process.stdout.write(JSON.stringify((%s)(m, JSON.parse(process.argv[1])))))"
                      ".catch(e => { console.error(e); process.exit(1); });" % (json.dumps(JS.as_uri()), expr))
        p = subprocess.run([NODE, "-e", code, json.dumps(arg)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        return json.loads(p.stdout)

    def test_only_a_library_with_nothing_at_all(self):
        f = "(m, a) => a.map(m.libraryEmpty)"
        self.assertEqual(self.run_js(f, [{"library": 0, "others_songs": None}, {"library": 0, "others_songs": 40},
                                         {"library": 12}, None]), [True, False, False, False])

    def test_names_the_step_that_is_left(self):
        steps = [{"kind": "required", "status": "done", "title": "Music folder"},
                 {"kind": "optional", "status": "todo", "title": "Backups"},
                 {"kind": "required", "status": "todo", "title": "Your first playlist", "text": "No <playlist> link yet."}]
        h = self.run_js("(m, a) => m.emptyHtml(a)", {"steps": steps})
        self.assertIn("The next step is “Your first playlist”. No &lt;playlist&gt; link yet.", h)
        self.assertIn("#/settings/setup", h)
        self.assertNotIn("data-lb-sync", h)

    def test_after_setup_it_offers_the_sync(self):
        for setup in ({"steps": [{"kind": "required", "status": "done", "title": "First sync"}]}, None):
            h = self.run_js("(m, a) => m.emptyHtml(a)", setup)
            self.assertIn("data-lb-sync", h)
            self.assertIn("#/system/jobs", h)


if __name__ == "__main__":
    unittest.main()
