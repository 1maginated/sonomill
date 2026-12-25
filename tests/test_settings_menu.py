"""The Settings menu (24 Dec 2026, roadmap 78b and 78c): 15 rows in five groups, each setting in exactly one of them.

The 18 screens that used to be tabs keep their addresses. Each is reached from a row, so nothing is more than two taps from the
menu, and each says which row it goes back to."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from sonomill.settings import catalogue as C  # noqa: E402
from sonomill.settings import menu as M  # noqa: E402

APP = ROOT / "dashboard" / "static" / "app"
JS = APP / "js"
OLD_TABS = ["setup", "config", "server", "covers", "worker", "schedule", "storage", "lyrics", "connect", "alerts", "keys", "updates", "startup", "bridge",
            "models", "access", "modules"]                 # and "all", which became the menu
NOW = ["navidrome" if t == "bridge" else t for t in OLD_TABS]     # 78g: the plugin's screen became Navidrome's


class Rows(unittest.TestCase):
    def test_fifteen_rows_in_five_groups_in_the_planned_order(self):
        self.assertEqual([(t, [r[1] for r in rows]) for t, rows in M.GROUPS], [
            ("Get listening", ["Music sources", "People", "Connections"]), ("Your music", ["Library", "Covers", "Lyrics", "Mixes and Discovery"]),
            ("Every day", ["Notifications", "Appearance", "Sign-in and security"]), ("This server", ["Storage and backups", "AI and Worker", "System"]),
            ("Connected", ["Navidrome", "Services and keys"])])
        sprite = (APP / "icons.svg").read_text(encoding="utf-8")
        for _t, rows in M.GROUPS:
            for r in rows:
                self.assertIn('id="%s"' % r[2], sprite)

    def test_every_setting_has_one_row_and_a_heading(self):
        for e in C.entries():
            with self.subTest(setting=e["name"]):
                self.assertIn(M.row_of(e), M.ROWS)
                self.assertTrue(M.part(e))

    def test_settings_go_where_the_plan_says(self):
        at = {e["name"]: M.row_of(e) for e in C.entries()}
        self.assertEqual({n: at[n] for n in ("YouTube sign-in", "Two-step sign-in for admins", "Stay signed in for", "Backup location", "Lidarr address",
                                             "Phone alerts (ntfy) address", "Time zone", "Who can request songs", "Discovery looks on Bandcamp",
                                             "Bandcamp", "Pair a Worker", "Write tags into songs Sonomill didn't add")},
                         {"YouTube sign-in": "sources", "Two-step sign-in for admins": "security", "Stay signed in for": "security", "Backup location": "storage",
                          "Lidarr address": "services", "Phone alerts (ntfy) address": "notifications", "Time zone": "system", "Who can request songs": "people",
                          "Discovery looks on Bandcamp": "mixes", "Bandcamp": "sources", "Pair a Worker": "ai",
                          "Write tags into songs Sonomill didn't add": "library"})

    def test_no_rule_is_left_over(self):
        keys = [e["key"] for e in C._ENTRIES if e["key"]]
        for table in (M.ROW_OF, M.PART_OF, M.ADVANCED):
            for k in table:
                self.assertTrue([x for x in keys if x == k or x.startswith(k)], k)
        names = {e["name"] for e in C._ENTRIES}
        self.assertLessEqual(set(M.NAME_ROW) | set(M.NAME_PART), names)

    def test_a_value_that_cannot_be_read_leaves_the_row(self):
        with mock.patch.dict(M.VALUE, {r: (lambda s: 1 / 0) for r in M.VALUE}):
            rows = [r for g in M.menu()["groups"] for r in g["rows"]]
        self.assertEqual((len(rows), {r["value"] for r in rows}), (15, {""}))

    def test_values_say_what_is_in_force(self):
        s = dict(C.stored(), **{"covers.enabled": True, "covers.preset": "best", "covers.ai_where": "local", "listener_web.setup": "tailscale",
                                "alerts.enabled": True, "keys.ntfy_url": True, "admin_web.require_two_step": True})
        self.assertEqual([M.VALUE[r](s) for r in ("covers", "connections", "notifications", "security")],
                         ["Best, AI on", "Tailscale", "Phone alerts on", "Two-step required for admins"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def test_a_row_opens_todays_screens_and_folds_the_rare_ones(self):
        item = {"key": "covers.preset", "name": "Cover style", "page": "settings", "tab": "covers", "find": ["#x"], "words": "", "value": "Light", "part": "New covers"}
        row = {"id": "covers", "title": "Covers", "icon": "image", "value": "Light",
               "items": [dict(item, advanced=False)] + [dict(item, name="Rare %d" % i, advanced=True) for i in range(4)]}
        script = """
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '#/settings/menu' };
const { rowHtml, menuHtml } = await import(%s);
const row = %s, sys = { id: 'system', title: 'System', icon: 'server', value: '0.4.0, up to date', items: [] };
console.log(JSON.stringify([rowHtml(row), rowHtml({ ...row, items: row.items.slice(0, 2) }), menuHtml({ setup_left: 1, groups: [{ title: 'Your music', rows: [row, sys] }] }, 'covers', null)]));
process.exit(0);
""" % (json.dumps((JS / "pages" / "settingsmenu.js").as_uri()), json.dumps(row))
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        page, short, menu = json.loads(r.stdout)
        self.assertIn('href="#/settings/covers"', page)
        self.assertIn("Rare 0, Rare 1, Rare 2 and 1 more", page)
        self.assertNotIn("<details", short)
        self.assertIn('href="#/settings/menu/covers" aria-current="true"', menu)
        self.assertIn("1 step left", menu)
        self.assertIn('data-act="search"', menu)

    def rows_drawn(self, items, title="Storage and backups", rid="storage"):
        script = """
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '#/settings/menu' };
const { rowHtml } = await import(%s);
console.log(rowHtml({ id: %s, title: %s, icon: 'server', value: '', items: %s }));
process.exit(0);
""" % (json.dumps((JS / "pages" / "settingsmenu.js").as_uri()), json.dumps(rid), json.dumps(title), json.dumps(items))
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_a_row_says_where_a_setting_is_only_when_it_is_elsewhere(self):
        def item(name, part, page="settings", tab="storage"):
            return {"key": "", "name": name, "page": page, "tab": tab, "find": ["#x"], "words": "", "value": "", "part": part, "advanced": False}
        h = self.rows_drawn([item("Folders", "Folders"), item("Watch free space", "Free space"), item("Music drive: warn below", "Free space"),
                             item("Back up every night", "Backups"), item("See the last backup", "Backups", "system", "backups")])
        self.assertNotIn("Settings, Storage and backups", h)     # its own screen, once under every line until 24 Dec 2026
        self.assertEqual(h.count("System, Backups"), 1)          # the one that leads elsewhere says so
        self.assertNotIn(">Folders</h4>", h)                     # a heading over one setting of the same name
        self.assertEqual(h.count("Folders"), 1)
        self.assertIn(">Free space</h4>", h)
        # a whole part on another page: its heading says where, once, and only the odd one out says it itself
        h = self.rows_drawn([item("Pause a person", "People", "listeners", "people"), item("Add someone", "People", "listeners", "add"),
                             item("A person's limits", "People", "listeners", "people")], "People", "people")
        self.assertEqual((h.count("Listeners, People"), h.count("Listeners, Add")), (1, 1))
        self.assertIn(">People<span", h)
        h = self.rows_drawn([item("Transcribe lyrics", "Lyrics", tab="lyrics"), item("Lyrics engine", "Lyrics", tab="lyrics")], "Lyrics", "lyrics")
        self.assertNotIn("<h4", h)                               # the row's own title is right above it

    def test_a_picked_row_opens_at_its_top_and_back_finds_the_place(self):
        script = """
