r"""Roadmap 44c (15 Dec 2026): the Get started page (Settings > Get started), the Home card, opening by itself on a new install,
the update popup waiting for it, and the "red at the start" note on Health.

The page is drawn by dashboard/static/app/js/pages/setupguide.js. The node tests import the real module with a tiny fake DOM
(skipped where node is not installed); the rest read the files.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
JS = ROOT / "dashboard" / "static" / "app" / "js"
GUIDE = JS / "pages" / "setupguide.js"
NODE = shutil.which("node")

from sonomill.settings import admin_setup  # noqa: E402

FAKE = r"""
const el = () => ({ style: {}, dataset: {}, classList: { add(){}, remove(){}, toggle(){} }, addEventListener(){}, appendChild(){},
  setAttribute(){}, querySelector(){ return null; }, querySelectorAll(){ return []; } });
globalThis.document = { body: el(), documentElement: el(), createElement: el, getElementById(){ return null; },
  querySelector(){ return null; }, addEventListener(){} };
globalThis.window = globalThis; globalThis.addEventListener = () => {};
globalThis.localStorage = { getItem(){ return null; }, setItem(){}, removeItem(){} };
globalThis.location = { hash: '', pathname: '/', search: '' }; globalThis.history = { replaceState(){}, pushState(){} };
if (process.env.SONO_ADMIN) globalThis.SONO_ADMIN = JSON.parse(process.env.SONO_ADMIN);
const m = await import(process.env.GUIDE);
const out = {};
"""


def run(steps, admin=None):
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "t.mjs"
        f.write_text(FAKE + steps + "\nconsole.log(JSON.stringify(out));", encoding="utf-8")
        env = dict(os.environ, GUIDE=GUIDE.as_uri())
        if admin is not None:
            env["SONO_ADMIN"] = json.dumps(admin)
        r = subprocess.run([NODE, str(f)], capture_output=True, text=True, env=env, timeout=30)
        if r.returncode:
            raise AssertionError(r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])


def status(done=(), skipped=(), st=None):
    """A guide payload in the shape admin_setup.status() returns."""
    steps = []
    for sid, kind, title, why, where in admin_setup.STEPS:
        s = "later" if kind == admin_setup.LATER else ("done" if sid in done else "skipped" if sid in skipped else "todo")
        steps.append({"id": sid, "kind": kind, "title": title, "why": why, "where": where, "status": s, "text": "now " + sid})
    return {"steps": steps, "summary": admin_setup.summary(steps), "new_install": False, "state": st or {}}


@unittest.skipUnless(NODE, "node is not installed")
class GuidePage(unittest.TestCase):
    def html(self, d, admin=None):
        return run("out.h = m.guideHtml(%s);" % json.dumps(d), admin)["h"]

    def test_every_step_opens_a_screen_that_exists(self):
        wheres = json.dumps([s[4] for s in admin_setup.STEPS])
        r = run("out.h = %s.map(w => m.whereHref(w));" % wheres)
        for (sid, *_rest), href in zip(admin_setup.STEPS, r["h"]):
            self.assertTrue(href.startswith("#/"), "%s has no screen: %r" % (sid, href))

    def test_hidden_screen_gives_no_link(self):
        r = run("out.a = m.whereHref('listeners/add'); out.b = m.whereHref('nowhere/x');",
                admin={"hidePages": [], "hideTabs": {"listeners": ["add"]}})
        self.assertEqual(r["a"], "")
        self.assertEqual(r["b"], "")

    def test_new_install_shows_counter_and_the_four_needed_steps(self):
        h = self.html(status())
        self.assertIn("0<span> of 4</span>", h)
        self.assertIn("Next: This is me.", h)
        self.assertEqual(h.count('class="sg-step"'), 13)   # four needed, nine recommended (82: Release Radar; 48g step 4: Tidy file names; 64: Start with this PC; 81: YouTube plays)
        self.assertEqual(h.count('class="sg-later"'), 7)   # 65 A2 (21 Dec): Get albums with Lidarr; 51 step 2: the plugin
        self.assertIn("stay red until the first sync", h)

    def test_the_youtube_step_opens_the_steps_on_the_listener_page(self):
        page = {"enabled": True, "host": "0.0.0.0", "port": 4541, "public_url": "https://m.example.com/sonomill"}
        proxied = {"home": "/sonomill/", "hidePages": [], "hideTabs": {}}
        self.assertIn('href="/sonomill/?youtube"', self.html(dict(status(), listener_page=page), admin=proxied))
        loop = dict(page, host="127.0.0.1")          # this dashboard is open somewhere else: the public address
        self.assertIn('href="https://m.example.com/sonomill/?youtube"', self.html(dict(status(), listener_page=loop)))
        off = self.html(dict(status(), listener_page=dict(page, enabled=False)))
        self.assertNotIn("?youtube", off)            # no page to open: the step still opens People
        self.assertIn("Open People", off)

    def test_status_is_written_not_only_drawn(self):
        h = self.html(status(done=("me",), skipped=("alerts",)))
        for word in ("Done", "Not yet", "Skipped"):
            self.assertIn('<span class="sg-word">%s</span>' % word, h)

    def test_this_is_me_asks_for_the_password_in_a_password_box(self):
        h = self.html(status())
        self.assertIn('type="password"', h)
        self.assertIn('autocomplete="current-password"', h)
        self.assertIn('id="sg-user"', h)   # opened directly: the server doesn't know who you are
        self.assertNotIn('id="sg-user"', self.html(status(), admin={"hidePages": [], "hideTabs": {}}))   # through the proxy it does
        self.assertNotIn('type="password"', self.html(status(done=("me",))))

    def test_required_steps_have_no_skip_and_recommended_ones_do(self):
        h = self.html(status())
        for sid in ("me", "music", "playlist", "sync"):
            self.assertNotIn('data-do="skip" data-step="%s"' % sid, h)
        for sid in ("backups", "alerts", "contact", "phone"):
            self.assertIn('data-do="skip" data-step="%s"' % sid, h)
        self.assertIn('data-do="unskip" data-step="alerts"', self.html(status(skipped=("alerts",))))

    def test_sync_and_promises(self):
        h = self.html(status(done=("playlist",)))
        self.assertIn("data-run-sync", h)
        self.assertNotIn("data-run-sync", self.html(status()))      # 21 Dec 2026 (testing, 12): nothing to sync yet
        self.assertIn('data-do="kept_password"', h)
        self.assertNotIn('data-do="alert_seen"', h)         # 22 Dec 2026: not before a topic is set and a test was sent
        self.assertNotIn('data-test-alert', h)
        d = status()
        step = next(s for s in d["steps"] if s["id"] == "alerts")
        step.update(can_test=True, tested=False)
        h1 = self.html(d)
        self.assertIn("Send a test<", h1)
        self.assertNotIn('data-do="alert_seen"', h1)
        step.update(tested=True)
        h1 = self.html(d)
        self.assertIn("Send it again<", h1)
        self.assertIn('data-do="alert_seen"', h1)
        next(s for s in d["steps"] if s["id"] == "sync")["youtube"] = True
        self.assertIn('href="#/settings/sources">YouTube sign-in<', self.html(d))
        h2 = self.html(status(st={"kept_password": 1, "alert_seen": 1}))
        self.assertNotIn('data-do="kept_password"', h2)
        self.assertNotIn('data-do="alert_seen"', h2)
        self.assertNotIn("data-run-sync", self.html(status(done=("sync",))))

    def test_the_listener_page_is_named_and_linked(self):
        """23 Dec 2026, from the fresh-install test: "when does the setup tell me the user dash exists?\""""
        d = dict(status(), listener_page={"enabled": True, "host": "127.0.0.1", "port": 4541, "public_url": ""})
        out = run("globalThis.location.hostname = '127.0.0.1'; out.r = [%s].map(m.guideHtml);" % ",".join(json.dumps(x) for x in (
            d, dict(d, listener_page=dict(d["listener_page"], enabled=False)), dict(d, preview=True), status())))["r"]
        self.assertIn('href="http://127.0.0.1:4541/"', out[0])
        self.assertIn("Open the listener page", out[0])
        self.assertIn("switched off", out[1])
        self.assertNotIn("Your listener page", out[2] + out[3])

    def test_the_backup_folder_can_be_picked(self):
        """22 Dec 2026, from the fresh-install test (pages/storagesettings.js)."""
        page = (JS / "pages" / "storagesettings.js").as_uri()
        drives = [{"name": "C:", "free_gb": 73.1, "folder": "C:\\SonomillBackups", "music": True},
                  {"name": "E:", "free_gb": 900, "folder": "E:\\SonomillBackups", "music": False}]
        base = {"folder": "C:\\Users\\x\\sonomill-backups", "online": False, "fixed": "", "same_disk": True, "drives": drives}
        out = run("const p = await import(%s); out.r = %s.map(p.placeHtml);" % (json.dumps(page), json.dumps(
            [base, dict(base, drives=drives[:1]), dict(base, fixed="docker", drives=[]), dict(base, folder="", online=True, same_disk=False), None])))["r"]
        self.assertIn('<option value="E:\\SonomillBackups">E: 900 GB free</option>', out[0])
        self.assertIn('<option value="C:\\Users\\x\\sonomill-backups" selected>C: 73.1 GB free, your music is here</option>', out[0])
        self.assertIn('data-save="folder"', out[0])
        self.assertIn("no other drive right now", out[1])
        self.assertIn("SONO_BACKUP_DIR", out[2])
        self.assertNotIn("data-save", out[2])
        self.assertIn("Choose a drive", out[3])
        self.assertEqual(out[4], "")

    def test_done_says_youre_set_and_drops_the_dismiss_buttons(self):
        h = self.html(status(done=("me", "music", "playlist", "sync")))
        self.assertIn("You're set", h)
        self.assertNotIn('data-do="later"', h)
        self.assertNotIn("stay red", h)

    def test_dismissed_guide_offers_to_come_back(self):
        self.assertIn('data-do="later"', self.html(status()))
        h = self.html(status(st={"hidden": 1}))
        self.assertIn('data-do="show"', h)
        self.assertNotIn('data-do="hide"', h)

    def test_text_from_the_server_is_escaped(self):
        d = status()
        d["steps"][0]["text"] = "<img src=x onerror=alert(1)>"
        self.assertNotIn("<img src=x", self.html(d))


