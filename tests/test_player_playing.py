r"""Playing full songs on the listener page (roadmap 79d, sonoweb/playweb.py) against a small stand-in for Navidrome that answers
over real HTTP: Range, errors sent as 200 with JSON, play counts. Nothing here reads the live library or goes online.
    python -m unittest tests.test_player_playing -v
"""
import http.client
import json
import re
import threading
import time
import unittest
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import sonopaths
from sonomill.listening import skipdata
from sonoweb import ndclient, playweb, reqqueue
from tests import test_sonoweb as base

SONG = bytes(range(256)) * 1200                         # 307,200 bytes
LENGTH = 200


class FakeNavidrome(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _say(self, code, body, ctype, **extra):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in extra.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, **inside):
        self._say(200, json.dumps({"subsonic-response": dict({"status": "ok"}, **inside)}).encode(), "application/json")

    def _error(self, code):
        self._json(status="failed", error={"code": code, "message": "no"})

    def do_GET(self):
        s, u = self.server, urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        view, sid = u.path.rsplit("/", 1)[1], q.get("id")
        s.asked.append((view, q, self.headers.get("Range")))
        if s.down:
            return self._say(500, b"", "text/plain")
        if sid == "gone":
            return self._error(70)
        if view == "getSong.view":
            return self._json(song=dict({"id": sid, "title": "Song " + sid, "duration": s.length}, **({"played": s.played[sid]} if sid in s.played else {})))
        if view == "scrobble.view":
            if q["submission"] == "true":
                if s.lost != "question":                # as Navidrome does: the newest play of a song stays
                    s.counts.append(sid)
                    when = datetime.fromtimestamp(int(q["time"]) / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
                    s.played[sid] = max(when, s.played.get(sid, ""))
                if s.lost:                              # "question" never got there; "answer" did, and nobody heard back
                    self.close_connection = True
                    return
            return self._json()
        if view != "stream.view":
            return self._error(0)
        if sid == "login":
            return self._error(40)
        if sid == "short":                              # promises more than it sends
            self.send_response(200); self.send_header("Content-Type", "audio/mpeg"); self.send_header("Content-Length", "1000")
            self.end_headers(); self.wfile.write(b"x" * 400); self.close_connection = True
            return
        if sid == "nolength":
            self.send_response(200); self.send_header("Content-Type", "audio/mpeg"); self.send_header("Connection", "close")
            self.end_headers(); self.wfile.write(SONG); self.close_connection = True
            return
        if sid == "endless":
            self.send_response(200); self.send_header("Content-Type", "audio/mpeg"); self.send_header("Content-Length", str(10 ** 10))
            self.end_headers(); self.close_connection = True
            try:
                while not s.go.is_set():
                    self.wfile.write(SONG)
            except OSError:
                pass
            return
        if sid == "wait":
            s.inside.release(); s.go.wait(10)
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if not m:
            return self._say(200, SONG, "audio/flac", Accept_Ranges="bytes")
        a, b = int(m[1]), min(int(m[2] or len(SONG)), len(SONG) - 1)
        if a >= len(SONG):
            return self._say(416, b"invalid range", "text/plain", Content_Range="bytes */%d" % len(SONG))
        self._say(206, SONG[a:b + 1], "audio/flac", Accept_Ranges="bytes", Content_Range="bytes %d-%d/%d" % (a, b, len(SONG)))


class PlayingTest(base.ServerTest):
    """The page server on one side, the stand-in for Navidrome on the other."""

    def setUp(self):
        super().setUp()
        self.nd = ThreadingHTTPServer(("127.0.0.1", 0), FakeNavidrome)
        self.nd.daemon_threads = True
        self.nd.asked, self.nd.down, self.nd.length = [], False, LENGTH
        self.nd.lost, self.nd.played, self.nd.counts = "", {}, []
        self.nd.inside, self.nd.go = threading.Semaphore(0), threading.Event()
        threading.Thread(target=self.nd.serve_forever, args=(0.02,), daemon=True).start()
        p = mock.patch.object(sonopaths, "NAVIDROME_URL", "http://127.0.0.1:%d" % self.nd.server_address[1])
        p.start(); self.addCleanup(p.stop)
        self.addCleanup(self.nd.server_close); self.addCleanup(self.nd.shutdown); self.addCleanup(self.nd.go.set)
        playweb._OPEN.clear()
        self.set_cfg(listener_web={"player": True})
        self.ck, _ = self.login()

    def get(self, song, rng=None, cookie=None, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        self.gone = c.close
        h = {"Cookie": self.ck if cookie is None else cookie}
        if rng:
            h["Range"] = rng
        c.request(method, "/api/play/song/" + song, headers=h)
        return c.getresponse()

    def report(self, listened, play="play-0001", song="s1", cookie=None, **kw):
        return self.call("POST", "/api/play/report", dict({"play": play, "song": song, "listened": listened}, **kw), cookie=cookie or self.ck)

    def scrobbles(self, submission):
        return [q for v, q, _ in self.nd.asked if v == "scrobble.view" and q["submission"] == submission]

    def free(self):
        """All places are given back a moment after the last byte."""
        end = time.time() + 5
        while playweb._OPEN and time.time() < end:
            time.sleep(0.01)
        return not playweb._OPEN


# the tests of ServerTest itself run in test_sonoweb.py; here only its set-up is wanted
for _name in [n for n in dir(base.ServerTest) if n.startswith("test_")]:
    setattr(PlayingTest, _name, None)


class SongTest(PlayingTest):
    def test_off_until_the_admin_switches_it_on(self):
        self.set_cfg(listener_web={"player": False})
        self.assertEqual(self.get("s1").status, 404)
        self.assertEqual(self.report(5)[0], 404)
        self.assertEqual(self.nd.asked, [])

    def test_only_for_a_signed_in_listener(self):
        self.assertEqual(self.get("s1", cookie="x=1").status, 401)
        boss, _ = self.login("boss")
        self.assertEqual(self.get("s1", cookie=boss).status, 403)
        self.assertEqual(self.nd.asked, [])

    def test_whole_song_is_the_original_file_as_this_listener(self):
        r = self.get("s1")
        self.assertEqual((r.status, r.getheader("Content-Type"), r.getheader("Accept-Ranges")), (200, "audio/flac", "bytes"))
        self.assertEqual(r.getheader("Content-Length"), str(len(SONG)))
        self.assertIn("private", r.getheader("Cache-Control"))
        self.assertEqual(r.read(), SONG)
        view, q, _ = self.nd.asked[-1]
        self.assertEqual((view, q["format"], q["u"], q["id"]), ("stream.view", "raw", "lis", "s1"))
        self.assertTrue(self.free())

    def test_range_goes_through_both_ways(self):
        r = self.get("s1", "bytes=1000-1999")
        self.assertEqual((r.status, r.getheader("Content-Range")), (206, "bytes 1000-1999/%d" % len(SONG)))
        self.assertEqual(r.read(), SONG[1000:2000])
        r = self.get("s1", "bytes=300000-")
        self.assertEqual((r.status, r.read()), (206, SONG[300000:]))

    def test_past_the_end_is_416_not_an_error_page(self):
        r = self.get("s1", "bytes=999999999-")
        self.assertEqual((r.status, r.getheader("Content-Range"), r.read()), (416, "bytes */%d" % len(SONG), b""))

    def test_a_strange_range_is_not_passed_on(self):
        self.assertEqual(self.get("s1", "bytes=0-5,9-12").status, 200)
        self.assertIsNone(self.nd.asked[-1][2])

    def test_head_has_no_body(self):
        r = self.get("s1", method="HEAD")
        self.assertEqual((r.status, r.getheader("Content-Length"), r.read()), (200, str(len(SONG)), b""))

    def test_navidromes_errors_never_reach_the_player_as_a_song(self):
        for song, code in (("gone", 404), ("login", 401)):
            r = self.get(song)
            self.assertEqual((r.status, r.getheader("Content-Type").split(";")[0]), (code, "application/json"))
            self.assertIn("error", json.loads(r.read()))
        self.nd.down = True
        self.assertEqual(self.get("s1").status, 502)
        self.assertTrue(self.free())

    def test_navidrome_not_there(self):
        with mock.patch.object(sonopaths, "NAVIDROME_URL", "http://127.0.0.1:9"):
            self.assertEqual(self.get("s1").status, 503)
        self.assertTrue(self.free())

    def test_a_made_up_id_is_never_asked_for(self):
        for song in ("a%2Fb", "a.b", "x" * 65, ""):
            self.assertEqual(self.get(song).status, 404, song)
        self.assertEqual(self.nd.asked, [])

    def test_a_song_cut_short_is_seen_as_cut_short(self):
        with self.assertRaises(http.client.IncompleteRead):
            self.get("short").read()
        self.assertTrue(self.free())

    def test_no_length_ends_with_the_connection(self):
        r = self.get("nolength")
        self.assertEqual((r.getheader("Connection"), r.read()), ("close", SONG))

    def test_three_at_once_for_one_listener_and_the_place_comes_back(self):
        got = []
        ts = [threading.Thread(target=lambda: got.append(self.get("wait").read())) for _ in range(playweb.PER_LISTENER)]
        for t in ts:
            t.start()
        for _ in ts:
            self.assertTrue(self.nd.inside.acquire(timeout=5))
        self.assertEqual(self.get("s1").status, 503)
        self.nd.go.set()
        for t in ts:
            t.join(10)
        self.assertEqual(got, [SONG] * playweb.PER_LISTENER)
        self.assertTrue(self.free())
        self.assertEqual(self.get("s1").status, 200)

    def test_all_listeners_together_leave_room_for_the_page(self):
        self.assertLess(playweb.MAX_STREAMS, self.server.Server.max_handlers)
        taken = [u for u in "abcdef" for _ in range(playweb.PER_LISTENER) if playweb.take(u)]
        self.assertEqual(len(taken), playweb.MAX_STREAMS)
        self.assertEqual(self.get("s1").status, 503)
        for u in taken:
            playweb.give_back(u)
        self.assertEqual(playweb._OPEN, {})

    def test_a_listener_who_goes_away_gives_the_place_back(self):
        r = self.get("endless")
        r.read(10)
        self.assertEqual(playweb._OPEN, {"nd-user": 1})
        r.close(); self.gone()
        self.assertTrue(self.free())


class ReportTest(PlayingTest):
    def age(self, seconds, play="play-0001"):
        """The play began this long ago."""
        con = playweb.connect()
        with con:
            con.execute("update player_plays set started = started - ? where play = ?", (seconds, play))
        con.close()

    def test_now_playing_once_then_one_count_at_half(self):
        self.assertEqual(self.report(0, source="station")[:2], (200, {"ok": True, "counted": False}))
        self.assertEqual(len(self.scrobbles("false")), 1)
        self.age(99)
        self.assertFalse(self.report(99)[1]["counted"])
        self.age(1)
        self.assertTrue(self.report(100)[1]["counted"])
        self.age(100)
        self.assertTrue(self.report(200, reason="finished")[1]["counted"])
        self.assertTrue(self.report(200, reason="finished")[1]["counted"])                # sent twice after a lost connection
        self.assertEqual((len(self.scrobbles("false")), len(self.scrobbles("true"))), (1, 1))
        row, = playweb.plays("nd-user")
        self.assertEqual((row["song"], row["listened"], row["reason"], row["source"], row["counted"]), ("s1", 200, "finished", "station", 1))
        self.assertAlmostEqual(int(self.scrobbles("true")[0]["time"]) / 1000, row["started"], delta=101)

    def test_a_song_at_twice_the_speed_counts_by_what_was_heard_of_it(self):
        """150 of 200 seconds, heard in 75: more than half the song. Three times as fast as the clock is not listening."""
        self.report(0); self.age(75)
        self.assertTrue(self.report(150, reason="next")[1]["counted"])
        self.assertEqual(playweb.plays("nd-user")[0]["listened"], 150)
        self.report(0, play="play-0002"); self.age(20, "play-0002")
        self.assertFalse(self.report(190, play="play-0002")[1]["counted"])

    def test_a_long_song_counts_after_four_minutes(self):
        self.nd.length = 3600
        self.report(0); self.age(300)
        self.assertFalse(self.report(239)[1]["counted"])
        self.assertTrue(self.report(240)[1]["counted"])

    def test_nobody_hears_more_than_has_gone_by(self):
        self.report(0)
        self.assertFalse(self.report(200, position=200)[1]["counted"])
        self.assertLess(playweb.plays("nd-user")[0]["listened"], 10)

    def test_a_late_report_takes_nothing_back(self):
        self.report(0); self.age(90)
        self.report(80, reason="next")
        self.report(30)
        row, = playweb.plays("nd-user")
        self.assertEqual((row["listened"], row["reason"]), (80, "next"))

    def test_a_closed_page_can_go_on(self):
        self.report(0); self.age(90)
        self.report(40, reason="closed")
        self.report(60)
        self.assertEqual(playweb.plays("nd-user")[0]["reason"], "")

    def test_a_song_of_unknown_length_is_never_counted(self):
        self.nd.length = 0
        self.report(0); self.age(500)
        self.assertFalse(self.report(400)[1]["counted"])

    def test_a_count_navidrome_missed_is_sent_again(self):
        self.report(0); self.age(150)
        self.nd.down = True
        self.assertEqual(self.report(120)[0], 503)
        self.nd.down = False
        self.assertTrue(self.report(125)[1]["counted"])

    def test_a_lost_question_is_sent_again_and_a_lost_answer_is_not(self):
        for i, lost in enumerate(("question", "answer")):
            with self.subTest(lost):
                kw = {"play": "play-lost%d" % i, "song": "l%d" % i}
                self.report(0, **kw); self.age(150, kw["play"])
                self.nd.lost = lost
                self.assertEqual(self.report(120, **kw)[0], 503)
                self.nd.lost = ""
                for _ in range(2):
                    self.assertTrue(self.report(125, **kw)[1]["counted"])
                self.assertEqual(self.nd.counts.count(kw["song"]), 1)

    def stop_before(self, view):
        """The server dies at this call: nothing after it runs, not even the clean-up of the answer."""
        real = ndclient.Subsonic.call

        def call(sub, v, **k):
            if v == view and k.get("submission") != "false":
                raise SystemExit
            return real(sub, v, **k)
        con = playweb.connect()
        self.addCleanup(con.close)
        user = {"id": "nd-user", "uid": "u7", "username": "lis", "salt": "s", "token": "t"}
        with mock.patch.object(ndclient.Subsonic, "call", call), self.assertRaises(SystemExit):
            playweb.report(user, {"play": "play-0001", "song": "s1", "listened": 120}, RuntimeError)
        playweb._NOW.clear()

    def test_the_server_stops_before_navidrome_hears_of_it(self):
        """31 Dec 2026, a bug search with Codex: the play was marked as counted before it was sent, and stayed lost."""
        self.report(0); self.age(150)
        self.stop_before("scrobble.view")
        self.assertEqual((self.nd.counts, playweb.plays("nd-user")[0]["counted"]), ([], playweb.SENDING))
        self.assertTrue(self.report(125)[1]["counted"])
        self.assertTrue(self.report(126)[1]["counted"])
        self.assertEqual((self.nd.counts, playweb.plays("nd-user")[0]["counted"]), (["s1"], playweb.COUNTED))

    def test_the_server_stops_after_navidrome_has_it(self):
        self.report(0); self.age(150)
        self.assertTrue(self.report(120)[1]["counted"])
        con = playweb.connect()
        with con:
            con.execute("update player_plays set counted = ?", (playweb.SENDING,))
        con.close()
        self.assertTrue(self.report(125)[1]["counted"])
        self.assertEqual(self.nd.counts, ["s1"])

    def test_the_next_song_finishes_what_was_left(self):
        self.report(0); self.age(150)
        self.stop_before("scrobble.view")
        self.report(0, play="play-short", song="s3"); self.age(20, "play-short"); self.report(10, play="play-short", song="s3")
        self.assertEqual(self.nd.counts, ["s1"])                          # the short one wasn't heard long enough
        started = {p["song"]: p["started"] for p in playweb.plays("nd-user")}
        self.assertEqual(int(self.scrobbles("true")[0]["time"]), int(started["s1"] * 1000))
        self.report(0, play="play-third", song="s4")
        self.assertEqual(self.nd.counts, ["s1"])

    def test_a_newer_play_of_the_song_leaves_it_alone(self):
        self.report(0); self.age(150)
        self.stop_before("scrobble.view")
        self.nd.played["s1"] = "2099-01-01T00:00:00Z"                      # heard again in an app since: nobody can tell any more
        self.assertTrue(self.report(125)[1]["counted"])
        self.assertEqual(self.nd.counts, [])

    def test_two_reports_side_by_side_send_one(self):
        self.report(0); self.age(150)
        inside, go, real = threading.Event(), threading.Event(), ndclient.Subsonic.call

        def slow(sub, v, **k):
            if v == "scrobble.view":
                inside.set(); go.wait(10)
            return real(sub, v, **k)
        with mock.patch.object(ndclient.Subsonic, "call", slow):
            t = threading.Thread(target=self.report, args=(120,)); t.start()
            self.assertTrue(inside.wait(10))
            self.assertEqual(self.report(121)[:2], (200, {"ok": True, "counted": False}))      # nobody knows yet
            go.set(); t.join(10)
        self.assertEqual(self.nd.counts, ["s1"])
        self.assertEqual(playweb._NOW, set())
        self.assertTrue(self.report(122)[1]["counted"])

    def test_two_reports_side_by_side_and_navidrome_fails(self):
        """1 Jan 2027, a bug search with Codex: the second report said counted, and then the first one's call failed."""
        self.report(0); self.age(150)
        inside, go, got, real = threading.Event(), threading.Event(), [], ndclient.Subsonic.call

        def broken(sub, v, **k):
            if v == "scrobble.view":
                inside.set(); go.wait(10)
                raise ndclient.NDError("navidrome unreachable: TimeoutError")
            return real(sub, v, **k)
        with mock.patch.object(ndclient.Subsonic, "call", broken):
            t = threading.Thread(target=lambda: got.append(self.report(120)[0])); t.start()
            self.assertTrue(inside.wait(10))
            self.assertFalse(self.report(121)[1]["counted"])
            go.set(); t.join(10)
        self.assertEqual((got, self.nd.counts, playweb.plays("nd-user")[0]["counted"]), ([503], [], playweb.SENDING))
        self.assertTrue(self.report(122)[1]["counted"])                    # the next report brings it in, once
        self.assertEqual(self.nd.counts, ["s1"])

    def test_bad_reports(self):
        for kw in ({"play": "short"}, {"play": "bad id!!"}, {"song": "../x"}, {"reason": "bored"}):
            self.assertEqual(self.report(5, **kw)[0], 400, kw)
        self.assertEqual(self.report("NaN")[0], 200)
        self.assertEqual(self.report(5, song="gone", play="play-0002")[0], 404)
        self.report(0)
        self.assertEqual(self.report(5, song="s2")[0], 400)              # one play is one song

    def test_each_listener_has_their_own(self):
        self.report(0)
        self.assertEqual(playweb.plays("somebody-else"), [])

    def test_reading_makes_no_database(self):
        env = mock.patch.dict("os.environ", {"SONO_REQ_DB": str(self.tmp / "none.db")})
        env.start(); self.addCleanup(env.stop)
        self.assertEqual((playweb.plays("nd-user"), playweb.faults("u7")), ([], []))
        self.assertFalse(reqqueue.db_path().exists())


class NotASkipTest(PlayingTest):
    """A broken file and a closed page look like a skip to Navidrome: a start, no count, then another start."""

    def outcomes(self, reason):
        self.report(0, reason=reason)
        now = time.time()
        rows = [{"t": now, "title": "Song s1", "artist": "A", "user": "lis", "player": "web"},
                {"t": now + 20, "title": "Song s2", "artist": "A", "user": "lis", "player": "web"}]
        cand, dur, by_v = skipdata.lookups([("1", "Song s1", "A", 200), ("2", "Song s2", "A", 200)], [])
        ev, _ = skipdata.classify(skipdata.mark_faults(rows, playweb.faults("u7")), cand, dur, by_v, now + 30)
        return [e["outcome"] for e in ev]

    def test_error(self):
        self.assertEqual(self.outcomes("error"), ["unknown", "open"])

    def test_closed(self):
        self.assertEqual(self.outcomes("closed"), ["unknown", "open"])

    def test_next_is_a_skip(self):
        self.assertEqual(self.outcomes("next"), ["skipped", "open"])

    def test_one_fault_marks_one_start(self):
        rows = [{"t": 100.0, "title": "A"}, {"t": 130.0, "title": "A"}, {"t": 131.0, "title": "B"}]
        self.assertEqual([bool(r.get("fault")) for r in skipdata.mark_faults(rows, [(128.0, "A")])], [False, True, False])
        self.assertEqual(skipdata.mark_faults(rows, [(900.0, "A")]), rows)


if __name__ == "__main__":
    unittest.main()
