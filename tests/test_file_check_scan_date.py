r"""File check shows the last scan as a date, not Unix seconds (server session, 21 Dec 2026: "Last scan: 1797646766").
util.js stamp() is run in Node with TZ=UTC. python -m unittest tests.test_file_check_scan_date -v
"""
import os, shutil, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UTIL = ROOT / "dashboard" / "static" / "app" / "js" / "util.js"


@unittest.skipUnless(shutil.which("node"), "needs Node")
class Stamp(unittest.TestCase):
    def run_js(self, expr):
        code = "import(%r).then(m => console.log(JSON.stringify(%s)))" % (UTIL.as_uri(), expr)
        out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True,
                             env=dict(os.environ, TZ="UTC"), timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def test_unix_seconds_iso_and_junk(self):
        self.assertEqual(self.run_js("[m.stamp(1797646766), m.stamp('1797646766'), m.stamp('2026-12-19T14:06:00Z'),"
                                     " m.stamp(''), m.stamp(null), m.stamp('soon')]"),
                         '["2026-12-19 02:19","2026-12-19 02:19","2026-12-19 14:06","","",""]')

    def test_file_check_uses_it(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "libraryhealth.js").read_text(encoding="utf-8")
        self.assertIn("Last scan: ${esc(stamp(d.at))}", js)


if __name__ == "__main__":
    unittest.main()