const { spotOf, isPick, topOf, nudge } = await import(%s);
const a = href => ({ getAttribute: () => href }), on = (x, more) => ({ target: { closest: () => x }, button: 0, ...more }), row = a('#/settings/menu/covers');
console.log(JSON.stringify({
  spots: [{ page: 'settings', tab: 'menu', sub: '' }, { page: 'settings', tab: 'menu', sub: 'covers' }, { page: 'library', tab: 'follow' }].map(spotOf),
  picks: [on(row), on(row, { ctrlKey: true }), on(a('#/settings')), on(null)].map(e => isPick(e, null)),
  back: isPick(on(row), { contains: x => x === row }),
  tops: [topOf(0, 160, 32, false), topOf(1400, 160, 32, false), topOf(90, 160, 32, false), topOf(1400, 160, 32, true)],
  list: [[10, 60], [300, 350], [580, 630]].map(([top, bottom]) => nudge({ top: 100, bottom: 600 }, { top, bottom })),
}));
""" % json.dumps((JS / "spots.js").as_uri())
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual(len(set(d["spots"])), 3)                   # each row keeps a place of its own, on wide screens too
        self.assertEqual(d["picks"], [True, False, False, False])   # a new tab, the way back to the menu and other links aren't picks
        self.assertFalse(d["back"])                                 # "Settings, Covers" above a screen goes back to where the row was left
        self.assertEqual(d["tops"], [0, 128, 90, 0])                # never further down than the top of the menu; a phone starts at 0
        self.assertEqual(d["list"], [-146, 0, 86])                  # up to the row, in sight already, down to the row

    def test_the_menu_scrolls_by_itself_only_where_it_stands_beside_the_page(self):
        css = (ROOT / "dashboard" / "static" / "app" / "css" / "refined.css").read_text(encoding="utf-8")
        at = css.index("overscroll-behavior: contain", css.index(".sm-list { min-height"))
        self.assertIn("@media (min-width: 1024px) and (min-height: 480px) {", css[at - 900:at])
        self.assertEqual(css.count(".sm-list { min-height"), 1)

    def app(self, hashes):
        """The page registry and the router, asked by node: where each address goes, the screens and the rows."""
        script = """
