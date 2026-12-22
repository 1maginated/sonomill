r"""Code scanning fixes of 11 Dec 2026 (CodeQL alerts on main, triaged in the PR).
    python -m unittest tests.test_code_scanning_20261211 -v
Each test was written before its fix and failed on main.
"""
import importlib.util, os, re, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))


class Inside(unittest.TestCase):
    """safepath.inside: one place that builds a path from outside input and refuses anything that leaves the folder."""

    def setUp(self):
        from sonomill.core import safepath
        self.sp = safepath
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / "base"
        (self.base / "sub").mkdir(parents=True)
        (self.base / "sub" / "a.txt").write_text("x")
        (Path(self.tmp.name) / "outside.txt").write_text("y")

    def tearDown(self):
        self.tmp.cleanup()

    def test_files_inside_pass(self):
        self.assertEqual(self.sp.inside(self.base, "sub", "a.txt"), os.path.realpath(self.base / "sub" / "a.txt"))
        self.assertEqual(self.sp.inside(self.base, "sub/a.txt"), os.path.realpath(self.base / "sub" / "a.txt"))
        self.assertEqual(self.sp.inside(self.base, "new.jpg"), os.path.realpath(self.base) + os.sep + "new.jpg")

    def test_base_itself_passes(self):
        self.assertEqual(self.sp.inside(self.base), os.path.realpath(self.base))
        self.assertEqual(self.sp.inside(self.base, "."), os.path.realpath(self.base))

    def test_escapes_refused(self):
        for parts in (("..", "outside.txt"), ("sub", "..", "..", "outside.txt"), (str(Path(self.tmp.name) / "outside.txt"),),
                      ("../base-not",), ("a\x00b",)):
            self.assertIsNone(self.sp.inside(self.base, *parts), parts)

    def test_sibling_with_same_prefix_refused(self):
        (Path(self.tmp.name) / "base2").mkdir()
        self.assertIsNone(self.sp.inside(self.base, "..", "base2"))

    @unittest.skipIf(os.name == "nt", "symlinks need admin rights on Windows")
    def test_symlink_out_refused(self):
        os.symlink(Path(self.tmp.name) / "outside.txt", self.base / "link.txt")
        self.assertIsNone(self.sp.inside(self.base, "link.txt"))


class DashboardPaths(unittest.TestCase):
    """dashboard/server.py: safe_path, static_file and the Explorer command (alerts 20, 21 critical; 32-52 paths)."""

    def setUp(self):
        import server
        server.LOG = server.Path(server.os.devnull)   # not the real dashboard.log of the folder the tests run in
        self.s = server
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        os.makedirs(os.path.join(self.root, "lib", "x"))
        self._p = mock.patch.object(server, "ROOTS", [os.path.join(self.root, "lib")])
        self._p.start()

    def tearDown(self):
        self._p.stop()
        self.tmp.cleanup()

    def test_safe_path_inside_and_outside(self):
        lib = os.path.join(self.root, "lib")
        self.assertEqual(self.s.safe_path(os.path.join(lib, "x")), os.path.join(lib, "x"))
        self.assertEqual(self.s.safe_path(lib), lib)
        self.assertEqual(self.s.safe_path(os.path.join(lib, "not-yet", "f.log")), os.path.join(lib, "not-yet", "f.log"))
        for bad in (os.path.join(lib, "..", "elsewhere"), self.root, "relative/path", "", None, lib + "\x00",
                    os.path.join(self.root, "lib2")):
            self.assertIsNone(self.s.safe_path(bad), bad)

    def test_static_file_stays_in_static_app(self):
        self.assertIsNone(self.s.static_file("../server.py"))
        self.assertIsNone(self.s.static_file("%2e%2e/server.py"))
        self.assertIsNone(self.s.static_file("/etc/passwd"))

    def test_explorer_command_is_an_argument_list(self):
        p = "C:\\Music\\Discovery Trial\\x.mp3"
        self.assertEqual(self.s.explorer_command(p, True), ["explorer.exe", p])
        self.assertEqual(self.s.explorer_command(p, False), ["explorer.exe", "/select,", p])

    def test_explorer_command_refuses_quotes_and_switches(self):
        for p in ('C:\\a" /root,"C:\\', "/e,C:\\x", "C:\\a\nb"):
            self.assertIsNone(self.s.explorer_command(p, True), p)
            self.assertIsNone(self.s.explorer_command(p, False), p)


