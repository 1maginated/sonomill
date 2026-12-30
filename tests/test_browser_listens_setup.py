"""23 Dec 2026 (roadmap 81): counting YouTube plays is easy to find and set up on a new install.

The listener page shows each listener the steps and their own token, takes their browser's plays at /listen/ and passes them
to the real receiver (run here on a free port).
    python -m unittest tests.test_browser_listens_setup -v
"""
import http.client
import json
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_sonoweb import ADMIN, OWNER, USER, USER2, Temp  # noqa: E402
import sonopaths  # noqa: E402
from sonomill.core import users  # noqa: E402
from sonomill.listening import listen_receiver as LR  # noqa: E402
from sonomill.settings import admin_setup as A  # noqa: E402
from sonoweb import listenweb  # noqa: E402

TOKENS = {"a" * 32: "u7", "b" * 32: "u8", "c" * 32: "u1"}


def serve(case, handler):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    case.addCleanup(httpd.server_close)
    case.addCleanup(httpd.shutdown)
    return httpd.server_address[1]


class Page(Temp):
    def setUp(self):
        super().setUp()
        from sonoweb import server
        self.server = server
        self.digest = self.tmp / "digest"
        self.digest.mkdir()
        state = dict(LR.STATE, token="c" * 32, tokens=dict(TOKENS), tokens_t=time.time() + 9999, by_user={}, bind="",
                     data=self.digest / "youtube-listens.jsonl", playing=self.digest / "browser-nowplaying.json", stats=dict(LR.STATE["stats"]))
        listenweb._BAD.clear()
        self.sessions = {}
        self.logged = []
        for p in (mock.patch.object(LR, "STATE", state), mock.patch.object(LR, "SEEN", set()),
                  mock.patch.object(LR, "STATUS", self.digest / "listen-receiver-status.json"),
                  mock.patch.object(sonopaths, "DIGEST", self.digest),
                  mock.patch.object(users, "receiver_tokens", lambda: {t: u for t, u in TOKENS.items() if u != "u1"}),
                  mock.patch.object(users, "HERE", self.tmp),
                  mock.patch.object(server, "get_session", lambda sid: self.sessions.get(sid)),
                  mock.patch.object(server, "uid_for", {u["id"]: u["uid"] for u in (USER, USER2, OWNER)}.get),
                  mock.patch.object(server, "log", self.logged.append)):
            p.start()
            self.addCleanup(p.stop)
        (self.tmp / "listen-receiver.token").write_text("c" * 32, encoding="ascii")
        self.receiver = "http://127.0.0.1:%d" % serve(self, LR.H)
        p = mock.patch.object(listenweb, "receiver", lambda: self.receiver)
        p.start()
        self.addCleanup(p.stop)
        self.port = serve(self, server.Handler)

    def ask(self, method, path, body=None, user=None, headers=None):
        h = dict(headers or {})
        if user:
            self.sessions["s-" + user["id"]] = {"user": dict(user), "t": time.time()}
            h.update({"Cookie": "%s=s-%s" % (self.server.COOKIE, user["id"]), "X-Sonomill": "1"})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body=None if body is None else json.dumps(body).encode(), headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        self.headers = dict(r.getheaders())
        return r.status, json.loads(raw or b"{}")

    def play(self, token, title="Song", kind="single", path="/listen/", at=None):
        item = {"track_metadata": {"artist_name": "Artist", "track_name": title}}
        if kind == "single":
            item["listened_at"] = int(at or time.time())
        return self.ask("POST", path, {"listen_type": kind, "payload": [item]}, headers={"Authorization": "Token " + token})

    def rows(self):
        f = self.digest / "youtube-listens.jsonl"
        return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