globalThis.localStorage = globalThis.sessionStorage = { getItem: () => null, setItem() {}, removeItem() {} };
const { resolve, tabsFor, SETTINGS_ROWS } = await import(%s);
const { parse } = await import(%s);
console.log(JSON.stringify({ at: %s.map(h => { const r = parse(h); return resolve(r.page, r.tab); }), sub: parse('#/settings/menu/ai').sub, tabs: tabsFor('settings'), rows: SETTINGS_ROWS }));
process.exit(0);
""" % (json.dumps((JS / "pages.js").as_uri()), json.dumps((JS / "router.js").as_uri()), json.dumps(hashes))
        r = subprocess.run(["node", "--input-type=module", "-e", "globalThis.location = { hash: '' };" + script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_every_old_address_opens_its_screen(self):
        d = self.app(["#/settings", "#/settings/all", "#/setup"] + ["#/settings/" + t for t in OLD_TABS])
        self.assertEqual(d["at"][:3], [{"page": "settings", "tab": ""}, {"page": "settings", "tab": ""}, {"page": "settings", "tab": "setup"}])
        self.assertEqual(d["at"][3:], [{"page": "settings", "tab": t} for t in NOW])
        self.assertEqual([t["id"] for t in d["tabs"] if t["id"] not in ("people", "security", "sources", "mixes", "library", "listeningtest")], ["menu"] + NOW)     # 78d to 78h added five, 79b one
        self.assertEqual(d["sub"], "ai")

    def test_each_screen_goes_back_to_its_row(self):
        d = self.app([])
        self.assertEqual(d["rows"], {r[0]: r[1] for _t, rows in M.GROUPS for r in rows})
        self.assertEqual({"settings/" + t["id"]: t["row"] for t in d["tabs"][1:]}, {k: v for k, v in M.SCREEN_ROW.items() if k.startswith("settings/")})

    def test_a_row_without_open_settings_is_left_out(self):
        row = {"id": "covers", "title": "Covers", "icon": "image", "value": "", "items": [
            {"key": "", "name": "X", "page": "gone", "tab": "x", "find": [], "words": "", "value": "", "part": "P", "advanced": False}]}
        script = """
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '#/settings' };
const { menuHtml } = await import(%s);
console.log(menuHtml({ setup_left: 0, groups: [{ title: 'G', rows: [%s, { id: 'system', title: 'System', icon: 'server', value: '1', items: [] }] }] }, 'system', null));
process.exit(0);
""" % (json.dumps((JS / "pages" / "settingsmenu.js").as_uri()), json.dumps(row))
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("menu/covers", r.stdout)
        self.assertIn("menu/system", r.stdout)


class Reach(unittest.TestCase):
    def test_every_screen_with_a_setting_is_on_a_row(self):
        """The owner once found Covers only by searching (9 Dec 2026): two taps from the menu reach every screen."""
        at = {"%s/%s" % (e["page"], e["tab"]) for e in C.entries()}
        want = {"settings/" + t for t in NOW} | {"library/tagging", "library/names", "library/health", "library/follow", "library/tags", "library/playlist",
                                                      "listeners/people", "listeners/add", "listeners/collections", "settings/people", "settings/security", "settings/sources", "settings/mixes",
                                                      "system/backups", "system/machines", "system/ask"}
        self.assertEqual(want - at, set())

    def test_settings_has_no_row_of_tabs(self):
        app = (JS / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="setlink"', app)
        self.assertNotIn("Settings sections", app)
        self.assertRegex((JS / "pages.js").read_text(encoding="utf-8"), r"(?m)^    menu: true,$")


if __name__ == "__main__":
    unittest.main()
