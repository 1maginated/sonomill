"""Radio stations and share links in Settings (roadmap 78k, 25 Dec 2026), against stand-ins for Navidrome, radio-browser.info and streams.
    python -m unittest tests.test_radio_and_shares -v
"""
import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from panels import nd_radio, nd_shares  # noqa: E402
from sonomill.core import users as U  # noqa: E402
from sonomill.settings import ndradio as R, ndserver, ndshare as H  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js" / "pages"
SOON = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Asked(Exception):
    pass


class Ctx:
    def __init__(self):
        self.lines = []

    def need_confirm(self, body, text):
        if not body.get("confirmed"):
            raise Asked(text)

    def log(self, text):
        self.lines.append(text)


class Fake:
    def __init__(self):
        self.radio = [{"id": "r1", "name": "Zed FM", "streamUrl": "http://zed.example/live", "homePageUrl": "https://zed.example", "createdAt": "x"}]
        self.links = [{"id": "SECRETid01", "userId": "nd1", "username": "sam", "description": "for Mia", "downloadable": False, "expiresAt": SOON, "resourceType": "album",
                       "contents": "Blue <Album>", "createdAt": "2026-12-01T00:00:00Z", "visitCount": 3, "lastVisitedAt": "2026-12-20T00:00:00Z"},
                      {"id": "SECRETid02", "userId": "nd2", "username": "kim", "description": "private note", "downloadable": True, "expiresAt": "2026-01-01T00:00:00Z",
                       "resourceType": "media_file", "contents": "Private Song", "createdAt": "2026-12-02T00:00:00Z"}]
        self.calls = []

    def radios(self):
        return [dict(x) for x in self.radio]

    def add_radio(self, rec):
        self.calls.append(("add", rec))
        self.radio.append(dict(rec, id="r%d" % (len(self.radio) + 1)))
        return {"id": "new"}

    def save_radio(self, i, rec):
        self.calls.append(("save", i, rec))
        self.radio = [dict(x, **rec) if x["id"] == i else x for x in self.radio]
        return rec

    def forget_radio(self, i):
        self.calls.append(("forget", i))
        self.radio = [x for x in self.radio if x["id"] != i]

    def shares(self):
        if self.links is None:
            raise RuntimeError("GET /api/share?_end=1000 -> HTTP 404")
        return [dict(x) for x in self.links]

    def save_share(self, i, rec):
        self.calls.append(("share", i, rec))

    def forget_share(self, i):
        self.calls.append(("unshare", i))


class Case(unittest.TestCase):
    def setUp(self):
        self.nd = Fake()
        self.heard = []
        for m in (mock.patch.object(R, "_api", lambda: self.nd), mock.patch.object(H, "_api", lambda: self.nd), mock.patch.object(H, "base", lambda: ""),
                  mock.patch.object(ndserver, "place", lambda: {"own": "https://nd.example", "guess": "", "port": 4533, "path": "", "locked": ""}),
                  mock.patch.object(R, "_open", self.open)):
            m.start()
            self.addCleanup(m.stop)
        self.answer = ("audio/mpeg", b"\xff\xfb\x90")

    def open(self, url):
        self.heard.append(url)
        a = self.answer.pop(0) if isinstance(self.answer, list) else self.answer
        if isinstance(a, Exception):
            raise a
        return a

    def radio(self, action, **body):
        return nd_radio.act(action, body, Ctx())

    def share(self, action, **body):
        return nd_shares.act(action, body, Ctx())


