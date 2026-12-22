"""22 Dec 2026: the last findings of the first onboarding test (roadmap 65): 19 a status that ran off its card on a phone, 20
hints split into narrow columns, 22 "the server is slow" on a card nobody had scrolled to, 23 pages that assumed AmpSonic,
one router and the default ports."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "dashboard")]
from panels import exposure, listeners as L  # noqa: E402

APP = ROOT / "dashboard" / "static" / "app"
STUBS = """
globalThis.window = globalThis; globalThis.innerHeight = 800;
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.document = { addEventListener() {}, documentElement: { dataset: {} }, querySelector() { return null; }, querySelectorAll() { return []; }, body: {} };
globalThis.localStorage = { getItem() { return null; }, setItem() {} };
"""
DATA = {"people": [], "server_ip": "100.64.0.1", "candidates": [], "features": [], "tailnet": [], "devices": [], "checks": [],
        "new_user": {"features": {}, "budgets": {"max_songs": 1, "downloads_per_run": 1, "trial_per_week": 1}}, "setup": {}}


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sono-pages-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        shutil.copytree(APP / "js", cls.tmp / "js")
        for f, names in (("pages/listeners.js", "addTab, fastPath, accessTab"), ("pages/exposuresettings.js", "steps")):
            with open(cls.tmp / "js" / f, "a", encoding="utf-8") as out:
                out.write("\nexport { %s };\n" % names)
        (cls.tmp / "package.json").write_text('{"type": "module"}', encoding="utf-8")

    def js(self, code):
        f = self.tmp / "run.mjs"
        f.write_text(STUBS + code, encoding="utf-8")
        r = subprocess.run(["node", str(f)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def add_tab(self, player):
        d = json.dumps(dict(DATA, player=player))
        return self.js("const { addTab } = await import('./js/pages/listeners.js'); console.log(JSON.stringify(addTab(%s, {})));" % d)

    def test_add_someone_names_the_app_this_server_uses(self):
        rows = [{"setting": "Add a server", "value": "x", "why": "y", "must": True},
                {"setting": "Scrobbling (report plays to the server)", "value": "On", "why": "z", "must": True}]
        html = self.add_tab({"app": "Symfonium", "rows": rows})
        self.assertNotIn("AmpSonic", html)
        self.assertIn("They set up Symfonium", html)
        self.assertIn("<b>Scrobbling (report plays to the server)</b>", html)
        html = self.add_tab({"app": "", "rows": rows})
        self.assertIn("They set up their music app", html)
        self.assertIn("Any Subsonic app works", html)

    def test_the_fast_path_names_no_single_router(self):
        f = {"port": 50123, "local_port": 9443, "service": True, "https_ok": True}
        html = self.js("const { fastPath } = await import('./js/pages/listeners.js'); console.log(JSON.stringify(fastPath(%s)));"
                       % json.dumps({"direct": f}))
        self.assertIn("its name differs per router", html)
        self.assertIn("internal port 9443", html)
        self.assertEqual(self.js("const { fastPath } = await import('./js/pages/listeners.js'); console.log(JSON.stringify(fastPath({})));"), "")

    def test_connection_steps_use_the_ports_this_install_has(self):
        d = {"settings": {"listener_web.port": 4641}, "dash_port": 4640}
        got = self.js("const { steps } = await import('./js/pages/exposuresettings.js'); const d = %s; "
                      "console.log(JSON.stringify(['local','lan','tailscale','funnel','domain'].flatMap(r => steps(r, d)).join('\\n')));" % json.dumps(d))
        self.assertNotRegex(got, r"454[01]")
        self.assertEqual(got.count("4641"), 5)
        self.assertIn("8766 or 4640", got)

    def test_waiting_counts_from_when_it_is_on_screen(self):
        got = self.js("""
            let now = 1e6, tick; Date.now = () => now; globalThis.setInterval = f => { tick = f; return 1; };
            const { tickWaits } = await import('./js/ui/sections.js');
            const box = top => ({ dataset: { since: String(now) }, added: '', t: { textContent: 'Loading...' },
              getBoundingClientRect() { return { top: this.top, bottom: this.top + 40 }; }, top,
              querySelector() { return this.t; }, insertAdjacentHTML(_, h) { this.added += h; } });
            const seen = box(100), below = box(3000);
            tickWaits({ querySelectorAll: () => [seen, below] });
            tick(); now += 25000; tick(); below.top = 200; tick();
            const at = [!!seen.added, below.added, below.t.textContent];
            now += 5000; tick(); const soon = below.added; now += 16000; tick();
            console.log(JSON.stringify([...at, soon, !!below.added]));""")
        self.assertEqual(got, [True, "", "Loading...", "", True])


class Data(unittest.TestCase):
    def test_the_panel_follows_the_welcome_message(self):
        import sonopaths
        for key, app in (("feishin", "Feishin"), ("ampsonic", "AmpSonic"), ("other", "")):
            with mock.patch.object(sonopaths, "player_switch", return_value=key):
                p = L._player()
            self.assertEqual((p["app"], p["rows"][0]["must"], sum(r["must"] for r in p["rows"]) >= 2), (app, True, True))

    def test_the_dashboard_port(self):
        with mock.patch.dict(os.environ, {"DASH_PORT": "4640"}):
            self.assertEqual((exposure._dash_port(), L._dash_port()), (4640, 4640))
        with mock.patch.dict(os.environ, {"DASH_PORT": ""}):
            self.assertEqual(exposure._dash_port(), 4540)


class Styles(unittest.TestCase):
    def test_a_calm_line_is_text_not_a_row_of_boxes(self):
        css = (APP / "css" / "redesign.css").read_text(encoding="utf-8")
        self.assertIn(".calm-line { display: block; }", css)

    def test_a_calm_box_with_bold_or_a_link_wraps_its_words(self):
        # .calm stays a flex row (icon, words, button), so words with a tag inside need one <span> around them
        bad = []
        for p in (APP / "js").rglob("*.js"):
            for m in re.finditer(r'<(p|div) class="calm(?: (?!line)[^"]*)?">(.*?)</\1>', p.read_text(encoding="utf-8"), re.S):
                rest = re.sub(r"<span.*?</span>", "", m.group(2), flags=re.S)
                if re.search(r"<(b|a|code|i)\b", rest):
                    bad.append("%s: %s" % (p.name, m.group(0)[:90]))
        self.assertEqual(bad, [])

    def test_a_playlists_status_may_wrap_on_home(self):
        css = (ROOT / "sonoweb" / "static" / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.rows\.said \.status \{[^}]*white-space: normal")
        self.assertIn('class="rows said"', (ROOT / "sonoweb" / "static" / "home.js").read_text(encoding="utf-8"))

    def test_no_page_names_the_original_servers_folder(self):
        self.assertEqual([p.name for p in (APP / "js").rglob("*.js")
                          if re.search(r"""['"`>]C:\\\\navidrome""", p.read_text(encoding="utf-8"))], [])


if __name__ == "__main__":
    unittest.main()
