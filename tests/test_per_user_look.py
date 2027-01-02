"""10 Dec 2026: wallpapers and other look settings are per user, not per browser.

The owner signed out of the listener page, signed in as another listener and still saw their own uploaded wallpaper:
look.js kept everything under one browser-wide localStorage key ("sono.look"). The same was true of the admin dashboard's
navdash.* keys when it is opened through the listener page's Admin tab (one origin for every admin), and Home kept the
previous listener's data in memory for a minute after a switch. These tests run the real browser files in node with a tiny
fake DOM, so they skip where node is not installed.
"""
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOOK = ROOT / "sonoweb" / "static" / "look.js"
APP = ROOT / "sonoweb" / "static" / "app.js"
STORE = ROOT / "dashboard" / "static" / "app" / "js" / "store.js"
NODE = shutil.which("node")

# A browser stand-in: localStorage, <html> with attributes and style properties, and the globals look.js touches.
FAKE_DOM = r"""
const _mem = new Map(Object.entries(JSON.parse(process.env.SEED || "{}")));
globalThis.localStorage = {
  getItem: (k) => (_mem.has(k) ? _mem.get(k) : null), setItem: (k, v) => _mem.set(k, String(v)),
  removeItem: (k) => _mem.delete(k), key: (i) => [..._mem.keys()][i] ?? null, get length() { return _mem.size; },
};
const attrs = new Map(), props = new Map();
const root = {
  dataset: {}, style: { setProperty: (k, v) => props.set(k, v), removeProperty: (k) => props.delete(k) },
  toggleAttribute(n, on) { if (on) attrs.set(n, ""); else attrs.delete(n); }, removeAttribute(n) { attrs.delete(n); if (n.startsWith("data-")) delete root.dataset[n.slice(5)]; },
  hasAttribute: (n) => attrs.has(n),
};
globalThis.window = globalThis;
const METAS = [{ content: "light-bar" }, { content: "dark-bar" }];
globalThis.document = { documentElement: root, baseURI: "https://example.test/sonomill/", querySelectorAll: () => [], querySelector: (s) => METAS[s.includes("dark") ? 1 : 0] };
globalThis.Image = class { set src(v) { this._src = v; } };
const state = () => ({ wall: attrs.has("data-wall"), wallUrl: props.get("--wall") || "", theme: root.dataset.theme || "auto",
  keys: Object.fromEntries(_mem) });
"""


def run_node(script, seed=None, module=False):
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / ("t.mjs" if module else "t.js")
        f.write_text(script, encoding="utf-8")
        env = dict(os.environ, SEED=json.dumps(seed or {}))
        out = subprocess.run([NODE, str(f)], capture_output=True, text=True, env=env, timeout=30)
        if out.returncode:
            raise AssertionError(out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, "node is not installed")
class ListenerLookIsPerUser(unittest.TestCase):
    def look(self, steps, seed=None):
        src = LOOK.read_text(encoding="utf-8")
        return run_node(FAKE_DOM + src + "\nconst out = {};\n" + steps + "\nconsole.log(JSON.stringify(out));", seed)

    def test_another_listener_does_not_get_my_wallpaper(self):
        r = self.look("""
          SonoLook.use("milique"); out.mine = state();
          SonoLook.use("david"); out.david = state();
          SonoLook.use("milique"); out.back = state();
        """, seed={"sono.look@milique": json.dumps({"wall": "own", "theme": "dark"}),
                   "sono.look.own@milique": "data:image/jpeg;base64,AAAA"})
        self.assertTrue(r["mine"]["wall"])
        self.assertIn("data:image/jpeg", r["mine"]["wallUrl"])
        self.assertEqual(r["mine"]["theme"], "dark")
        self.assertFalse(r["david"]["wall"], "David must not see Milique's picture")
        self.assertEqual(r["david"]["wallUrl"], "")
        self.assertEqual(r["david"]["theme"], "auto")
        self.assertTrue(r["back"]["wall"], "Milique gets their own wallpaper back after signing in again")

    def test_the_frame_of_an_installed_window_follows_the_picked_theme(self):
        r = self.look("""const bars = () => METAS.map((m) => m.content); SonoLook.use("david"); out.auto = bars();
          SonoLook.set("theme", "dark"); out.dark = bars(); SonoLook.set("theme", "light"); out.light = bars(); SonoLook.set("theme", "auto"); out.again = bars();""")
        self.assertEqual(r, {"auto": ["light-bar", "dark-bar"], "dark": ["dark-bar"] * 2, "light": ["light-bar"] * 2, "again": ["light-bar", "dark-bar"]})

    def test_signed_out_page_is_plain_and_forgets_who(self):
        r = self.look("""SonoLook.use("milique"); SonoLook.use(""); out.s = state();""",
                      seed={"sono.look@milique": json.dumps({"wall": "dusk"})})
        self.assertFalse(r["s"]["wall"])
        self.assertNotIn("sono.look.who", r["s"]["keys"])
        self.assertIn("sono.look@milique", r["s"]["keys"], "signing out keeps the listener's own settings for next time")

    def test_first_frame_uses_the_last_listener_on_this_device(self):
        r = self.look("out.s = state();", seed={"sono.look.who": "milique",
                                                 "sono.look@milique": json.dumps({"wall": "fern"})})
        self.assertTrue(r["s"]["wall"])
        self.assertIn("fern.jpg", r["s"]["wallUrl"])

    def test_old_shared_settings_are_dropped_not_handed_to_whoever_signs_in(self):
        r = self.look("""SonoLook.use("david"); out.s = state();""",
                      seed={"sono.look": json.dumps({"wall": "own"}), "sono.look.own": "data:image/jpeg;base64,AAAA"})
        self.assertFalse(r["s"]["wall"])
        self.assertNotIn("sono.look", r["s"]["keys"])
        self.assertNotIn("sono.look.own", r["s"]["keys"])

    def test_changes_are_saved_for_the_signed_in_listener_only(self):
        r = self.look("""
          SonoLook.use("david");
          const el = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null };
          SonoLook.set("wall", "city"); out.s = state();
        """)
        self.assertEqual(json.loads(r["s"]["keys"]["sono.look@david"])["wall"], "city")
        self.assertNotIn("sono.look", r["s"]["keys"])


