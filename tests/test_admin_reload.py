"""An admin page opened before an update offers a reload (16 Dec 2026).

The owner's server installed 0.3.1-beta.12 while Settings > Worker was open, and the tab kept showing the old Pair a
Worker command: the page loads its code once. The status feed now carries the installed version, and the page shows a
Reload pill in its title bar when that differs from the version it was opened with."""
import http.client
import json
import shutil
import subprocess
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
JS = ROOT / "dashboard" / "static" / "app" / "js"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class UpdatedTo(unittest.TestCase):
    def test_only_a_change_from_a_known_version_counts(self):
        script = """
import { updatedTo } from %s;
console.log(JSON.stringify([updatedTo('0.3.1-beta.11', '0.3.1-beta.12'), updatedTo('0.3.1-beta.12', '0.3.1-beta.12'),
  updatedTo('', '0.3.1-beta.12'), updatedTo('0.3.1-beta.12', ''), updatedTo('0.3.1-beta.12', undefined),
  updatedTo(' 0.3.0 ', '0.3.0'), updatedTo('0.3.1-beta.12', '0.3.0')]));
""" % json.dumps((JS / "newversion.js").as_uri())
        out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        # a rollback (beta.12 back to 0.3.0) is a change of code too, so it also asks for a reload
        self.assertEqual(json.loads(out.stdout), ["0.3.1-beta.12", "", "", "", "", "", "0.3.0"])


class Page(unittest.TestCase):
    def setUp(self):
        self.app = (JS / "app.js").read_text(encoding="utf-8")

    def test_the_first_feed_sets_the_page_version(self):
        self.assertIn("if (!bootVersion) bootVersion = d.sonomill || '';", self.app)

    def test_the_title_bar_offers_a_reload(self):
        self.assertIn("const up = updatedTo(bootVersion, f && f.sonomill);", self.app)
        self.assertIn('data-act="reload"', self.app)
        self.assertIn("else if (a === 'reload') location.reload();", self.app)
        self.assertIn("Updated to ${esc(up)}. Reload", self.app)

    def test_the_pill_button_takes_the_page_font_without_raw_colours(self):
        css = (ROOT / "dashboard" / "static" / "app" / "css" / "components.css").read_text(encoding="utf-8")
        line = next(x for x in css.splitlines() if x.startswith("button.pill"))
        self.assertNotRegex(line, r"#[0-9a-fA-F]{3,8}\b|rgb")


class Feed(unittest.TestCase):
    def setUp(self):
        try:
            import server
            server.LOG = server.Path(server.os.devnull)   # not the real dashboard.log of the folder the tests run in
        except Exception as e:                       # the dashboard needs packages this test box may not have
            self.skipTest("dashboard server not importable: %s" % e)
        self.server = server
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def get_feed(self):
        port = self.httpd.server_address[1]
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/api/feed", headers={"Host": "127.0.0.1:%d" % port})
        r = c.getresponse()
        out = json.loads(r.read() or b"{}")
        c.close()
        return r.status, out

    def test_the_feed_carries_the_installed_version(self):
        import updatecheck
        with mock.patch.object(self.server.feedlib, "snapshot", lambda: {"badges": {"events": 2}}), \
                mock.patch.object(updatecheck, "installed", lambda root=None: "0.3.1-beta.12"):
            st, out = self.get_feed()
        self.assertEqual(st, 200)
        self.assertEqual(out, {"badges": {"events": 2}, "sonomill": "0.3.1-beta.12"})

    def test_a_version_that_cant_be_read_is_empty(self):
        import updatecheck

        def broken(root=None):
            raise OSError("gone")
        with mock.patch.object(updatecheck, "installed", broken):
            self.assertEqual(self.server.installed_version(), "")


if __name__ == "__main__":
    unittest.main()