class TakesPlays(Page):
    def test_a_play_reaches_the_receiver_as_that_listener(self):
        self.assertEqual(self.play("a" * 32)[0], 200)
        self.assertEqual(self.headers.get("Access-Control-Allow-Origin"), "*")
        self.assertEqual([(r["user"], r["title"]) for r in self.rows()], [("u7", "Song")])

    def test_under_the_pages_own_prefix_and_the_standard_path(self):
        for i, path in enumerate(("/sonomill/listen/", "/sonomill/listen", "/listen/1/submit-listens")):
            self.assertEqual(self.play("a" * 32, "S%d" % i, path=path)[0], 200, path)
        self.assertEqual(len(self.rows()), 3)

    def test_a_wrong_or_missing_token_is_refused(self):
        self.assertEqual(self.play("x" * 32)[0], 401)
        self.assertEqual(self.ask("POST", "/listen/", {"listen_type": "single", "payload": []})[0], 401)
        self.assertEqual(self.rows(), [])

    def test_wrong_tokens_are_slowed_down_without_touching_sign_ins(self):
        for _ in range(listenweb.BAD_MAX):
            self.play("x" * 32)
        self.assertEqual(self.play("a" * 32)[0], 429)
        self.assertTrue(self.server.fail_ok("127.0.0.1"))

    def test_nothing_else_of_the_receiver_is_reachable(self):
        for path in ("/listen/plugin", "/listen/similar", "/listen/health", "/listen/plugin/listen"):
            self.assertIn(self.ask("POST", path, {}, headers={"Authorization": "Token " + "a" * 32})[0], (403, 404), path)
            self.assertEqual(self.ask("GET", path)[0], 404, path)

    def test_opening_the_address_says_what_it_is_for(self):
        code, out = self.ask("GET", "/sonomill/listen/")
        self.assertEqual(code, 200)
        self.assertIn("Web Scrobbler", out["message"])

    def test_the_browsers_question_first_is_only_answered_there(self):
        self.assertEqual(self.ask("OPTIONS", "/listen/")[0], 200)
        self.assertIn("Authorization", self.headers.get("Access-Control-Allow-Headers", ""))
        self.assertEqual(self.ask("OPTIONS", "/api/me")[0], 404)
        self.assertNotIn("Access-Control-Allow-Origin", self.headers)

    def test_too_big_is_answered_not_cut_off(self):
        """Refusing without reading the body reset the connection, so the browser never saw why."""
        for size in (500_001, 5_000_000):
            self.assertEqual(self.ask("POST", "/listen/", {"x": "y" * size}, headers={"Authorization": "Token " + "a" * 32})[0], 413, size)

    def test_other_refusals_read_the_body_too(self):
        """From PR 439: a login that is too big, and a request without the page's own header."""
        big = {"x": "y" * 300_000}
        self.assertEqual(self.ask("POST", "/api/login", big, headers={"X-Sonomill": "1"})[0], 413)
        self.assertEqual(self.ask("POST", "/api/login", big)[0], 403)
        head = "POST /listen/ HTTP/1.0\r\nAuthorization: Token %s\r\nContent-Length: 600000\r\n\r\n" % ("a" * 32)
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as c:
            c.sendall(head.encode() + b"y" * 300_000)
            self.assertFalse(select.select([c], [], [], 0.3)[0], "answered before the body was read")
            c.sendall(b"y" * 300_000)
            self.assertIn(b" 413 ", c.makefile("rb").readline())

    def test_too_big_and_receiver_off(self):
        self.assertEqual(self.ask("POST", "/listen/", {"x": "y" * 500_001}, headers={"Authorization": "Token " + "a" * 32})[0], 413)
        self.receiver = "http://127.0.0.1:9"
        code, out = self.play("a" * 32)
        self.assertEqual(code, 502)
        self.assertIn("isn't collecting", out["error"])


