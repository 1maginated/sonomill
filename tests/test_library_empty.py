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
                                         {"library": 12}, None, {"library": 0, "everyone": {"songs": 72, "libraries": 1}},
                                         {"library": 0, "everyone": {"songs": 0, "libraries": 1}}]), [True, False, False, False, False, True])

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

    def test_says_when_it_counts_your_own_library_only(self):
        """25 Dec 2026: Settings said 2,914 songs and this page 2,745, and nothing said that they count different things."""
        f = "(m, a) => a.map(e => m.summaryHtml({ library: 2745, verdicts: 0, evidence_songs: 0, everyone: e }))"
        two, one, none = self.run_js(f, [{"songs": 2914, "libraries": 2}, {"songs": 2745, "libraries": 1}, None])
        self.assertIn("Songs in your own library", two)
        self.assertRegex(two, "Navidrome has 2,?914 songs in 2 libraries. This page counts your own library only.")
        for h in (one, none):
            self.assertIn("Songs in the library", h)
            self.assertNotIn("Navidrome has", h)


if __name__ == "__main__":
    unittest.main()
