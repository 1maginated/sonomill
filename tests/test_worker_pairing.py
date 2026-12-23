"""Worker pairing (14 Dec 2026, roadmap item 37): a short one-time code instead of copying the token by hand.
worker_pairing.py, the dashboard route POST /api/worker/pair, the Worker panel's actions and the installer's new options."""
import http.client
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from sonomill.worker import pairing as W  # noqa: E402

LAN = "192.168.1.20"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({"music": "D:/Music", "laptop_ip": "127.0.0.1"}), encoding="utf-8")
        tok = self.tmp / "worker" / "worker.token"
        for name, fn in (("_nav", lambda: self.tmp), ("_config_file", lambda: self.cfg), ("token_file", lambda: tok)):
            p = mock.patch.object(W, name, fn)
            p.start()
            self.addCleanup(p.stop)
        W._recent.clear()
        self.addCleanup(W._recent.clear)
        self.token = tok

    def config(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))


class Codes(Base):
    def test_code_shape_and_only_a_hash_is_kept(self):
        code, expires = W.start(now=1000)
        self.assertRegex(code, r"^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")
        self.assertEqual(expires, 1000 + W.TTL)
        saved = W.state_file().read_text(encoding="utf-8")
        self.assertNotIn(code, saved)
        self.assertNotIn(code.replace("-", ""), saved)
        self.assertTrue(W.status(now=1001)["waiting"])
        self.assertFalse(W.status(now=1000 + W.TTL + 1)["waiting"])

    def test_pairing_creates_the_token_and_remembers_the_worker(self):
        code, _ = W.start(now=1000)
        st, out = W.redeem(code.lower().replace("-", " "), LAN, 8190, name="LAPTOP-1", profile="laptop", now=1010)
        self.assertEqual(st, 200)
        self.assertEqual(out["address"], LAN)
        self.assertEqual(out["port"], 8190)
        self.assertEqual(out["token"], self.token.read_text(encoding="utf-8").strip())
        self.assertGreaterEqual(len(out["token"]), 40)
        c = self.config()
        self.assertEqual((c["laptop_ip"], c["laptop_agent_port"]), (LAN, "8190"))
        self.assertEqual(c["worker"]["profile"], "laptop")
        self.assertEqual(c["music"], "D:/Music")
        last = W.status(now=1011)["last"]
        self.assertEqual((last["name"], last["address"], last["port"]), ("LAPTOP-1", LAN, 8190))
        self.assertFalse(W.status(now=1011)["waiting"])

    def test_existing_token_is_kept(self):
        self.token.parent.mkdir(parents=True)
        self.token.write_text("K" * 64 + "\n", encoding="utf-8")
        code, _ = W.start(now=1000)
        st, out = W.redeem(code, LAN, 8189, now=1001)
        self.assertEqual((st, out["token"]), (200, "K" * 64))

    def test_code_works_once(self):
        code, _ = W.start(now=1000)
        self.assertEqual(W.redeem(code, LAN, 8189, now=1001)[0], 200)
        self.assertEqual(W.redeem(code, LAN, 8189, now=1002)[0], 401)

    def test_expired_code(self):
        code, _ = W.start(now=1000)
        self.assertEqual(W.redeem(code, LAN, 8189, now=1000 + W.TTL + 1)[0], 401)

    def test_five_wrong_tries_burn_the_code(self):
        code, _ = W.start(now=1000)
        for i in range(W.MAX_TRIES):
            self.assertEqual(W.redeem("AAAA-AAAA", LAN, 8189, now=1001 + i)[0], 401)
        self.assertEqual(W.redeem(code, LAN, 8189, now=1010)[0], 401)
        self.assertFalse(self.token.exists())
        self.assertEqual(self.config()["laptop_ip"], "127.0.0.1")

    def test_cancel(self):
        code, _ = W.start(now=1000)
        W.cancel()
        self.assertEqual(W.redeem(code, LAN, 8189, now=1001)[0], 401)

    def test_new_code_replaces_the_old_one(self):
        old, _ = W.start(now=1000)
        new, _ = W.start(now=1001)
        self.assertEqual(W.redeem(old, LAN, 8189, now=1002)[0], 401)
        self.assertEqual(W.redeem(new, LAN, 8189, now=1003)[0], 200)

    def test_only_private_addresses(self):
        code, _ = W.start(now=1000)
        for ip in ("8.8.8.8", "127.0.0.1", "169.254.1.1", "::1", "nonsense"):
            self.assertEqual(W.redeem(code, ip, 8189, now=1001)[0], 403, ip)
        self.assertEqual(W.redeem(code, "100.101.102.103", 8189, now=1002)[0], 200)

    def test_reported_address_wins_when_private(self):
        code, _ = W.start(now=1000)
        st, out = W.redeem(code, "172.17.0.1", 8189, address="100.70.1.2", now=1001)    # Docker gateway, Worker on Tailscale
        self.assertEqual(out["address"], "100.70.1.2")
        code, _ = W.start(now=1002)
        st, out = W.redeem(code, LAN, 8189, address="8.8.8.8", now=1003)
        self.assertEqual(out["address"], LAN)

    def test_bad_port(self):
        code, _ = W.start(now=1000)
        self.assertEqual(W.redeem(code, LAN, 80, now=1001)[0], 400)
        self.assertEqual(W.redeem(code, LAN, "x", now=1002)[0], 400)
        self.assertEqual(W.redeem(code, LAN, 8189, now=1003)[0], 200)        # a bad port doesn't use up the code

    def test_rate_limit(self):
        W.start(now=1000)
        codes = [W.redeem("BBBB-BBBB", LAN, 8189, now=1001)[0] for _ in range(W.RATE[0] + 1)]
        self.assertEqual(codes[-1], 429)
        W._recent.clear()

    def test_laptop_ctl_reads_the_paired_port(self):
        from sonomill.worker import client as laptop_ctl
        import sonopaths
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.dict(sonopaths.CFG, {"laptop_agent_port": "8190"}):
            os.environ.pop("LAPTOP_AGENT_PORT", None)
            self.assertEqual(laptop_ctl._configured_port("LAPTOP_AGENT_PORT"), 8190)
            os.environ["LAPTOP_AGENT_PORT"] = "8191"
            try:
                self.assertEqual(laptop_ctl._configured_port("LAPTOP_AGENT_PORT"), 8191)
            finally:
                os.environ.pop("LAPTOP_AGENT_PORT", None)