class Stations(Case):
    def test_one_that_plays_is_added_without_a_question(self):
        code, r = self.radio("add", name="  Jazz   24 ", stream="jazz.example/live", home="jazz.example")
        self.assertEqual((code, r["message"]), (200, "Jazz 24 is added."))
        self.assertEqual(self.nd.calls, [("add", {"name": "Jazz 24", "streamUrl": "http://jazz.example/live", "homePageUrl": "https://jazz.example"})])
        self.assertEqual([s["name"] for s in r["data"]["stations"]], ["Jazz 24", "Zed FM"])

    def test_one_that_does_not_play_asks_and_can_still_be_saved(self):
        self.answer = OSError("no route")
        with self.assertRaises(Asked) as a:
            self.radio("add", name="X", stream="http://x.example/")
        self.assertIn("didn't answer. Save it anyway?", str(a.exception))
        self.assertEqual(self.nd.calls, [])
        self.heard.clear()
        self.assertEqual(self.radio("add", name="X", stream="http://x.example/", confirmed=True)[0], 200)
        self.assertEqual((len(self.nd.calls), self.heard), (1, []))      # the yes isn't followed by the same wait again

    def test_what_is_not_an_address_is_refused(self):
        for stream in ("", "ftp://x.example/a", "file:///etc/passwd", "http://", "http://a b/", "http://me:pw@x.example/", "http://x.example:99999/", "http://" + "x" * 600, "javascript:alert(1)"):
            self.assertEqual(self.radio("add", name="X", stream=stream)[0], 400, stream)
        for name in ("", "  ", "x" * 101, "a\x07b"):
            self.assertEqual(self.radio("add", name=name, stream="http://x.example/a")[0], 400, repr(name))
        self.assertEqual(self.radio("add", name="X", stream="http://x.example/a", home="ftp://x")[0], 400)
        self.assertEqual((self.nd.calls, self.heard), ([], []))

    def test_the_same_stream_only_once(self):
        code, r = self.radio("add", name="Other name", stream="https://ZED.example/live/")
        self.assertEqual((code, r["error"]), (400, "Zed FM has this stream already."))

    def test_a_change_listens_only_when_the_stream_changed(self):
        self.assertEqual(self.radio("change", id="r1", name="Zed", stream="http://zed.example/live", home="")[0], 200)
        self.assertEqual((self.heard, self.nd.calls), ([], [("save", "r1", {"name": "Zed", "streamUrl": "http://zed.example/live", "homePageUrl": ""})]))
        self.assertEqual(self.radio("change", id="r1", name="Zed", stream="http://zed.example/live", home="")[1]["message"], "Nothing changed.")
        self.answer = ("text/html", b"<html>")
        with self.assertRaises(Asked) as a:
            self.radio("change", id="r1", name="Zed", stream="http://zed.example/", home="")
        self.assertIn("web page", str(a.exception))
        self.assertEqual(self.radio("change", id="nope", name="Zed", stream="http://q.example/", home="")[0], 400)

    def test_removing_asks_first(self):
        with self.assertRaises(Asked) as a:
            self.radio("remove", id="r1")
        self.assertIn("Zed FM", str(a.exception))
        self.assertEqual(self.nd.calls, [])
        self.assertEqual(self.radio("remove", id="r1", confirmed=True)[1]["data"]["stations"], [])
        self.assertEqual(self.radio("remove", id="r1", confirmed=True)[0], 400)

    def test_navidrome_away_is_said_not_raised(self):
        with mock.patch.object(R, "_api", side_effect=R.Refused("no login")):
            self.assertEqual(nd_radio.get()["data"], {"stations": [], "error": "no login"})
            self.assertEqual(self.radio("add", name="X", stream="http://x.example/a"), (400, {"error": "no login"}))
        with mock.patch.object(self.nd, "radios", side_effect=OSError("down")):
            self.assertIn("didn't answer", nd_radio.get()["data"]["error"])


