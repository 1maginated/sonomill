"""16 Dec 2026 (owner's real run): a Worker's installer pairs through the listener page's address.

install.ps1 -Server desktop-...ts.net:4540 timed out, because the dashboard listens on the server PC only and the owner
opens Sonomill through Tailscale Serve (https://<pc>.ts.net/sonomill). Now Settings > Worker shows that https address and
the installer posts to <address>/api/worker/pair on the listener page, which passes the pairing on to the dashboard
(adminproxy.pair) with the Worker's address as Tailscale Serve reports it. Never over Funnel.
    python -m unittest tests.test_worker_pair_listener -v
"""
import http.client
import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_sonoweb import Temp  # noqa: E402
from sonoweb import adminproxy  # noqa: E402


class ListenerPairRoute(Temp):
    def setUp(self):
        super().setUp()
        from sonoweb import server
        self.server = server
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.seen = []
        self.answer = (200, {"ok": True, "token": "t" * 43, "address": "100.73.221.87", "port": 8189})

        def fake(payload, client, port=None, timeout=20):
            self.seen.append((payload, client))
            return self.answer
        p = mock.patch.object(adminproxy, "pair", fake)
        p.start()
        self.addCleanup(p.stop)

    def post(self, body, headers=None, sonomill=True):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        h = {"Content-Type": "application/json"}
        if sonomill:
            h["X-Sonomill"] = "1"
        h.update(headers or {})
        c.request("POST", "/api/worker/pair", body=json.dumps(body).encode(), headers=h)
        r = c.getresponse()
        out = json.loads(r.read() or b"{}")
        c.close()
        return r.status, out

    BODY = {"code": "K7QM-3XRD", "port": 8189, "address": "100.73.221.87", "name": "LAPTOP", "profile": "laptop"}
    SERVE = {"X-Forwarded-For": "100.73.221.87", "Tailscale-User-Login": "owner@example.com"}

    def test_passes_the_pairing_on_with_the_workers_tailscale_address(self):
        st, out = self.post(dict(self.BODY, extra="dropped"), self.SERVE)
        self.assertEqual(st, 200)
        self.assertEqual(out["token"], "t" * 43)
        self.assertEqual(self.seen, [(self.BODY, "100.73.221.87")])

    def test_never_over_funnel(self):
        st, out = self.post(self.BODY, dict(self.SERVE, **{"Tailscale-Funnel-Request": "?1"}))
        self.assertEqual(st, 403)
        self.assertNotIn("token", out)
        self.assertEqual(self.seen, [])

    def test_needs_the_sonomill_header(self):
        self.assertEqual(self.post(self.BODY, self.SERVE, sonomill=False)[0], 403)
        self.assertEqual(self.seen, [])

    def test_a_refusal_from_the_dashboard_comes_back_as_it_is(self):
        self.answer = (401, {"error": "That code didn't work. Make a new one in Settings > Worker on the server and try again."})
        st, out = self.post(self.BODY, self.SERVE)
        self.assertEqual(st, 401)
        self.assertIn("That code didn't work", out["error"])

    def test_dashboard_not_running(self):
        self.answer = (502, {"error": "The Sonomill dashboard isn't running on the server, so pairing can't finish. Start it and try again."})
        st, out = self.post(self.BODY, self.SERVE)
        self.assertEqual(st, 502)
        self.assertIn("isn't running", out["error"])


if __name__ == "__main__":
    unittest.main()
