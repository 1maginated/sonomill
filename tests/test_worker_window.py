r"""The Worker window (14 Dec 2026, roadmap item 41e): worker_self.py on the server, POST /api/worker/self, and
worker/worker-window.pyw on the Worker computer. Temp folders only; the real config.json and token are never touched.
    python -m unittest tests.test_worker_window -v
"""
import importlib.machinery
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from sonomill.worker import pairing as worker_pairing  # noqa: E402
from sonomill.worker import window as S  # noqa: E402
from sonomill.worker import settings as WS  # noqa: E402

_loader = importlib.machinery.SourceFileLoader("worker_window_test", str(ROOT / "worker" / "worker-window.pyw"))
_spec = importlib.util.spec_from_loader("worker_window_test", _loader)
WIN = importlib.util.module_from_spec(_spec)
_loader.exec_module(WIN)

TOKEN = "t" * 64
LAN = "100.101.102.103"


class Server(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        tok = self.tmp / "worker.token"
        tok.write_text(TOKEN + "\n", encoding="utf-8")
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({"music": "D:/Music", "worker": {"cpu_max_pct": 70}}), encoding="utf-8")
        for target, name, value in ((worker_pairing, "token_file", lambda: tok), (WS, "CONFIG", self.cfg),
                                    (WS, "GATE_CFG", self.tmp / "covers-gate.json")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        WS._cache["v"] = None
        self.addCleanup(WS._cache.__setitem__, "v", None)
        S._recent.clear()
        self.addCleanup(S._recent.clear)
        self.freed = []
        from sonomill.worker import free as worker_free      # moved from worker_free.py (20 Dec 2026)
        p = mock.patch.object(worker_free, "free_async", lambda why, log=None: self.freed.append(why))
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch("sonomill.worker.switch.enabled", return_value=True, create=True)
        try:
            p.start()
            self.addCleanup(p.stop)
        except ModuleNotFoundError:
            pass

    def call(self, body, auth="Bearer " + TOKEN, ip=LAN):
        return S.handle(body, auth, ip)

    def test_status_with_the_token(self):
        code, out = self.call({"op": "status"})
        self.assertEqual(code, 200)
        self.assertIn(out["state"], ("on", "outside"))
        self.assertFalse(out["paused"])
        self.assertNotIn(TOKEN, json.dumps(out))

    def test_wrong_or_missing_token_is_refused(self):
        for auth in (None, "", "Bearer wrong", TOKEN, "Bearer " + TOKEN[:-1]):
            code, out = self.call({"op": "pause"}, auth=auth)
            self.assertEqual(code, 401, auth)
        self.assertNotIn("paused_until", json.loads(self.cfg.read_text(encoding="utf-8"))["worker"])

    def test_outside_a_private_network_is_refused(self):
        for ip in ("8.8.8.8", "127.0.0.1", "not an ip"):
            self.assertEqual(self.call({}, ip=ip)[0], 403, ip)

    def test_pause_an_hour_then_resume(self):
        code, out = self.call({"op": "pause", "minutes": 60})
        self.assertEqual(code, 200)
        self.assertTrue(out["paused"])
        self.assertEqual(out["state"], "paused")
        self.assertIn("paused until", out["text"])
        self.assertEqual(len(self.freed), 1)
        self.assertIn("paused_until", json.loads(self.cfg.read_text(encoding="utf-8"))["worker"])
        code, out = self.call({"op": "resume"})
        self.assertEqual(code, 200)
        self.assertFalse(out["paused"])
        blk = json.loads(self.cfg.read_text(encoding="utf-8"))["worker"]
        self.assertNotIn("paused_until", blk)
        self.assertEqual(blk["cpu_max_pct"], 70)

    def test_pause_until_resume(self):
        code, out = self.call({"op": "pause"})
        self.assertEqual(code, 200)
        self.assertIn("until you resume", out["text"])

    def test_bad_requests(self):
        for body in ({"op": "pause", "minutes": 0}, {"op": "pause", "minutes": "60"}, {"op": "pause", "minutes": True},
                     {"op": "delete"}):
            self.assertEqual(self.call(body)[0], 400, body)

    def test_rate_limit(self):
        for _ in range(S.RATE[0]):
            self.call({}, auth="Bearer wrong")
        self.assertEqual(self.call({})[0], 429)

    def test_route_is_wired_and_refuses_the_proxy(self):
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertIn('if route == "/api/worker/self":', src)
        body = src.split("def _worker_self(self):", 1)[1].split("\n    def ", 1)[0]
        self.assertIn("X-Sonomill-Proxy", body)
        self.assertIn("host_allowed", body)
        self.assertIn('self.headers.get("Authorization")', body)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Window(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, cfg, token=TOKEN):
        (self.tmp / "worker.token").write_text(token + "\n", encoding="utf-8")
        cfg.setdefault("token_file", str(self.tmp / "worker.token"))
        (self.tmp / "agent.json").write_text(json.dumps(cfg), encoding="utf-8")
        return self.tmp / "agent.json"

    def test_config_reads_server_and_token(self):
        server, token, problem = WIN.load_config(self.write({"server": "192.168.1.5:4540/"}))
        self.assertEqual((server, token, problem), ("http://192.168.1.5:4540", TOKEN, ""))
        self.assertEqual(WIN.settings_url(server), "http://192.168.1.5:4540/#/settings/worker")

    def test_config_problems_in_plain_words(self):
        self.assertIn("install.ps1", WIN.load_config(self.tmp / "missing.json")[2])
        self.assertIn("-Server", WIN.load_config(self.write({}))[2])
        self.assertIn("Pair it again", WIN.load_config(self.write({"server": "http://h:4540"}, token="short"))[2])

    def test_ask_sends_the_token_and_reads_the_answer(self):
        seen = {}

        def opener(req, timeout):
            seen.update(url=req.full_url, auth=req.get_header("Authorization"), body=json.loads(req.data))
            return _Resp(json.dumps({"ok": True, "state": "paused", "paused": True, "text": "Paused."}).encode())
        out = WIN.ask("http://h:4540", TOKEN, "pause", 60, opener=opener)
        self.assertEqual(seen, {"url": "http://h:4540/api/worker/self", "auth": "Bearer " + TOKEN, "body": {"op": "pause", "minutes": 60}})
        self.assertEqual(WIN.describe(out), ("Paused", "Paused.", True))

    def test_errors_become_sentences(self):
        def refused(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b'{"error": "Pair it again."}'))

        def down(req, timeout):
            raise urllib.error.URLError("timed out")
        self.assertEqual(WIN.ask("http://h", TOKEN, opener=refused), {"error": "Pair it again."})
        head, text, paused = WIN.describe(WIN.ask("http://h", TOKEN, opener=down))
        self.assertEqual(head, "Not connected")
        self.assertIn("Can't reach", text)
        self.assertIsNone(paused)


