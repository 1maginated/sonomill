"""The new settings menu as a preview (24 Dec 2026, roadmap 78b): 15 rows in five groups, each setting in exactly one of them.

Nothing moves until the owner has seen it: today's 18 tabs keep their addresses, and a setting opens on the screen it is on today."""
import json
import re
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
                                             "Bandcamp downloads", "Pair a Worker", "Write tags into songs Sonomill didn't add")},
                         {"YouTube sign-in": "sources", "Two-step sign-in for admins": "security", "Stay signed in for": "security", "Backup location": "storage",
                          "Lidarr address": "services", "Phone alerts (ntfy) address": "notifications", "Time zone": "system", "Who can request songs": "people",
                          "Discovery looks on Bandcamp": "mixes", "Bandcamp downloads": "sources", "Pair a Worker": "ai",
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

    def test_todays_tabs_all_stay(self):
        src = (JS / "pages.js").read_text(encoding="utf-8")
        tabs = re.search(r"^  settings: \{.*?tabs: \[(.*?)\],\n  \}", src, re.M | re.S).group(1)
        self.assertEqual(len(re.findall(r"id: '", tabs)), 19)          # the 18 of before and the preview


if __name__ == "__main__":
    unittest.main()