class HeaderValues(unittest.TestCase):
    """sonoweb/server.py: no line breaks reach a response header (alerts 14-19)."""

    def test_line_breaks_removed(self):
        from sonoweb import server as SW
        self.assertEqual(SW.header_value("/sonomill\r\nSet-Cookie: x=1"), "/sonomillSet-Cookie: x=1")
        self.assertEqual(SW.header_value("text/html; charset=utf-8"), "text/html; charset=utf-8")
        self.assertEqual(SW.header_value(42), "42")


class WebhookHosts(unittest.TestCase):
    """health_alerts.py: a look-alike host is not Discord, Slack or healthchecks.io (alerts 22-25)."""

    def setUp(self):
        from sonomill.ops import health_alerts
        self.h = health_alerts
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(health_alerts, "DELIVERY", Path(tmp.name) / "alerts-delivery.json")
        p.start()
        self.addCleanup(p.stop)

    def _body(self, url):
        sent = []
        with mock.patch.object(self.h, "_post", lambda u, data, headers, timeout=10: sent.append(data)):
            self.h.send({"webhook": url}, "T", "body", "warn")
        return sent[0].decode("utf-8")

    def test_real_hosts_get_their_format(self):
        self.assertIn('"content"', self._body("https://discord.com/api/webhooks/1/x"))
        self.assertIn('"content"', self._body("https://ptb.discord.com/api/webhooks/1/x"))
        self.assertIn('"content"', self._body("https://discordapp.com/api/webhooks/1/x"))
        self.assertIn('"text"', self._body("https://hooks.slack.com/services/x"))

    def test_look_alike_hosts_get_the_plain_format(self):
        for url in ("https://evildiscord.com/x", "https://notslack.com/x", "https://discord.com.evil.example/x"):
            body = self._body(url)
            self.assertIn('"source": "sonomill"', body, url)

    def test_fail_suffix_only_for_healthchecks(self):
        urls = []

        class R:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        with mock.patch.object(self.h.urllib.request, "urlopen", lambda req, timeout=10: (urls.append(req.full_url), R())[1]):
            self.h.heartbeat("https://hc-ping.com/abc", fail=True)
            self.h.heartbeat("https://example.com/?next=hc-ping.com", fail=True)
            self.h.heartbeat("https://hc-ping.com.evil.example/abc", fail=True)
        self.assertEqual(urls, ["https://hc-ping.com/abc/fail", "https://example.com/?next=hc-ping.com",
                                "https://hc-ping.com.evil.example/abc"])


class VersionWords(unittest.TestCase):
    """songid.py: the 'only version words' check is quick on long hostile titles (alert 13)."""

    def setUp(self):
        from sonomill.tags import songid
        self.s = songid

    def test_same_answers_as_before(self):
        yes = ("Slowed + Reverb", "Super Slowed", "sped up", "NIGHTCORE", "lo-fi", "8D", "bass boosted",
               "slowed to perfection", "slowedreverb", "ultra slowed x reverb")
        no = ("505", "Blackhole Sun", "Slowed Love", "", "  ", "+++", "Sped Up Remix", "Addiction")
        for t in yes:
            self.assertTrue(self.s.is_version_only(t), t)
        for t in no:
            self.assertFalse(self.s.is_version_only(t), t)

    def test_long_hostile_title_is_quick(self):
        t0 = time.monotonic()
        for t in ("x" * 5000 + "!", "slowed " * 2000 + "z", "up" * 3000 + "q"):
            self.s.is_version_only(t)
        self.assertLess(time.monotonic() - t0, 2.0)


class TlsFloor(unittest.TestCase):
    """publicpath.py: the certificate check never speaks anything older than TLS 1.2 (alert 54)."""

    def test_context_sets_a_tls12_floor(self):
        import ssl
        from sonomill.ops import publicpath
        src = (ROOT / "sonomill" / "ops" / "publicpath.py").read_text(encoding="utf-8")
        self.assertIn("minimum_version = ssl.TLSVersion.TLSv1_2", src)     # stated, not left to the Python default
        made = []
        real = ssl.create_default_context

        def spy(*a, **k):
            c = real(*a, **k); made.append(c); return c

        with mock.patch.object(publicpath.ssl, "create_default_context", spy), \
                mock.patch.object(publicpath, "_own_certs", lambda host: set()):
            publicpath._https("example.invalid", p=443)
        self.assertGreaterEqual(made[0].minimum_version, ssl.TLSVersion.TLSv1_2)


class SiteHeadings(unittest.TestCase):
    """site/site.js: the leaning headings are built from text nodes, not innerHTML (alert 6)."""

    def test_no_innerhtml_from_text(self):
        js = (ROOT / "site" / "site.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"innerHTML\s*=\s*el\.textContent", js))


if __name__ == "__main__":
    unittest.main()