class Wiring(unittest.TestCase):
    def read(self, *p):
        return (JS.joinpath(*p)).read_text(encoding="utf-8")

    def test_settings_tab_and_old_address(self):
        pages = self.read("pages.js")
        self.assertIn("{ id: 'setup', title: 'Get started',", pages)
        self.assertRegex(pages, r"setup: \{ '': \['settings', 'setup'\] \}")
        settings = self.read("pages", "settings.js")
        self.assertIn("if (t === 'setup') return setupGuide(root);", settings)

    def test_panel_lives_on_the_page_and_its_icon_exists(self):
        sys.path.insert(0, str(ROOT / "dashboard"))
        sys.path.insert(0, str(ROOT / "dashboard" / "panels"))
        import importlib
        p = importlib.import_module("setup")
        self.assertEqual((p.PAGE, p.TAB), ("settings", "setup"))
        sprite = (ROOT / "dashboard" / "static" / "app" / "icons.svg").read_text(encoding="utf-8")
        self.assertIn('id="%s"' % p.ICON, sprite)
        self.assertIn('id="circle-check"', sprite)

    def test_guide_uses_the_existing_actions(self):
        g = GUIDE.read_text(encoding="utf-8")
        self.assertIn("'/api/action/setup/' + action", g)
        self.assertIn("'/api/action/listeners/link_me'", g)
        self.assertIn("'/api/action/tasks/run_now', { job: 'library-sync' }", g)
        self.assertIn("needs_confirm", g)          # the server's "is this your account?" question is asked, not skipped
        self.assertIn("form.password.value = ''", g)

    def test_opens_by_itself_only_on_a_new_install_without_a_deep_link(self):
        app = self.read("app.js")
        self.assertIn("if (landed) getJSON('/api/panel/setup')", app)
        self.assertIn("r.data.new_install) go('settings', 'setup', true)", app)

    def test_update_popup_waits_for_the_guide(self):
        up = self.read("updatepopup.js")
        guard = up.index("dataset.setupGuide")
        self.assertLess(guard, up.index("ls.set(SEEN"))   # waiting never marks the version as seen
        g = GUIDE.read_text(encoding="utf-8")
        self.assertIn("document.body.dataset.setupGuide = 'open'", g)
        self.assertIn("delete document.body.dataset.setupGuide", g)

    def test_home_card_and_health_note(self):
        ov = self.read("pages", "overview.js")
        self.assertIn('id="td-setup"', ov)
        self.assertIn('href="#/settings/setup"', ov)
        self.assertIn("d.summary.done || (d.state && d.state.hidden)", ov)
        sysjs = self.read("pages", "system.js")
        self.assertIn('id="h-setup"', sysjs)
        self.assertIn("stay red until the first sync", sysjs)

    def test_styles_use_tokens_only(self):
        css = (ROOT / "dashboard" / "static" / "app" / "css" / "pages.css").read_text(encoding="utf-8")
        block = css[css.index("Get started: Settings > Get started"):]
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", block))


if __name__ == "__main__":
    unittest.main()
