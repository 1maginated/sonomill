r"""Cleanup stage 2: the owner's own panels live in a private folder the repo ignores (local/panels next to the app), and
the dashboard loads them like any other panel but never shows them to an admin who comes through the listener page."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))

PANEL = '''ID = "my_lab"
TITLE = "My lab"
def get():
    return {"status": "ok", "summary": "private"}
'''


class LocalPanels(unittest.TestCase):
    def setUp(self):
        import server
        server.LOG = server.Path(server.os.devnull)   # not the real dashboard.log of the folder the tests run in
        self.server = server
        self.tmp = Path(tempfile.mkdtemp(prefix="localpanels-"))
        (self.tmp / "my_lab.py").write_text(PANEL, encoding="utf-8")
        (self.tmp / "_draft.py").write_text("raise SystemExit", encoding="utf-8")
        self._p = mock.patch.object(server, "LOCAL_PANELS", self.tmp)
        self._p.start()

    def tearDown(self):
        self._p.stop()

    def test_local_panel_loads_and_is_marked_local(self):
        ps = {p["id"]: p for p in self.server.load_panels()}
        self.assertIn("my_lab", ps)
        self.assertTrue(ps["my_lab"]["local"])
        self.assertFalse(ps["activity"]["local"])
        self.assertNotIn("_draft", ps)

    def test_local_panels_are_hidden_from_the_admin_tab(self):
        self.assertIn("my_lab", self.server.hidden_panels())
        self.assertEqual(self.server.strip_hidden({"events": [{"source": "my_lab"}, {"source": "activity"}]}),
                         {"events": [{"source": "activity"}]})

    def test_missing_folder_is_fine(self):
        with mock.patch.object(self.server, "LOCAL_PANELS", self.tmp / "nope"):
            self.assertNotIn("my_lab", {p["id"] for p in self.server.load_panels()})

    def test_proxied_request_for_a_local_panel_is_refused(self):
        tok = self.tmp / "proxy.token"
        tok.write_text("T" * 43, encoding="ascii")
        with mock.patch.object(self.server, "PROXY_TOKEN", tok):
            self.server._ptok.update(mt=None, v=None)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                req = urllib.request.Request("http://127.0.0.1:%d/api/panel/my_lab" % httpd.server_address[1],
                                             headers={"X-Sonomill-Proxy": "T" * 43, "X-Sonomill-User": "boss"})
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(req, timeout=10)
                self.assertEqual(e.exception.code, 403)
                self.assertIn("only opens on the server PC", json.loads(e.exception.read())["error"])
            finally:
                httpd.shutdown()
                self.server._ptok.update(mt=None, v=None)


class NoWorkbenchInTheRepo(unittest.TestCase):
    def test_owner_experiments_are_not_shipped(self):
        for name in ("covers_rect", "covers_redo", "covers_v7", "inset_rest", "model_bench", "design_lab"):
            self.assertFalse((ROOT / "dashboard" / "panels" / (name + ".py")).exists(), name)

    def test_local_folder_is_ignored_by_git(self):
        self.assertIn("/local/", (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())


if __name__ == "__main__":
    unittest.main()
