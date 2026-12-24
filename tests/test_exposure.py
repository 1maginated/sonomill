r"""Exposure settings (1 Dec 2026): the listener page's base path, trusted proxies and forwarded headers, and the raw
dashboard staying off the tailnet unless the owner opts in. Runs a real listener page on 127.0.0.1 with a temporary config;
nothing reaches Navidrome or the network.
    python -m unittest tests.test_exposure -v
"""
import http.client, json, os, sys, threading, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from sonoweb import ndclient, settings as S  # noqa: E402
from test_sonoweb import Temp  # noqa: E402


class BasePathTest(unittest.TestCase):
    def test_normalises(self):
        for raw, want in [("/sonomill", "/sonomill"), ("sonomill/", "/sonomill"), (" /a/b/ ", "/a/b"), ("", ""),
                          ("/", ""), ("//", ""), ("https://evil.example/x", "/sonomill"), ("/a/../b", "/sonomill"),
                          ("/a b", "/sonomill"), ("/music-2.0", "/music-2.0")]:
            self.assertEqual(S.base_path(raw), want, raw)


class TrustTest(Temp):
    def setUp(self):
        super().setUp()
        from sonoweb import server
        self.s = server
        server._NETS.update(key=None, nets=())

    def trust(self, *items):
        self.set_cfg(listener_web={"trusted_proxies": list(items)})

    def test_default_trusts_loopback_only(self):
        self.assertTrue(self.s.is_trusted("127.0.0.1"))
        self.assertTrue(self.s.is_trusted("::1"))
        self.assertTrue(self.s.is_trusted("::ffff:127.0.0.1"))
        self.assertFalse(self.s.is_trusted("172.17.0.1"))
        self.assertFalse(self.s.is_trusted("8.8.8.8"))
        self.assertFalse(self.s.is_trusted("not-an-ip"))

    def test_private_word_and_cidr(self):
        self.trust("private", "203.0.113.0/24", "junk")
        for ip in ("10.1.2.3", "172.18.0.1", "192.168.65.1", "fd00::1", "203.0.113.9"):
            self.assertTrue(self.s.is_trusted(ip), ip)
        self.assertFalse(self.s.is_trusted("100.70.1.1"))

    def test_local_word_reads_the_route_table(self):
        import tempfile
        f = Path(tempfile.mkdtemp(prefix="route-")) / "route"
        f.write_text("Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
                     "eth0\t00000000\t010015AC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
                     "eth0\t000015AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n", encoding="ascii")
        self.assertEqual(self.s._local_subnets(str(f)), ("172.21.0.0/16",))
        self.assertEqual(self.s._local_subnets(str(f) + "-missing"), ())
        with mock.patch.object(self.s, "_local_subnets", return_value=("172.21.0.0/16",)):
            self.trust("local")
            self.assertTrue(self.s.is_trusted("172.21.0.1"))
            self.assertTrue(self.s.is_trusted("127.0.0.1"))
            self.assertFalse(self.s.is_trusted("192.168.1.5"))     # the home LAN is not a proxy

    def test_client_ip(self):
        ip = self.s.client_ip
        self.assertEqual(ip("127.0.0.1", None), "127.0.0.1")
        self.assertEqual(ip("127.0.0.1", "198.51.100.7"), "198.51.100.7")
        # a client that sends its own X-Forwarded-For only controls the left part: the proxy's entry wins
        self.assertEqual(ip("127.0.0.1", "1.1.1.1, 198.51.100.7"), "198.51.100.7")
        # headers from an untrusted peer are ignored
        self.assertEqual(ip("198.51.100.7", "1.1.1.1"), "198.51.100.7")
        self.assertEqual(ip("127.0.0.1", "garbage"), "127.0.0.1")
        self.assertEqual(ip("127.0.0.1", "[2001:db8::5]:443"), "2001:db8::5")
        self.trust("private")
        self.assertEqual(ip("172.18.0.1", "198.51.100.7, 127.0.0.1"), "198.51.100.7")   # proxy chain: Caddy -> Docker