class Listening(Case):
    def hear(self, *answers):
        self.answer = list(answers)
        return R.listen("http://a.example/x")

    def test_what_plays(self):
        for a in (("audio/aacp", b""), ("application/ogg", b""), ("application/octet-stream", b"ID3\x04"), ("", b"\xff\xf1\x50"), http.client.BadStatusLine("ICY 200 OK\r\n")):
            self.assertEqual(self.hear(a), ("http://a.example/x", ""), a)

    def test_what_does_not(self):
        for a, said in ((("text/html", b"<html>"), "web page"), (("", b"hello"), "not like a radio"), (urllib.error.HTTPError("u", 404, "", {}, None), "HTTP 404"),
                        (http.client.BadStatusLine("SSH-2.0"), "not like a radio"), (TimeoutError(), "didn't answer"),
                        (("application/vnd.apple.mpegurl", b"#EXTM3U\n#EXT-X-VERSION:3\nhttps://a.example/1.ts"), "HLS"), (("audio/x-mpegurl", b"#EXTM3U\nlocal.mp3"), "without a stream")):
            self.assertIn(said, self.hear(a)[1])

    def test_a_list_file_gives_the_stream_inside_it(self):
        ok = ("audio/mpeg", b"")
        self.assertEqual(self.hear(("audio/x-scpls", b"[playlist]\r\nNumberOfEntries=1\r\nFile1=http://b.example:8000/live\r\n"), ok), ("http://b.example:8000/live", ""))
        self.assertEqual(self.hear(("text/plain", b"#EXTM3U\n#EXTINF:-1,B\nhttps://b.example/live\n"), ok), ("https://b.example/live", ""))
        again = ("audio/x-mpegurl", b"http://b.example/more.m3u")
        self.assertIn("list file", self.hear(again, again)[1])          # a list in a list isn't followed for ever
        self.assertIn("list file", self.hear(("audio/x-scpls", b"File1=http://me:pw@b.example/live"))[1])

    def test_over_a_real_connection(self):
        class Srv(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/icy":
                    return self.wfile.write(b"ICY 200 OK\r\nicy-name:x\r\n\r\n\xff\xfb")
                self.send_response(302 if self.path in ("/away", "/on") else 200)
                self.send_header("Location", {"/away": "ftp://127.0.0.1/x", "/on": "/live"}.get(self.path, "/"))
                self.send_header("Content-Type", "audio/mpeg")
                self.end_headers()
                self.wfile.write(b"\xff\xfb" + b"0" * 9000)
        s = HTTPServer(("127.0.0.1", 0), Srv)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        mock.patch.stopall()
        at = "http://127.0.0.1:%d" % s.server_port
        with mock.patch.dict("os.environ", {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}):
            self.assertEqual([R.listen(at + p) for p in ("/live", "/on", "/icy")], [(at + "/live", ""), (at + "/on", ""), (at + "/icy", "")])
            self.assertIn("HTTP 302", R.listen(at + "/away")[1])        # never sent on to another kind of address


class Finding(Case):
    ROWS = [{"name": " Cool  Jazz ", "url": "http://c.example/old", "url_resolved": "http://c.example/live", "homepage": "https://c.example", "country": "Trinidad and Tobago", "codec": "MP3", "bitrate": 128, "hls": 0, "lastcheckok": 1},
            {"name": "Twin", "url_resolved": "https://c.example/live", "hls": 0}, {"name": "Hls", "url_resolved": "http://h.example/x.m3u8", "hls": 1},
            {"name": "Dead", "url_resolved": "http://d.example/", "lastcheckok": 0}, {"name": "", "url_resolved": "http://e.example/"}, {"name": "Odd", "url_resolved": "mms://o.example/"},
            {"name": "Zed", "url_resolved": "http://zed.example/live", "homepage": "javascript:alert(1)", "codec": "UNKNOWN", "bitrate": 0, "countrycode": "GB"}, "junk"]

    def test_it_keeps_what_apps_can_play(self):
        with mock.patch.object(R, "_ask", return_value=self.ROWS) as ask:
            code, r = self.radio("find", words=" cool   jazz ")
        self.assertEqual(code, 200)
        self.assertEqual(r["found"], [{"name": "Cool Jazz", "stream": "http://c.example/live", "home": "https://c.example", "about": "Trinidad and Tobago, MP3, 128 kbps"},
                                      {"name": "Zed", "stream": "http://zed.example/live", "home": "", "about": "GB"}])
        self.assertIn("name=cool+jazz", ask.call_args[0][0])
        self.assertEqual(ask.call_count, 1)

    def test_no_such_name_looks_for_a_kind_and_then_a_country(self):
        asked = []
        with mock.patch.object(R, "_ask", side_effect=lambda p: asked.append(p.split("?")[1].split("=")[0]) or []):
            self.assertEqual(self.radio("find", words="soca")[1]["found"], [])
        self.assertEqual(asked, ["name", "tag", "country"])
        for words in ("", "a", "x" * 81):
            self.assertEqual(self.radio("find", words=words)[0], 400)

    def test_the_next_server_is_asked_and_only_the_words_are_sent(self):
        sent = []

        class Ans:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                return b"[]"

        def urlopen(req, timeout):
            sent.append((req.full_url, dict(req.header_items())))
            if len(sent) == 1:
                raise urllib.error.URLError("down")
            return Ans()
        with mock.patch.object(R.urllib.request, "urlopen", urlopen):
            self.assertEqual(R._ask("/json/stations/search?name=x"), [])
        self.assertEqual([u.split("/json")[0] for u, _h in sent], list(R.DIRECTORY[:2]))
        self.assertEqual({k for k in sent[0][1]}, {"User-agent"})
        self.assertNotIn("@", sent[0][1]["User-agent"])                 # never the contact address of this install
        with mock.patch.object(R.urllib.request, "urlopen", side_effect=OSError("down")), self.assertRaises(R.Refused):
            R._ask("/x")


class Shares(Case):
    def setUp(self):
        super().setUp()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.people = Path(d.name) / "users.json"
        self.hide(False)
        for m in (mock.patch.object(U, "CONFIG", self.people), mock.patch.object(U, "by_nd_id", lambda i, con=None: {"nd1": U.OWNER_UID}.get(i))):
            m.start()
            self.addCleanup(m.stop)

    def hide(self, on):
        self.people.write_text(json.dumps({"hide_listener_titles": on, "users": []}), encoding="utf-8")

    def refs(self):
        return {x["by"]: x["ref"] for x in nd_shares.get()["data"]["links"]}

    def test_off_in_navidrome_is_a_calm_state(self):
        self.nd.links = None
        r = nd_shares.get()
        self.assertEqual((r["status"], r["data"]["on"], r["data"]["links"], r["data"]["error"]), ("ok", False, [], ""))
        self.assertEqual(self.share("save", ref="x")[0], 400)

    def test_the_list(self):
        kim, sam = nd_shares.get()["data"]["links"]
        self.assertEqual((sam["what"], sam["kind"], sam["note"], sam["over"], sam["visits"], sam["id"]), ("Blue <Album>", "An album", "for Mia", False, 3, "SECRETid01"))
        self.assertEqual((kim["what"], kim["over"], kim["download"], kim["hidden"]), ("Private Song", True, True, False))

    def test_hidden_titles_stay_hidden_and_so_does_the_link_that_shows_them(self):
        self.hide(True)
        kim, sam = nd_shares.get()["data"]["links"]
        self.assertEqual((sam["what"], kim["what"], kim["note"], kim["id"], kim["kind"]), ("Blue <Album>", "", "", "", "Songs"))
        self.assertNotRegex(json.dumps(kim), "Private Song|private note|SECRETid02")
        self.assertEqual(self.share("save", ref=kim["ref"], note="peek", download=False)[0], 200)
        self.assertEqual(self.nd.calls, [("share", "SECRETid02", {"description": "private note", "downloadable": False})])     # the note is left as it was

    def test_a_change_sends_what_navidrome_always_writes(self):
        ref = self.refs()["sam"]
        self.assertEqual(self.share("save", ref=ref, note="for Mia", download=False)[1]["message"], "Nothing changed.")
        later = (datetime.now(timezone.utc) + timedelta(days=5)).replace(microsecond=0)
        self.assertEqual(self.share("save", ref=ref, until=later.isoformat())[0], 200)
        self.assertEqual(self.nd.calls, [("share", "SECRETid01", {"description": "for Mia", "downloadable": False, "expiresAt": later.strftime("%Y-%m-%dT%H:%M:%SZ")})])
        for until in ("2026-01-01T00:00:00Z", "soon", "2030-01-01", "2090-01-01T00:00:00Z"):
            self.assertEqual(self.share("save", ref=ref, until=until)[0], 400, until)
        self.assertEqual(self.share("save", ref=ref, note="x" * 201)[0], 400)
        self.assertEqual(len(self.nd.calls), 1)

    def test_removing_asks_first(self):
        ref = self.refs()["kim"]
        with self.assertRaises(Asked) as a:
            self.share("remove", ref=ref)
        self.assertIn("kim", str(a.exception))
        self.assertEqual(self.share("remove", ref=ref, confirmed=True)[0], 200)
        self.assertEqual(self.nd.calls, [("unshare", "SECRETid02")])
        self.assertEqual(self.share("remove", ref="SECRETid01", confirmed=True)[0], 400)

    def test_an_address_of_its_own_wins(self):
        mock.patch.stopall()
        with mock.patch.object(ndserver, "_read", return_value={"state": "ok", "cfg": {"ShareURL": "https://s.example/m/"}}):
            self.assertEqual(H.base(), "https://s.example/m")
        with mock.patch.object(ndserver, "_read", return_value={"state": "no_login"}):
            self.assertEqual(H.base(), "")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(Case):
    def js(self, name, code, **data):
        pre = "globalThis.document = {addEventListener(){}, documentElement: {dataset: {}}, querySelector(){return null}}; globalThis.localStorage = {getItem(){return null}, setItem(){}}; globalThis.location = {hash: ''}; globalThis.matchMedia = () => ({matches: false, addEventListener(){}}); globalThis.addEventListener = () => {};\n"
        src = pre + "const D = %s; const P = await import(%s);\nconsole.log(JSON.stringify(%s)); process.exit(0);" % (json.dumps(data), json.dumps((JS / name).as_uri()), code)
        r = subprocess.run(["node", "--input-type=module", "-e", src], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_stations(self):
        self.nd.radio.append({"id": "r2", "name": "<b>", "streamUrl": "http://s.example/x", "homePageUrl": "javascript:alert(1)"})
        some, none, down, found = self.js("radiostations.js", "[P.listHtml(D.d), P.listHtml({stations: []}), P.listHtml({stations: [], error: '<x>'}), P.foundHtml(D.f, D.d.stations)]", d=nd_radio.get()["data"],
                                          f=[{"name": "A", "stream": "https://S.example/x/", "home": "", "about": ""}, {"name": "Zed FM", "stream": "http://zed.example/list.pls", "home": "https://zed.example/", "about": ""},
                                             {"name": "B", "stream": "http://b", "home": "", "about": "GB"}])
        self.assertIn("&lt;b&gt;", some)
        self.assertNotIn('href="javascript', some)
        self.assertEqual((some.count("data-remove"), found.count("data-add=")), (2, 1))
        self.assertEqual(found.count("Added"), 2)
        self.assertIn("No stations yet", none)
        self.assertIn("&lt;x&gt;", down)

    def test_links(self):
        with mock.patch.object(H, "_hidden", lambda uid: uid == "nd2"):
            d = nd_shares.get()["data"]
        some, off, end = self.js("sharelinks.js", "[P.linksHtml(D.d), P.linksHtml({on: false, links: []}), P.dayOf(P.endOf('2027-02-28'))]", d=d)
        self.assertIn("Blue &lt;Album&gt;", some)
        self.assertEqual((some.count("data-copy="), some.count('name="note"'), some.count('name="until"')), (1, 1, 2))
        self.assertIn("Change Navidrome's settings", off)               # the card that switches it on (78m)
        self.assertEqual(end, "2027-02-28")


if __name__ == "__main__":
    unittest.main()
