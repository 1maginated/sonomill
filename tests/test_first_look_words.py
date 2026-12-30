"""What a new admin reads on the dashboard (roadmap 86f, 25 Dec 2026): names that match the page, no commands only a developer can run.
    python -m unittest tests.test_first_look_words -v
"""
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from panels import navidrome as N, tasks as T  # noqa: E402
from sonomill.core import ndread  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js"


class Words(unittest.TestCase):
    def test_the_switch_has_the_name_its_card_shows(self):
        name = "Write tags into songs Sonomill didn"
        self.assertIn(name, (JS / "pages" / "library.js").read_text(encoding="utf-8"))
        for f in (JS / "pages" / "tidynames.js", ROOT / "dashboard/panels/tidy_names.py", ROOT / "sonomill/ops/rename_apply.py"):
            text = f.read_text(encoding="utf-8")
            self.assertIn(name, text, f.name)
            self.assertNotIn("Songs you already have", text, f.name)

    def test_one_name_for_services_and_keys(self):
        for folder in (JS, ROOT / "dashboard" / "panels", ROOT / "sonomill"):
            for f in [*folder.rglob("*.js"), *folder.rglob("*.py")]:
                self.assertIsNone(re.search(r"Services (&|&amp;) keys", f.read_text(encoding="utf-8")), f)

    def test_no_scheduler_says_the_command_every_install_has(self):
        with mock.patch("sonomill.ops.scheduler.read_status", return_value=None):
            text = T._builtin()["blocks"][0]["text"]
        self.assertIn("`sonomill run`", text)
        self.assertNotIn(".py", text)


class Songs(unittest.TestCase):
    def test_every_format_in_every_library_counts_and_missing_ones_do_not(self):
        with tempfile.TemporaryDirectory() as t:
            db = Path(t) / "nd.db"
            con = sqlite3.connect(db)
            con.executescript("create table media_file (id text, path text, missing int); insert into media_file values ('1', 'a.flac', 0), ('2', 'b.mp3', 0), ('3', 'c.mp3', 1);")
            con.close()
            with mock.patch.object(ndread, "connect", lambda *a, **k: sqlite3.connect(db)):
                self.assertEqual(N._songs(), 2)
        with mock.patch.object(ndread, "connect", side_effect=OSError("no database")), mock.patch.object(N.c, "count_files", return_value=7):
            self.assertEqual(N._songs(), 7)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def js(self, name, code):
        pre = "globalThis.document = {addEventListener(){}, documentElement: {dataset: {}}, querySelector(){return null}}; globalThis.localStorage = {getItem(){return null}, setItem(){}}; globalThis.location = {hash: ''}; globalThis.matchMedia = () => ({matches: false, addEventListener(){}}); globalThis.addEventListener = () => {};\n"
        r = subprocess.run(["node", "--input-type=module", "-e", pre + "const P = await import(%s);\nconsole.log(JSON.stringify(%s)); process.exit(0);" % (json.dumps((JS / name).as_uri()), code)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_a_command_in_a_panels_text_is_set_as_one(self):
        self.assertIn("Start it with <code>sonomill run</code>, &lt;b&gt;", self.js("blocks/text.js", "P.default({text: 'Start it with `sonomill run`, <b>'})"))

    def test_checks_have_names_a_person_would_use(self):
        a, b = self.js("ui/sections.js", "[P.checkRow({name: 'listener isolation', level: 'ok'}), P.checkRow({name: 'listener u2', level: 'ok'})]")
        self.assertIn("Listeners kept apart", a)
        self.assertIn("Listener u2", b)

    def test_the_technical_part_is_under_the_short_line(self):
        """30 Dec 2026: a check says what to do in one line; why, and the commands, are under it where there is room."""
        row = "{name: 'direct link', level: 'warn', text: 'Enter the port.', detail: 'Port 1 <b>'}"
        alone, link = self.js("ui/sections.js", "[P.checkRow(%s), P.checkRow(%s, '#/system/backups')]" % (row, row))
        self.assertIn('Enter the port.<span class="ck-d">Port 1 &lt;b&gt;</span>', alone)
        self.assertNotIn("Port 1", link)


if __name__ == "__main__":
    unittest.main()