class _Confirm(Exception):
    pass


class Ctx:
    user = "owner"

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, msg):
        pass


class Panel(Base):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("panel_worker_pair_test", ROOT / "dashboard" / "panels" / "worker.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)

    def test_start_shows_the_code_once_and_cancel(self):
        code, out = self.P.act("pair_start", {}, Ctx())
        self.assertEqual(code, 200)
        self.assertRegex(out["code"], r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")
        self.assertEqual(out["minutes"], 10)
        self.assertTrue(W.status()["waiting"])
        self.assertEqual(self.P.act("pair_cancel", {}, Ctx())[0], 200)
        self.assertFalse(W.status()["waiting"])

    def test_the_page_gets_the_dashboard_port(self):
        """16 Dec 2026: the command on the page needs the port the installer talks to (DASH_PORT, else 4540)."""
        with mock.patch.dict(os.environ, {"DASH_PORT": "4600"}):
            self.assertEqual(self.P.pair_port(), 4600)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DASH_PORT", None)
            self.assertEqual(self.P.pair_port(), 4540)
        with mock.patch.dict(os.environ, {"DASH_PORT": "junk"}):
            self.assertEqual(self.P.pair_port(), 4540)


class PairCommand(unittest.TestCase):
    """16 Dec 2026 (Milique): Pair a Worker showed "-Server <this server>:4540" whenever the page was not opened on port
    4540, as through the https Tailscale address, so the copied command failed. Now it names the page's own address."""
    JS = ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "workersettings.js"

    def test_no_placeholder_for_a_real_address(self):
        js = self.JS.read_text(encoding="utf-8")
        self.assertNotIn("'<this server>:4540'", js)
        self.assertIn("pair_port", js)

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_helper_names_the_page_address_and_port(self):
        js = self.JS.read_text(encoding="utf-8")
        helper = re.search(r"// pairserver:start.*?// pairserver:end", js, re.S)
        self.assertIsNotNone(helper, "workersettings.js marks the helper with // pairserver:start and // pairserver:end")
        script = helper.group(0) + r"""
console.log(JSON.stringify([
  pairServer('my-pc.tail1234.ts.net', 4540), pairServer('192.168.1.5', 4600), pairServer('localhost', 4540),
  pairServer('127.0.0.1', 4540), pairServer('[::1]', 4540), pairServer('', 4540), pairServer('box.lan', undefined),
  pairServer('my-pc.tail1234.ts.net', 4540, 'https://my-pc.tail1234.ts.net', '/sonomill/'),
  pairServer('100.64.0.19', 4540, 'http://100.64.0.19:8090', '/'),
  pairServer('localhost', 4540, 'http://localhost:8090', '/sonomill/')]));
"""
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout), ["my-pc.tail1234.ts.net:4540", "192.168.1.5:4600", None, None,
                                                  None, None, "box.lan:4540",
                                                  "https://my-pc.tail1234.ts.net/sonomill",
                                                  "http://100.64.0.19:8090", None])

    def test_page_passes_the_admin_tab_address(self):
        js = self.JS.read_text(encoding="utf-8")
        self.assertIn("pairServer(location.hostname, port, location.origin, (globalThis.SONO_ADMIN || {}).home)", js)