class Installer(unittest.TestCase):
    def test_installer_copies_the_window_saves_the_server_and_adds_the_shortcut(self):
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("'worker-window.pyw'", ps)
        self.assertIn("$config.server = 'http://{0}:{1}' -f $serverHost, $serverPort", ps)
        self.assertIn("'Sonomill Worker.lnk'", ps)
        un = (ROOT / "worker" / "uninstall.ps1").read_text(encoding="utf-8")
        self.assertIn("'Sonomill Worker.lnk'", un)

class WindowThroughThePage(unittest.TestCase):
    """16 Dec 2026: a Worker paired with the page's https address asks there, and Open Settings opens the Admin tab."""
    def test_settings_open_the_admin_tab_on_the_page_address(self):
        self.assertEqual(WIN.settings_url("https://desktop-b9654ov.tail288c26.ts.net/sonomill"),
                         "https://desktop-b9654ov.tail288c26.ts.net/sonomill/admin/#/settings/worker")
        self.assertEqual(WIN.settings_url("http://192.168.1.5:4540"), "http://192.168.1.5:4540/#/settings/worker")

    def test_the_window_sends_the_header_the_page_asks_for(self):
        seen = {}

        def opener(req, timeout):
            seen.update(url=req.full_url, sono=req.get_header("X-sonomill"))
            return _Resp(json.dumps({"ok": True, "state": "free", "text": "Free."}).encode())
        WIN.ask("https://desktop-b9654ov.tail288c26.ts.net/sonomill", TOKEN, opener=opener)
        self.assertEqual(seen, {"url": "https://desktop-b9654ov.tail288c26.ts.net/sonomill/api/worker/self", "sono": "1"})

    def test_the_installer_saves_the_page_address_for_the_window(self):
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("if ($base) { $config.server = $base } elseif ($serverHost)", ps)
        self.assertIn("$pairUrl = ''; $base = ''", ps)


if __name__ == "__main__":
    unittest.main()