class SignOutClearsTheListenerPage(unittest.TestCase):
    def test_app_scopes_the_look_and_reloads_on_sign_out(self):
        s = APP.read_text(encoding="utf-8")
        self.assertIn("SonoLook.use(ME.user.username)", s)
        logout = s[s.index('$("#logout").onclick'):].split("\n", 1)[0]
        self.assertIn('SonoLook.use("")', logout)
        self.assertIn("location.reload()", logout, "a reload drops Home data and every other per-user value kept in memory")


@unittest.skipUnless(NODE, "node is not installed")
class AdminDashboardPrefsArePerAdmin(unittest.TestCase):
    def store(self, steps, uid=None, seed=None):
        src = STORE.read_text(encoding="utf-8")
        pre = FAKE_DOM.replace("globalThis.window = globalThis;", "globalThis.window = globalThis;" +
                               ("globalThis.SONO_ADMIN = %s;" % json.dumps({"uid": uid}) if uid else ""))
        return run_node(pre + src + "\nconst out = {};\n" + steps + "\nconsole.log(JSON.stringify(out));", seed, module=True)

    def test_proxied_admins_keep_separate_wallpapers(self):
        seed = {"navdash.ui.backdrop@milique": json.dumps("/app/user-backdrop-milique.jpg")}
        r = self.store("out.b = prefs.backdrop(); ls.set('navdash.ui.theme', 'dark'); out.keys = state().keys;", "david", seed)
        self.assertEqual(r["b"], "")
        self.assertIn("navdash.ui.theme@david", r["keys"])
        self.assertNotIn("navdash.ui.theme", r["keys"])
        r = self.store("out.b = prefs.backdrop();", "milique", seed)
        self.assertEqual(r["b"], "/app/user-backdrop-milique.jpg")

    def test_proxied_admin_does_not_read_the_browser_wide_keys(self):
        r = self.store("out.b = prefs.backdrop();", "david", {"navdash.ui.backdrop": json.dumps("/app/user-backdrop.jpg")})
        self.assertEqual(r["b"], "")

    def test_owner_on_this_pc_keeps_the_plain_keys(self):
        r = self.store("out.b = prefs.backdrop();", None, {"navdash.ui.backdrop": json.dumps("/app/user-backdrop.jpg")})
        self.assertEqual(r["b"], "/app/user-backdrop.jpg")


class ProxyTellsThePageWhoIsSignedIn(unittest.TestCase):
    def test_sono_js_carries_the_username(self):
        import sys
        sys.path.insert(0, str(ROOT / "sonoweb"))
        self.addCleanup(sys.path.remove, str(ROOT / "sonoweb"))      # or a later test's "import server" finds the wrong one
        import adminproxy
        js = adminproxy.sono_js("/sonomill", {"username": "david", "name": "David R"}).decode()
        cfg = json.loads(js.split("globalThis.SONO_ADMIN = ", 1)[1].split(";\n", 1)[0])
        self.assertEqual(cfg["uid"], "david")


if __name__ == "__main__":
    unittest.main()
