"""System > Machines (roadmap 86, 24 Dec 2026): what an admin opens the page to do comes first, and a server without a
Worker computer shows one line about it, not two cards with nothing in them."""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import _fixtures  # noqa: F401 (puts the app on the path)

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "dashboard" / "static" / "app" / "js"
NODE = shutil.which("node")


class Order(unittest.TestCase):
    def setUp(self):
        src = (JS / "pages" / "system.js").read_text(encoding="utf-8")
        self.page = src[src.index("function machines(root)"):src.index("/* ---------------- Backups")]

    def test_restart_and_stop_are_the_first_card(self):
        ids = re.findall(r"section\(\{ id: '(\w+)'", self.page)
        self.assertEqual(ids[0], "rst")
        self.assertEqual(ids.count("rst"), 1)
        first = self.page[self.page.index("id: 'rst'"):self.page.index("id: 'srv'")]
        self.assertIn("cls: 'full'", first)
        self.assertIn("panel: 'restart'", first)          # the buttons reach dashboard/panels/restart.py, which asks first


@unittest.skipUnless(NODE, "node is not installed")
class Card(unittest.TestCase):
    def html(self, res):
        code = ("import(%s).then(m => process.stdout.write(m.powerHtml(JSON.parse(process.argv[1]))))"
                ".catch(e => { console.error(e); process.exit(1); });" % json.dumps((JS / "pages" / "system.js").as_uri()))
        pre = ("const el = () => ({ style: {}, dataset: {}, classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, append() {}, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] });"
               "globalThis.window = globalThis; globalThis.addEventListener = () => {};"
               "globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });"
               "globalThis.localStorage = { getItem: () => null, setItem() {} };"
               "globalThis.document = Object.assign(el(), { createElement: el, documentElement: el(), body: el(), getElementById: () => null });")
        p = subprocess.run([NODE, "-e", pre + code, json.dumps(res)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        return p.stdout

    def test_words_then_buttons(self):
        out = self.html({"blocks": [{"type": "text", "text": "Restarts within a minute."},
                                    {"type": "actions", "items": [{"id": "restart", "label": "Restart Sonomill"}, {"id": "stop", "label": "Stop Sonomill"}]}]})
        self.assertLess(out.index("Restarts within"), out.index('data-act-id="restart"'))
        self.assertLess(out.index('data-act-id="restart"'), out.index('data-act-id="stop"'))

    def test_by_hand_shows_the_reason_and_no_button(self):
        out = self.html({"blocks": [{"type": "text", "text": "Inside Docker, restart from the host."}]})
        self.assertIn("restart from the host", out)
        self.assertNotIn("<button", out)
        self.assertEqual(self.html({}), "")


class NoWorker(unittest.TestCase):
    def test_the_panel_says_there_is_none(self):
        from sonomill.worker import switch
        spec = importlib.util.spec_from_file_location("laptop_panel_test86", ROOT / "dashboard" / "panels" / "laptop.py")
        P = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "path", [str(ROOT / "dashboard")] + sys.path):
            spec.loader.exec_module(P)
        with mock.patch.object(switch, "configured", return_value=False):
            r = P.get()
        self.assertTrue(r["data"]["none"])
        page = (JS / "pages" / "system.js").read_text(encoding="utf-8")
        self.assertIn("r.data.none", page)
        self.assertIn("#/settings/worker", page)


if __name__ == "__main__":
    unittest.main()