class ServedTest(Temp):
    def setUp(self):
        super().setUp()
        from http.server import ThreadingHTTPServer
        from sonoweb import server
        self.s = server
        server._NETS.update(key=None, nets=())
        server.SESSIONS.clear(); server.FAILS.clear()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.port = self.httpd.server_address[1]

        def fake_login(u, p, base=None, timeout=15):
            if p != "pw":
                raise ndclient.NDError("wrong", 401)
            return {"id": "nd-boss", "username": u, "name": u, "is_admin": True, "salt": "s", "token": "t"}
        self._m = [mock.patch.object(ndclient, "login", side_effect=fake_login),
                   mock.patch.object(server, "uid_for", return_value=None)]
        for m in self._m:
            m.start()

    def tearDown(self):
        for m in self._m:
            m.stop()
        self.httpd.shutdown(); self.httpd.server_close()
        super().tearDown()

    def call(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict({"X-Sonomill": "1", "Content-Type": "application/json"}, **(headers or {}))
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        r.read()
        c.close()
        return r.status, r.getheader("Location"), r.getheader("Set-Cookie")

    def test_default_base_path(self):
        self.assertEqual(self.call("GET", "/sonomill")[:2], (308, "/sonomill/"))
        self.assertEqual(self.call("GET", "/sonomill/")[0], 200)
        self.assertEqual(self.call("GET", "/")[0], 200)

    def test_custom_and_root_base_path(self):
        self.set_cfg(listener_web={"base_path": "/music/page"})
        self.assertEqual(self.call("GET", "/music/page")[:2], (308, "/music/page/"))
        self.assertEqual(self.call("GET", "/music/page/")[0], 200)
        self.set_cfg(listener_web={"base_path": "/"})
        self.assertEqual(self.call("GET", "/")[0], 200)
        self.assertEqual(self.call("GET", "/sonomill")[0], 404)      # the old path is just a missing file now

    def page(self, path, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", path, headers=headers or {})
        r = c.getresponse()
        return r.read().decode("utf-8")

    def test_base_tag(self):
        self.assertIn('<base href="/sonomill/">', self.page("/sonomill/"))
        self.assertIn('<base href="/">', self.page("/"))
        # Tailscale: /sonomill without a slash arrives as "/", and the page still points at /sonomill/
        self.assertIn('<base href="/sonomill/">', self.page("/", {"Host": "pc.tail1234.ts.net"}))
        self.assertIn('<base href="/apps/sono/">', self.page("/", {"X-Forwarded-Prefix": "/apps/sono"}))

    def test_env_wins(self):
        with mock.patch.dict(os.environ, {"SONO_WEB_BASE_PATH": "/x"}):
            S.reset()
            self.assertEqual(self.call("GET", "/x")[:2], (308, "/x/"))

    def test_admin_redirect_keeps_prefix(self):
        # signed out, the Admin tab sends the browser back to the page, under the prefix the browser used
        self.assertEqual(self.call("GET", "/sonomill/admin/")[:2], (303, "/sonomill/?admin"))
        # Tailscale strips the prefix but the host is *.ts.net
        self.assertEqual(self.call("GET", "/admin/", {"Host": "pc.tail1234.ts.net"})[:2], (303, "/sonomill/?admin"))
        # a stripping proxy that says where it mounted the page
        self.assertEqual(self.call("GET", "/admin/", {"X-Forwarded-Prefix": "/apps/sono"})[:2], (303, "/apps/sono/?admin"))
        # but not from an untrusted peer, and never a full URL
        self.set_cfg(listener_web={"trusted_proxies": ["192.0.2.1"]})
        self.s._NETS.update(key=None)
        self.assertEqual(self.call("GET", "/admin/", {"X-Forwarded-Prefix": "/apps/sono"})[:2], (303, "/?admin"))
        self.set_cfg(listener_web={"trusted_proxies": ["loopback"]})
        self.assertEqual(self.call("GET", "/admin/", {"X-Forwarded-Prefix": "https://evil.example"})[:2], (303, "/?admin"))

    def test_secure_cookie_only_from_trusted_proxy(self):
        ck = self.call("POST", "/api/login", {"X-Forwarded-Proto": "https"}, {"username": "boss", "password": "pw"})[2]
        self.assertIn("Secure", ck)
        self.assertNotIn("Secure", self.call("POST", "/api/login", {}, {"username": "boss", "password": "pw"})[2])
        self.set_cfg(listener_web={"trusted_proxies": ["192.0.2.1"]})
        self.s._NETS.update(key=None)
        ck = self.call("POST", "/api/login", {"X-Forwarded-Proto": "https"}, {"username": "boss", "password": "pw"})[2]
        self.assertNotIn("Secure", ck)

    def test_login_limit_is_per_forwarded_client(self):
        self.set_cfg(listener_web={"login_fails_per_10min": 2})
        bad = {"username": "boss", "password": "no"}
        a, b = {"X-Forwarded-For": "198.51.100.1"}, {"X-Forwarded-For": "198.51.100.2"}
        self.assertEqual(self.call("POST", "/api/login", a, bad)[0], 401)
        self.assertEqual(self.call("POST", "/api/login", a, bad)[0], 401)
        self.assertEqual(self.call("POST", "/api/login", a, bad)[0], 429)
        # another listener behind the same proxy is not locked out
        self.assertEqual(self.call("POST", "/api/login", b, {"username": "boss", "password": "pw"})[0], 200)
        # and the first one cannot escape the limit by adding a made-up address in front
        spoof = {"X-Forwarded-For": "9.9.9.9, 198.51.100.1"}
        self.assertEqual(self.call("POST", "/api/login", spoof, bad)[0], 429)


class DashboardTailnetTest(unittest.TestCase):
    def test_opt_in(self):
        sys.path.insert(0, str(ROOT / "dashboard"))
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertIn("_tailnet_opt_in()", src)
        ns = {}
        start = src.index("def _tailnet_opt_in")
        end = src.index("\ndef ", start + 10)
        import json as _j
        exec("import os, json\nfrom pathlib import Path\n__file__ = %r\n" % str(ROOT / "dashboard" / "server.py")
             + src[start:end], ns)
        with mock.patch.dict(os.environ, {"DASH_TAILNET": "1"}):
            self.assertTrue(ns["_tailnet_opt_in"]())
        with mock.patch.dict(os.environ, {"DASH_TAILNET": "0"}):
            self.assertFalse(ns["_tailnet_opt_in"]())
        del _j


if __name__ == "__main__":
    unittest.main()