class Card(Page):
    def test_only_their_own_token_and_only_on_a_press(self):
        for u, tok in ((USER, "a" * 32), (USER2, "b" * 32), (OWNER, "c" * 32)):
            code, d = self.ask("GET", "/api/me/listens", user=u)
            self.assertEqual((code, d["state"]), (200, "ready"))
            self.assertNotIn(tok, json.dumps(d))
            code, d = self.ask("POST", "/api/me/listens", {"action": "show", "uid": "u1", "user": "u8"}, user=u)
            self.assertEqual((code, d), (200, {"token": tok}))
        self.assertFalse([x for x in self.logged if "a" * 32 in x or "b" * 32 in x or "c" * 32 in x])

    def test_needs_a_signed_in_listener(self):
        self.assertEqual(self.ask("GET", "/api/me/listens")[0], 401)
        self.assertEqual(self.ask("POST", "/api/me/listens", {"action": "show"}, headers={"X-Sonomill": "1"})[0], 401)
        with mock.patch.object(self.server, "uid_for", lambda i: None), mock.patch.object(self.server, "not_listener_note", lambda i: "no"):
            self.assertEqual(self.ask("GET", "/api/me/listens", user=ADMIN)[0], 403)

    def test_switched_off_for_them(self):
        with mock.patch.object(users, "receiver_tokens", lambda: {}):
            self.assertEqual(self.ask("GET", "/api/me/listens", user=USER)[1]["state"], "off")
            self.assertEqual(self.ask("POST", "/api/me/listens", {"action": "show"}, user=USER)[0], 409)

    def test_says_when_plays_are_not_collected(self):
        self.receiver = "http://127.0.0.1:9"
        self.assertEqual(self.ask("GET", "/api/me/listens", user=USER)[1]["state"], "down")

    def test_shows_the_last_song_of_this_listener_only(self):
        self.assertIsNone(self.ask("GET", "/api/me/listens", user=USER)[1]["heard"])
        self.play("a" * 32, "Mine")
        self.play("b" * 32, "Theirs")
        h = self.ask("GET", "/api/me/listens", user=USER)[1]["heard"]
        self.assertEqual((h["title"], h["counted"]), ("Mine", True))
        with mock.patch.object(LR.time, "time", return_value=time.time() + 60):
            self.play("a" * 32, "Next", kind="playing_now")
        h = self.ask("GET", "/api/me/listens", user=USER)[1]["heard"]
        self.assertEqual((h["title"], h["counted"]), ("Next", False))

    def test_a_public_address_is_given_when_there_is_one(self):
        self.assertIsNone(self.ask("GET", "/api/me/listens", user=USER)[1]["public"])
        self.set_cfg(listener_web={"public_url": "https://music.example.com/sonomill"})
        self.assertEqual(self.ask("GET", "/api/me/listens", user=USER)[1]["public"], "https://music.example.com/sonomill/")


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class CardWords(unittest.TestCase):
    def run_js(self, expr):
        js = (ROOT / "sonoweb" / "static" / "listens.js").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.js"
            f.write_text("const window = {};\n%s\nconst S = window.SonoListens;\nconsole.log(JSON.stringify(%s));" % (js, expr), encoding="utf-8")
            r = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def where(self, here, **d):
        return self.run_js("S._address(%s, %s)" % (json.dumps(d), json.dumps(here)))

    def test_the_address_and_how_far_it_reaches(self):
        a = self.where("http://localhost:4541/sonomill/")
        self.assertEqual(a["url"], "http://localhost:4541/sonomill/listen/")
        self.assertIn("only works on this computer", a["where"])
        self.assertIn("can't reach Sonomill yet", a["where"])
        self.assertIn("Ask the person who runs this Sonomill", a["where"])
        self.assertIn("How to open it to other devices", self.where("http://127.0.0.1:4541/sonomill/", admin=True)["where"])
        a = self.where("http://192.168.1.20:4541/sonomill/")
        self.assertIn("wherever this page opens", a["where"])
        self.assertIn("Firefox", a["where"])
        a = self.where("http://localhost:4541/sonomill/", public="https://music.example.com/sonomill/")
        self.assertEqual(a["url"], "https://music.example.com/sonomill/listen/")
        self.assertIn("away from home too", a["where"])

    def html(self, token="", **d):
        return self.run_js("S._html(%s, 'http://localhost:4541/sonomill/', %s, 1000000)" % (json.dumps(d), json.dumps(token)))

    def test_steps_first_then_the_two_details(self):
        h = self.html(state="ready", heard=None)
        self.assertIn("Install Web Scrobbler", h)
        self.assertIn("Show my two details", h)
        self.assertNotIn("lsTok", h)
        self.assertIn('value="tok"', self.html("tok", state="ready", heard=None))

    def test_working_off_and_down_are_plain(self):
        h = self.html(state="ready", heard={"title": "<b>x", "artist": "Me", "at": 1000000 - 300, "counted": True})
        self.assertIn("Working. The last song counted is <b>&lt;b&gt;x</b> by Me, 5 min ago.", h)
        self.assertIn("Set up another browser", h)
        self.assertIn("isn't switched on for you yet", self.html(state="off"))
        self.assertNotIn("Install Web", self.html(state="off"))
        self.assertIn("isn't collecting browser plays", self.html(state="down", admin=True))


class FindingIt(unittest.TestCase):
    def test_get_started_has_a_step_and_checks_it(self):
        s = {x["id"]: x for x in A.evaluate({"browser": False}, {})}
        self.assertEqual((s["browser"]["kind"], s["browser"]["status"]), ("recommended", "todo"))
        self.assertIn("your listener page", s["browser"]["why"])
        self.assertEqual({x["id"]: x for x in A.evaluate({"browser": True}, {})}["browser"]["status"], "done")

    def test_the_page_loads_the_card_and_the_guide_links_it(self):
        st = ROOT / "sonoweb" / "static"
        self.assertIn("static/listens.js", (st / "index.html").read_text(encoding="utf-8"))
        self.assertIn('id="listensCard"', (st / "home.js").read_text(encoding="utf-8"))
        self.assertIn("Count what I play on YouTube", (st / "app.js").read_text(encoding="utf-8"))
        g = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "setupguide.js").read_text(encoding="utf-8")
        self.assertIn("'?youtube'", g)

    def test_the_admins_message_says_how_far_the_address_reaches(self):
        for d in ("dashboard", "dashboard/panels"):
            if str(ROOT / d) not in sys.path:
                sys.path.insert(0, str(ROOT / d))
        import importlib
        L = importlib.import_module("panels.listeners")
        with mock.patch.object(L, "_funnel", lambda: {"listen": None, "page": None}), \
                mock.patch.object(L.U.sonopaths, "TAILSCALE_IP", "127.0.0.1"), \
                mock.patch("sonomill.settings.exposure.page_address", lambda path=None: {"enabled": True, "public_url": ""}):
            url, note = L._plays_url()
            self.assertEqual(url, "http://127.0.0.1:8766/")
            self.assertIn("can't reach Sonomill yet", note)
        with mock.patch.object(L, "_funnel", lambda: {"listen": None, "page": None}), \
                mock.patch("sonomill.settings.exposure.page_address", lambda path=None: {"enabled": True, "public_url": "https://m.example.com/sonomill"}):
            self.assertEqual(L._plays_url()[0], "https://m.example.com/sonomill/listen/")


if __name__ == "__main__":
    unittest.main()