class Route(Base):
    def setUp(self):
        super().setUp()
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

    def post(self, body, headers=None):
        port = self.httpd.server_address[1]
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        h = {"Host": "127.0.0.1:%d" % port, "Content-Type": "application/json"}
        h.update(headers or {})
        c.request("POST", "/api/worker/pair", body=json.dumps(body).encode(), headers=h)
        r = c.getresponse()
        out = json.loads(r.read() or b"{}")
        c.close()
        return r.status, out

    def test_route_reaches_pairing_without_the_dashboard_header(self):
        seen = {}

        def fake(code, ip, port, name, profile, address):
            seen.update(code=code, ip=ip, port=port, name=name, profile=profile, address=address)
            return 200, {"ok": True}
        with mock.patch.object(W, "redeem", fake):
            st, out = self.post({"code": "K7QM-3XRD", "port": 8190, "name": "L", "profile": "laptop", "address": LAN})
        self.assertEqual(st, 200)
        self.assertEqual(seen, {"code": "K7QM-3XRD", "ip": "127.0.0.1", "port": 8190, "name": "L", "profile": "laptop",
                                "address": LAN})

    def test_loopback_is_refused_for_real(self):
        code, _ = W.start()
        st, out = self.post({"code": code, "port": 8190})
        self.assertEqual(st, 403)
        self.assertNotIn("token", out)

    def _proxy_token(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        f = Path(tmp.name) / "proxy.token"
        f.write_text("P" * 43, encoding="ascii")
        patch = mock.patch.object(self.server, "PROXY_TOKEN", f)
        patch.start()
        self.addCleanup(patch.stop)
        self.server._ptok.update(mt=None, v=None)
        self.addCleanup(self.server._ptok.update, mt=None, v=None)
        return "P" * 43

    def test_the_listener_page_passes_a_pairing_on_with_the_workers_address(self):
        """16 Dec 2026: the installer pairs through the listener page (adminproxy.pair) when port 4540 isn't reachable."""
        tok = self._proxy_token()
        seen = {}

        def fake(code, ip, port, name, profile, address):
            seen.update(ip=ip, code=code)
            return 200, {"ok": True, "token": "t" * 43}
        with mock.patch.object(W, "redeem", fake):
            st, out = self.post({"code": "K7QM-3XRD", "port": 8190}, {"X-Sonomill-Proxy": tok, "X-Sonomill-Pair": "100.64.0.87"})
        self.assertEqual(st, 200)
        self.assertEqual(seen, {"ip": "100.64.0.87", "code": "K7QM-3XRD"})

    def test_adminproxy_pair_reaches_the_dashboard(self):
        tok = self._proxy_token()
        from sonoweb import adminproxy
        seen = {}

        def fake(code, ip, port, name, profile, address):
            seen.update(ip=ip, port=port, address=address)
            return 200, {"ok": True, "token": "t" * 43}
        with mock.patch.object(W, "redeem", fake), mock.patch.object(adminproxy, "token", lambda: tok):
            st, out = adminproxy.pair({"code": "K7QM-3XRD", "port": 8190, "address": LAN}, "100.64.0.87",
                                      port=self.httpd.server_address[1])
        self.assertEqual((st, out.get("ok")), (200, True))
        self.assertEqual(seen, {"ip": "100.64.0.87", "port": 8190, "address": LAN})

    def test_a_pairing_header_needs_a_valid_token_and_an_address(self):
        tok = self._proxy_token()
        with mock.patch.object(W, "redeem", lambda *a: (200, {"token": "x"})):
            st, out = self.post({"code": "K7QM-3XRD", "port": 8190}, {"X-Sonomill-Proxy": "Q" * 43, "X-Sonomill-Pair": LAN})
            self.assertEqual(st, 403)
            self.assertNotIn("token", out)
            st, out = self.post({"code": "K7QM-3XRD", "port": 8190}, {"X-Sonomill-Proxy": tok, "X-Sonomill-Pair": "not-an-ip"})
            self.assertEqual(st, 400)
            self.assertNotIn("token", out)

    def test_the_admin_tab_proxy_never_passes_the_pairing_header(self):
        from sonoweb import adminproxy
        self.assertNotIn(adminproxy.PAIR_HEADER, adminproxy.PASS_REQ)
        self.assertEqual(adminproxy.PAIR_HEADER, self.server.PAIR_HEADER)

    def test_never_through_the_listener_proxy(self):
        with mock.patch.object(W, "redeem", lambda *a: (200, {"token": "x"})):
            st, out = self.post({"code": "K7QM-3XRD", "port": 8190}, {"X-Sonomill-Proxy": "T" * 43})
        self.assertEqual(st, 403)
        self.assertNotIn("token", out)


    def test_the_worker_window_is_passed_on_the_same_way(self):
        """16 Dec 2026: the Worker window asks through the listener page too (adminproxy.worker_self): the Worker's own
        token goes with it, and the dashboard sees the Worker's address, not the listener page's."""
        tok = self._proxy_token()
        from sonoweb import adminproxy
        from sonomill.worker import window as worker_self
        seen = {}

        def fake(body, auth, client, log):
            seen.update(body=body, auth=auth, client=client)
            return 200, {"ok": True, "state": "free"}
        with mock.patch.object(worker_self, "handle", fake), mock.patch.object(adminproxy, "token", lambda: tok):
            st, out = adminproxy.worker_self({"op": "status"}, "100.64.0.87", "Bearer " + "w" * 43,
                                             port=self.httpd.server_address[1])
            self.assertEqual((st, out.get("state")), (200, "free"))
            self.assertEqual(seen, {"body": {"op": "status"}, "auth": "Bearer " + "w" * 43, "client": "100.64.0.87"})
        with mock.patch.object(worker_self, "handle", fake), mock.patch.object(adminproxy, "token", lambda: "Q" * 43):
            st, _ = adminproxy.worker_self({"op": "status"}, LAN, "Bearer x", port=self.httpd.server_address[1])
        self.assertEqual(st, 403)

    def test_only_the_two_worker_routes_are_passed_on(self):
        from sonoweb import adminproxy
        with self.assertRaises(ValueError):
            adminproxy.worker("/api/action/sync/run", {}, LAN)

class Installer(unittest.TestCase):
    def test_installer_pairs_with_a_code_and_adds_the_firewall_rule(self):
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("[string] $Server = ''", ps)
        self.assertIn("/api/worker/pair", ps)
        self.assertIn("Read-Host 'Pairing code", ps)
        self.assertIn("Find-NetRoute", ps)
        self.assertIn("New-NetFirewallRule -DisplayName $ruleName", ps)
        self.assertIn("-RemoteAddress $serverIp.ToString()", ps)
        self.assertIn("python_embeded\\python.exe", ps)
        self.assertNotIn("Write-Output $token", ps)
        self.assertNotIn("Write-Output \"$token", ps)

    def test_installer_takes_the_page_address_and_says_when_it_cant_reach_it(self):
        """16 Dec 2026 (owner's real run): -Server https://host/sonomill pairs through the listener page; a timeout says what to check."""
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("if ($raw -match '^https?://')", ps)
        self.assertIn("-replace '/admin(/.*)?$', ''", ps)
        self.assertIn("$pairUrl = $base + '/api/worker/pair'", ps)
        self.assertIn("'X-Sonomill' = '1'", ps)
        self.assertIn("Couldn't reach the Sonomill server at", ps)

    def test_a_bare_host_falls_back_to_the_page_address(self):
        """16 Dec 2026 (owner's run on beta.13): -Server host.ts.net:4540 timed out because the dashboard listens on the
        server PC only. With no https:// given, the installer tries https://<host>/sonomill (Tailscale Serve) next, and a
        Worker that pairs there keeps that address for its window."""
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("if (-not $base) { $tries += @{ url = ('https://{0}/sonomill/api/worker/pair' -f $serverHost)", ps)
        self.assertIn("base = ('https://{0}/sonomill' -f $serverHost)", ps)
        i = ps.index("foreach ($t in $tries)")
        loop = ps[i:ps.index("$token = [string]$paired.token")]
        self.assertIn("$base = $t.base", loop)
        self.assertIn("continue", loop)                               # no answer at all: try the next address
        self.assertIn("Fail \"Pairing didn't work: $why\"", loop)      # an answer from Sonomill (wrong code): stop there
        self.assertIn("$unreached -join ' or '", ps)
        self.assertLess(ps.index("$token = [string]$paired.token"), ps.index("if ($base) { $config.server = $base }"))

    @unittest.skipUnless(shutil.which("pwsh") or shutil.which("powershell"), "needs PowerShell (runs on the Windows CI job)")
    def test_worker_scripts_parse(self):
        """The installer is only read as text on Linux; on Windows, PowerShell's own parser checks every Worker script."""
        exe = shutil.which("pwsh") or shutil.which("powershell")
        for path in sorted((ROOT / "worker").glob("*.ps1")):
            cmd = ("$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e); "
                   "if ($e.Count) { $e | ForEach-Object { $_.Message }; exit 1 }" % str(path).replace("'", "''"))
            r = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", cmd],
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, path.name + ": " + r.stdout + r.stderr)

    def test_worker_page_has_the_pair_section(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "workersettings.js").read_text(encoding="utf-8")
        self.assertIn("URL_ACT('pair_start')", js)
        self.assertIn("-Server", js)


if __name__ == "__main__":
    unittest.main()
