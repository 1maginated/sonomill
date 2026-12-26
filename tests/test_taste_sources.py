"""Roadmap 42a to 42e and 42d step 1 (15 to 19 Dec 2026): opt-in taste sources, Last.fm, YouTube history and MyAnimeList (taste_sources.py, docs/designs/taste-connectors-42.md)."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sonomill.listening import taste_sources as TS  # noqa: E402

NOW = 1_800_000_000.0


def lfm_pages(name="ana"):
    """A fake Last.fm: two top tracks, one loved, three recent scrobbles (one is a Sonomill play)."""
    def http(params, key):
        m = params["method"]
        if params["user"] == "ghost":
            return {"error": 6, "message": "User not found"}
        if params["user"] == "shy":
            return {"error": 17, "message": "Login: User required to be logged in"}
        if m == "user.gettoptracks":
            return {"toptracks": {"track": [
                {"name": "Blue Hour", "playcount": "40", "artist": {"name": "Tide"}},
                {"name": "Far Out (Remastered 2011)", "playcount": "12", "artist": {"name": "Moth & Co"}}]}}
        if m == "user.getlovedtracks":
            return {"lovedtracks": {"track": {"name": "Not Owned", "artist": {"name": "Stranger"}, "date": {"uts": "1799000000"}}}}
        if m == "user.getrecenttracks":
            return {"recenttracks": {"@attr": {"totalPages": "1"}, "track": [
                {"name": "Low Tide", "artist": {"#text": "Tide"}, "date": {"uts": str(int(NOW) - 3600)}},
                {"name": "Played Here", "artist": {"#text": "Echo"}, "date": {"uts": str(int(NOW) - 7200)}},
                {"name": "Now", "artist": {"#text": "Tide"}, "@attr": {"nowplaying": "true"}}]}}
        raise AssertionError(m)
    return http


SONGS = {
    "a": {"artist": "Tide", "title": "Blue Hour"},
    "b": {"artist": "Moth", "title": "Far Out"},
    "c": {"artist": "Tide", "title": "Something Else"},
    "d": {"artist": "Echo", "title": "Played Here"},
    "e": {"artist": "Nobody", "title": "Quiet"},
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for m in (mock.patch.object(TS, "folder", lambda uid=None: self.tmp / (uid or "u1")),
                  mock.patch.object(TS, "allowed", lambda source, cfg=None: self.on)):
            m.start()
            self.addCleanup(m.stop)
        self.on = True

    def connected(self, uid="u2"):
        TS.connect(uid, "lastfm", "ana", now=NOW - 10)
        TS.update(uid, "lastfm", now=NOW, fetch=lambda n, now, key: TS.fetch_lastfm(n, now, "k", http=lfm_pages()), key="k")


class LastfmReady(Base):
    """22 Dec 2026 (roadmap 75): Last.fm is offered only where the server can read it, and a listener's read tells."""

    def setUp(self):
        super().setUp()
        from sonomill.core import sonokeys
        self.keys, self.tested = {"lastfm_api_key": "k" * 32}, []
        for m in (mock.patch.object(sonokeys, "get", lambda n: self.keys.get(n, "")),
                  mock.patch.object(sonokeys, "last_test", lambda n: {"ok": self.tested[-1]} if self.tested else None),
                  mock.patch.object(sonokeys, "record_test", lambda n, ok, why, at=None: self.tested.append(ok))):
            m.start()
            self.addCleanup(m.stop)

    def ready(self):
        return {s["id"]: s["ready"] for s in TS.view("u2")["sources"]}

    def read(self, answer):
        TS.connect("u2", "lastfm", "ana", now=NOW - 10)

        def fetch(name, now, key):
            if isinstance(answer, Exception):
                raise answer
            return {"top": [], "loved": [], "recent": []}
        TS.update("u2", "lastfm", now=NOW, fetch=fetch)

    def test_a_refused_key_stops_the_offer_and_an_answer_brings_it_back(self):
        self.assertEqual([s["id"] for s in TS.view("u2")["sources"]][:2], ["listenbrainz", "lastfm"])
        self.assertTrue(self.ready()["lastfm"])                            # nobody has tried yet
        self.read(TS.TasteError(402, "Pro only"))
        self.assertFalse(self.ready()["lastfm"])
        self.assertTrue(self.ready()["listenbrainz"])
        self.read(TS.TasteError(402, "Pro only"))
        self.read(TS.TasteError(404, "no such user"))                       # says nothing about the key
        self.assertEqual(self.tested, [False])                             # written once, when it was news
        self.read(None)
        self.assertEqual(self.tested, [False, True])
        self.assertTrue(self.ready()["lastfm"])

    def test_no_key(self):
        self.keys.clear()
        self.assertFalse(self.ready()["lastfm"])

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_the_page_shows_no_form_for_it(self):
        import subprocess
        js = (Path(__file__).resolve().parents[1] / "sonoweb" / "static" / "taste.js").read_text(encoding="utf-8")
        rows = [{"id": "lastfm", "name": "Last.fm", "kind": "name", "connected": False, "ready": r} for r in (False, True)]
        script = "const window = {};\n%s\nconsole.log(JSON.stringify(%s.map(window.SonoTaste._row)));" % (js, json.dumps(rows))
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        off, on = json.loads(out.stdout)
        self.assertNotIn("<form", off)
        self.assertIn("can't read Last.fm right now", off)
        self.assertIn("<form", on)


class Connect(Base):
    def test_nothing_is_connected_by_default(self):
        self.assertEqual(TS.load("u2")["sources"], {})
        self.assertEqual(TS.cap("u2"), 0.0)
        self.assertEqual(TS.signals("u2", SONGS), {})

    def test_connect_checks_the_name_and_the_admin_switch(self):
        with self.assertRaises(TS.TasteError):
            TS.connect("u2", "lastfm", "no spaces allowed")
        with self.assertRaises(TS.TasteError):
            TS.connect("u2", "spotify", "ana")
        self.on = False
        with self.assertRaises(TS.TasteError) as e:
            TS.connect("u2", "lastfm", "ana")
        self.assertEqual(e.exception.code, 403)

    def test_connect_asks_for_a_read_and_keeps_listeners_apart(self):
        TS.connect("u2", "lastfm", "ana", now=NOW)
        e = TS.load("u2")["sources"]["lastfm"]
        self.assertEqual(e["user"], "ana")
        self.assertTrue(TS.due(e, NOW))
        self.assertEqual(TS.load("u3")["sources"], {})
        self.assertTrue(TS.view("u2")["sources"][1]["pending"])

    def test_disconnect_deletes_the_data_at_once(self):
        self.connected()
        self.assertTrue(TS.data_path("u2", "lastfm").exists())
        TS.disconnect("u2", "lastfm")
        self.assertFalse(TS.data_path("u2", "lastfm").exists())
        self.assertEqual(TS.load("u2")["sources"], {})
        self.assertEqual(TS.signals("u2", SONGS), {})

    def test_a_new_user_name_drops_the_old_data(self):
        self.connected()
        TS.connect("u2", "lastfm", "bea", now=NOW + 5)
        self.assertFalse(TS.data_path("u2", "lastfm").exists())

    def test_levels(self):
        self.connected()
        self.assertEqual(TS.cap("u2"), 0.10)
        TS.set_level("u2", "more")
        self.assertEqual(TS.cap("u2"), 0.20)
        TS.set_level("u2", "off")
        self.assertEqual(TS.cap("u2"), 0.0)
        self.assertEqual(TS.signals("u2", SONGS), {})
        with self.assertRaises(TS.TasteError):
            TS.set_level("u2", "max")


class Fetch(Base):
    def test_keeps_only_artist_title_and_counts_or_dates(self):
        d = TS.fetch_lastfm("ana", NOW, "k", http=lfm_pages())
        self.assertEqual(d["top"][0], {"artist": "Tide", "title": "Blue Hour", "count": 40})
        self.assertEqual(d["loved"], [{"artist": "Stranger", "title": "Not Owned", "uts": 1799000000}])
        self.assertEqual(len(d["recent"]), 2)          # the "now playing" row is left out
        for r in d["recent"]:
            self.assertEqual(set(r), {"artist", "title", "uts"})

    def test_plain_errors(self):
        with self.assertRaises(TS.TasteError) as e:
            TS.fetch_lastfm("ghost", NOW, "k", http=lfm_pages())
        self.assertIn("no user called ghost", e.exception.msg)
        with self.assertRaises(TS.TasteError) as e:
            TS.fetch_lastfm("shy", NOW, "k", http=lfm_pages())
        self.assertIn("private", e.exception.msg)
        with self.assertRaises(TS.TasteError) as e:
            TS.fetch_lastfm("ana", NOW, "", http=lfm_pages())
        self.assertIn("no Last.fm key", e.exception.msg)

    def test_errors_are_shown_and_old_data_stays(self):
        self.connected()
        before = TS.data_path("u2", "lastfm").read_text()
        TS.ask_update("u2", "lastfm", now=NOW + 1)

        def down(n, now, key):
            raise OSError("down")
        TS.update("u2", "lastfm", now=NOW + 2, fetch=down, key="k")
        self.assertIn("couldn't be reached", TS.load("u2")["sources"]["lastfm"]["error"])
        self.assertEqual(TS.data_path("u2", "lastfm").read_text(), before)

    def test_due_after_a_week_or_on_request(self):
        e = {"user": "ana", "updated_at": NOW, "wanted_at": NOW - 5}
        self.assertFalse(TS.due(e, NOW + 60))
        self.assertTrue(TS.due(e, NOW + TS.WEEK_S))
        e["wanted_at"] = NOW + 1
        self.assertTrue(TS.due(e, NOW + 60))

    def test_update_due_reads_only_what_is_due(self):
        self.connected("u2")
        calls = []
        with mock.patch.object(TS, "update", lambda uid, source, now=None: calls.append(uid) or {"matched": 1}):
            TS.update_due(now=NOW + 60, uids=["u2", "u3"])
        self.assertEqual(calls, [])


class Signals(Base):
    def test_song_and_artist_matches_with_reasons(self):
        self.connected()
        sig = TS.signals("u2", SONGS)
        self.assertEqual(sig["a"][1], "one of your top songs on Last.fm")
        self.assertIn("b", sig)                        # "Moth & Co" / "(Remastered 2011)" still match
        self.assertIn("you play Tide on Last.fm", sig["c"][1])
        self.assertNotIn("e", sig)
        for v, _why in sig.values():
            self.assertTrue(0 < v <= 1)

    def test_sonomill_own_plays_are_not_counted_twice(self):
        self.connected()
        mine = TS.signals("u2", SONGS, sonomill_plays=[(NOW - 7200 + 30, "d")])
        theirs = TS.signals("u2", SONGS)
        self.assertIn("d", theirs)
        self.assertNotIn("d", mine)

    def test_boost_is_capped_at_the_share(self):
        for share in (0.10, 0.20):
            for base in (0.05, 0.4, 1.2):
                out = TS.boost(base, 1.0, share)
                self.assertAlmostEqual((out - base) / out, share)
                self.assertLess((TS.boost(base, 0.5, share) - base) / TS.boost(base, 0.5, share), share)
        self.assertEqual(TS.boost(-0.1, 1.0, 0.2), -0.1)
        self.assertEqual(TS.boost(0.3, 1.0, 0.0), 0.3)


class Discovery(Base):
    def test_picks_songs_not_owned_up_to_the_limit(self):
        self.connected()
        owned = {TS.norm("Blue Hour")}
        picks = TS.discovery_picks("u2", lambda a, t: TS.norm(t) in owned, limit=5)
        self.assertEqual(picks[0], ("Stranger", "Not Owned", "loved on Last.fm", "lastfm"))
        self.assertNotIn("Blue Hour", [t for _a, t, _w, _s in picks])
        self.assertEqual(len(TS.discovery_picks("u2", lambda a, t: False, limit=1)), 1)
        self.assertEqual(TS.discovery_limit(20), 5)

    def test_nothing_when_off(self):
        self.connected()
        TS.set_level("u2", "off")
        self.assertEqual(TS.discovery_picks("u2", lambda a, t: False, limit=5), [])


class View(Base):
    def test_view_shows_counts_never_the_data(self):
        self.connected()
        v = TS.view("u2", cfg={})
        row = v["sources"][1]
        self.assertEqual((row["id"], row["user"], row["connected"]), ("lastfm", "ana", True))
        self.assertNotIn("Blue Hour", json.dumps(v))


class LastRead(Base):
    """22 Dec 2026: three sources showed as connected for days on a server whose sync never read them."""
    def row(self, now):
        return TS.view("u2", cfg={}, now=now)["sources"][1]

    def test_a_source_that_was_never_read_says_so_after_an_hour(self):
        TS.connect("u2", "lastfm", "ana", now=NOW, cfg={})
        self.assertEqual((self.row(NOW + 600)["read_at"], self.row(NOW + 600)["late_since"]), (None, None))
        self.assertEqual(self.row(NOW + 7 * DAY)["late_since"], NOW)
        self.assertEqual(TS.waiting("u2", NOW + 7 * DAY, {}), {"lastfm": NOW})
        self.on = False
        self.assertEqual(TS.waiting("u2", NOW + 7 * DAY, {}), {}, "switched off by the admin: not late")

    def test_a_weekly_read_that_does_not_come(self):
        self.connected()
        read = self.row(NOW)["read_at"]
        self.assertEqual(read, TS.load("u2")["sources"]["lastfm"]["updated_at"])
        self.assertIsNone(self.row(read + TS.WEEK_S + 600)["late_since"])
        self.assertEqual(self.row(read + 9 * DAY)["late_since"], read + TS.WEEK_S)

    def fail(self, now, error=None):
        def down(n, at, key):
            raise error or OSError("down")
        TS.update("u2", "lastfm", now=now, fetch=down, key="k")
        return TS.load("u2")["sources"]["lastfm"]

    def test_a_failed_read_is_not_a_read_and_the_wait_grows(self):
        self.connected()
        read = self.row(NOW)["read_at"]
        now, waits = read + 7 * DAY, []
        for _ in range(7):
            entry = self.fail(now)
            waits.append(TS._due_at(entry) - now)
            self.assertFalse(TS.due(entry, now + waits[-1] - 1))
            self.assertTrue(TS.due(entry, now + waits[-1]))
            now += waits[-1]
        self.assertEqual(waits, [600, 1800, 7200, 21600, DAY, DAY, DAY])
        self.assertEqual((entry["read_at"], self.row(now)["read_at"]), (read, read))
        self.assertEqual(self.row(now)["next_at"], now)
        TS.update("u2", "lastfm", now=now, fetch=lambda n, at, key: {"top": []}, key="k")
        entry = TS.load("u2")["sources"]["lastfm"]
        self.assertEqual((entry["error"], entry["fails"], entry["read_at"], TS._due_at(entry)), ("", 0, now, now + TS.WEEK_S))

    def test_what_will_not_mend_by_itself_is_tried_once_a_day(self):
        self.connected()
        entry = self.fail(NOW + DAY, TS.TasteError(404, "Last.fm has no user called ana."))
        self.assertEqual(TS._due_at(entry), NOW + 2 * DAY)
        TS.ask_update("u2", "lastfm", now=NOW + DAY + 60)
        self.assertTrue(TS.due(TS.load("u2")["sources"]["lastfm"], NOW + DAY + 60), "Update now doesn't wait")

    def test_a_failure_noted_by_an_older_version_is_tried_again_soon(self):
        e = {"user": "ana", "updated_at": NOW, "wanted_at": NOW - 5, "error": "Last.fm couldn't be reached (HTTPError)."}
        self.assertTrue(TS.due(e, NOW + 600))

    def test_an_entry_from_an_older_version(self):
        self.connected()
        d = TS.load("u2")
        good = d["sources"]["lastfm"].pop("read_at")
        TS._save("u2", d)
        self.assertEqual(self.row(NOW)["read_at"], good)
        d["sources"]["lastfm"].update(updated_at=good + 50, error="It failed.")
        TS._save("u2", d)
        self.assertEqual(self.row(NOW)["read_at"], good, "from the kept data")

    def test_an_uploaded_history_is_never_late(self):
        TS.import_youtube("u2", yt_rows(), NOW, {})
        self.assertEqual(TS.waiting("u2", NOW + 300 * DAY, {}), {})

    def test_status_says_when(self):
        import contextlib
        import io
        TS.connect("u2", "lastfm", "ana", now=NOW - 7 * DAY, cfg={})
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(TS.time, "time", lambda: NOW):
            TS.main(["status", "--uid", "u2"])
        self.assertIn("Last.fm (not read yet, a read has been due since ", out.getvalue())

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_the_page_says_it_plainly(self):
        import subprocess
        import time
        js = (Path(__file__).resolve().parents[1] / "sonoweb" / "static" / "taste.js").read_text(encoding="utf-8")
        now = time.time()
        base = {"id": "lastfm", "name": "Last.fm", "kind": "name", "matched": 1200, "error": "", "pending": False,
                "read_at": None, "late_since": None}
        rows = [dict(base, pending=True), dict(base, pending=True, late_since=now - 7 * DAY),
                dict(base, read_at=now - 9 * DAY, late_since=now - 2 * DAY), dict(base, read_at=now - 2 * DAY),
                dict(base, read_at=now - 8 * DAY, error="Last.fm couldn't be reached from this server.", next_at=now + 1800),
                dict(base, error="It failed.", next_at=now + DAY)]
        script = "const window = {};\n%s\nconsole.log(JSON.stringify(%s.map(window.SonoTaste._state)));" % (js, json.dumps(rows))
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        soon, never, late, fine, failed, first = json.loads(out.stdout)
        self.assertIn("in the next few minutes", soon)
        self.assertIn("Not read yet. The next read was due 7 days ago, so this server isn't doing it.", never)
        self.assertIn("1,200 different songs. Read 9 days ago. The next read was due 2 days ago", late)
        self.assertIn("1,200 different songs. Read 2 days ago.", fine)
        self.assertIn("What was read 8 days ago still counts. Next try in about 30 minutes.", failed)
        self.assertIn("It failed. Nothing has been read yet. Next try tomorrow.", first)

    def test_text_keeps_its_width_beside_a_form(self):
        css = (Path(__file__).resolve().parents[1] / "sonoweb" / "static" / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.tastecard \.taste-src \.what \{ flex: 1 1 2\d\dpx; \}")


class CleanNames(Base):
    """22 Dec 2026, live test: a YouTube song's title in the library list is its video title, which no other service uses."""
    RAW = {"v": {"artist": "Tide", "title": "Tide - Tide - Blue Hour (Official Video)", "tag": ("Tide", "Blue Hour")},
           "w": {"artist": "Uploads4U", "title": "Moth - Far Out [HQ]", "tag": ("Moth", "Far Out")}}

    def rows(self):
        return {"recent": [{"artist": "Moth", "title": "Far Out", "uts": NOW - 7200}] * 3,
                "loved": [{"artist": "Tide", "title": "Blue Hour"}], "picks": [{"artist": "Tide", "title": "Blue Hour",
                                                                                "list": "weekly-jams"}]}

    def setUp(self):
        super().setUp()
        TS.connect("u2", "listenbrainz", "ana", now=NOW - 10)
        with mock.patch.object(TS, "_lb_pick_strength", lambda r: 0.6), mock.patch.object(TS, "_lb_pick_why", lambda r: "picked"):
            TS.update("u2", "listenbrainz", now=NOW, fetch=lambda n, now, key: self.rows())

    def test_songs_are_matched_by_their_tags(self):
        with mock.patch.object(TS, "_lb_pick_strength", lambda r: 0.6), mock.patch.object(TS, "_lb_pick_why", lambda r: "picked"):
            sig = TS.signals("u2", self.RAW)
            self.assertEqual(sig["v"], (1.0, "you loved this on ListenBrainz"))
            self.assertEqual(sig["w"][1], "you play this on ListenBrainz")
            # the same three plays, already counted here: known by the tag too
            self.assertNotIn("w", TS.signals("u2", self.RAW, sonomill_plays=[(NOW - 7200 + 5, "w")]))

    def test_the_library_list_keeps_the_tags(self):
        from sonomill.listening import digest
        meta = {"abcdefghijk": {"title": "Tide - Tide - Blue Hour (Official Video)"}}
        with mock.patch.object(digest, "read_last", lambda p: meta if p == digest.META else {}), \
                mock.patch.object(digest, "full_positions", lambda: {}):
            songs, _ = digest.build_songs({"songs": [("n1", "Everything/abcdefghijk.mp3", "Blue Hour", "Tide", 200, "")]})
        s = songs["abcdefghijk"]
        self.assertEqual((s["title"], s["tag"]), (meta["abcdefghijk"]["title"], ("Tide", "Blue Hour")))

    def test_songs_without_tags_match_as_before(self):
        self.assertEqual(TS.song_keys({"artist": "Tide", "title": "Blue Hour"}), [("tide", "blue hour")])
        self.assertEqual(TS.song_keys({"artist": "", "title": "x", "tag": ("", "")}), [])

    def test_the_page_counts_songs_not_rows(self):
        row = next(r for r in TS.view("u2", now=NOW)["sources"] if r["id"] == "listenbrainz")
        self.assertEqual(row["matched"], 2)                       # 5 rows: 3 plays of one song, one loved, the same one picked


class Answers(Base):
    """What each service really sent, in the sentence the listener reads."""
    def opener(self, *answers):
        import io
        import urllib.error
        left = list(answers)

        class Reply(io.BytesIO):
            status = 200

        def open_(req, timeout=0):
            status, body = left.pop(0)
            if status >= 400:
                raise urllib.error.HTTPError(req.full_url, status, "x", {}, io.BytesIO(body))
            r = Reply(body)
            r.status = status
            return r
        return open_

    def lastfm(self, status, body):
        with self.assertRaises(TS.TasteError) as e:
            TS.fetch_lastfm("ana", NOW, "k", http=lambda p, k: TS._http(p, k, self.opener((status, body))))
        return e.exception

    def test_lastfm_explains_itself_in_the_body_of_an_http_error(self):
        self.assertIn("no user called ana", self.lastfm(404, b'{"error": 6, "message": "User not found"}').msg)
        self.assertIn("private", self.lastfm(403, b'{"error": 17, "message": "Login required"}').msg)
        key = self.lastfm(403, b'{"error": 10, "message": "Invalid API key"}')
        self.assertEqual((key.code, "doesn't accept this server's API key" in key.msg), (403, True))
        pro = self.lastfm(403, b'{"error": 33, "message": "Pro Required"}')
        self.assertEqual((pro.code, "Last.fm Pro" in pro.msg), (402, True))
        self.connected()
        TS.update("u2", "lastfm", now=NOW + 60, fetch=mock.Mock(side_effect=pro), key="k")
        self.assertEqual(TS._due_at(TS.load("u2")["sources"]["lastfm"]), NOW + 60 + TS.WEEK_S, "not an outage")
        self.assertEqual(self.lastfm(500, b"oops").msg, "Last.fm answered with HTTP 500.")
        self.assertIn("wasn't data", self.lastfm(200, b"<html>").msg)

    def get(self, *answers):
        self.slept = []
        return TS._get_json(TS.LB_API + "user/ana/listens", None, self.opener(*answers), self.slept.append)

    def test_an_empty_answer_is_nothing_not_an_error(self):
        self.assertEqual(self.get((204, b"")), (204, None))
        self.assertEqual(self.get((200, b'{"a": 1}')), (200, {"a": 1}))

    def test_a_web_page_is_named_with_its_service(self):
        with self.assertRaises(TS.TasteError) as e:
            self.get((200, b"<html>hello"))
        self.assertIn("ListenBrainz's answer wasn't data", e.exception.msg)

    def test_a_busy_service_is_asked_once_more(self):
        self.assertEqual(self.get((503, b""), (200, b"[]")), (200, []))
        self.assertEqual(self.slept, [TS.BUSY_WAIT_S])
        self.assertEqual(self.get((503, b""), (503, b"")), (503, None))
        self.assertEqual(self.get((404, b"")), (404, None))
        self.assertEqual(self.slept, [])

    def test_unexpected_errors_are_sentences(self):
        import urllib.error
        self.assertEqual(TS._why("Last.fm", TimeoutError()), "Last.fm didn't answer in time.")
        self.assertEqual(TS._why("Last.fm", urllib.error.URLError(OSError(11001, "getaddrinfo failed"))),
                         "Last.fm couldn't be reached from this server.")
        self.assertIn("(KeyError)", TS._why("Last.fm", KeyError("x")))


DAY = 86400


def yt_rows(now=NOW):
    """What the listener page sends from watch-history.json: one line per video, counted."""
    return [
        {"title": "Watched Blue Hour", "channel": "Tide - Topic", "count": 3, "last": now - DAY},
        {"title": "Moth & Co - Far Out (Official Video)", "channel": "Moth & Co", "count": 1, "last": now - 2 * DAY},
        {"title": "Watched Northern Song", "channel": "Aurora Band", "count": 4, "last": now - 3 * DAY, "music": True},
        {"title": "Big Hit - Clip", "channel": "SomeVEVO", "count": 2, "last": now - 3 * DAY},
        {"title": "How to fix a sink", "channel": "Home Help", "count": 5, "last": now - DAY},     # not music
        {"title": "Reaction - Blue Hour", "channel": "Reacts Daily", "count": 2, "last": now - DAY},  # dash, other channel
        {"title": "Watched Old Song", "channel": "Tide - Topic", "count": 9, "last": now - 120 * DAY},  # too old
        {"title": "Watched Blue Hour", "channel": "Tide - Topic", "count": 2, "last": now - 5 * DAY},    # same song again
        "junk", {"title": "x", "channel": "y - Topic", "count": "many", "last": now},
    ]


class YouTube(Base):
    def test_only_recent_music_is_kept(self):
        d = TS.parse_youtube(yt_rows(), NOW)
        got = {(r["artist"], r["title"]): r["count"] for r in d["songs"]}
        self.assertEqual(got[("Tide", "Blue Hour")], 5)
        self.assertIn(("Moth & Co", "Far Out (Official Video)"), got)
        self.assertIn(("Aurora Band", "Northern Song"), got)
        self.assertIn(("Big Hit", "Clip"), got)                     # VEVO: artist from the title
        titles = json.dumps(d)
        for gone in ("sink", "Reaction", "Old Song", "titleUrl"):
            self.assertNotIn(gone, titles)
        self.assertEqual(d["songs"][0]["title"], "Blue Hour")            # most watched first

    def test_import_connects_and_feeds_ranking_and_discovery(self):
        TS.import_youtube("u2", yt_rows(), NOW)
        v = TS.view("u2", cfg={})
        row = next(r for r in v["sources"] if r["id"] == "youtube")
        self.assertEqual((row["connected"], row["kind"], row["matched"]), (True, "file", 4))
        self.assertNotIn("Northern", json.dumps(v))
        sig = TS.signals("u2", {"s1": {"artist": "Tide", "title": "Blue Hour"}, "s2": {"artist": "Aurora Band", "title": "Other"}})
        self.assertEqual(sig["s1"][1], "you watch this on YouTube")
        self.assertIn("on YouTube", sig["s2"][1])
        picks = TS.discovery_picks("u2", lambda a, t: False, 10)
        self.assertEqual({p[3] for p in picks}, {"youtube"})
        self.assertNotIn("Far Out (Official Video)", [p[1] for p in picks])  # watched once: not a Discovery pick
        self.assertEqual(picks[0][:2], ("Tide", "Blue Hour"))

    def test_an_upload_replaces_the_last_and_disconnect_deletes(self):
        TS.import_youtube("u2", yt_rows(), NOW)
        TS.import_youtube("u2", [{"title": "Watched New One", "channel": "Fresh - Topic", "count": 1, "last": NOW}], NOW)
        self.assertEqual([r["title"] for r in json.loads(TS.data_path("u2", "youtube").read_text())["songs"]], ["New One"])
        TS.disconnect("u2", "youtube")
        self.assertFalse(TS.data_path("u2", "youtube").exists())

    def test_nothing_musical_or_bad_shape_is_refused(self):
        for bad in ([{"title": "How to fix a sink", "channel": "Home Help", "count": 1, "last": NOW}], {"rows": 1}, None):
            with self.assertRaises(TS.TasteError):
                TS.import_youtube("u2", bad, NOW)
        self.assertNotIn("youtube", TS.load("u2")["sources"])

    def test_never_read_on_a_schedule_or_by_name(self):
        TS.import_youtube("u2", yt_rows(), NOW)
        self.assertFalse(TS.due(TS.load("u2")["sources"]["youtube"], NOW + 30 * DAY, "youtube"))
        with self.assertRaises(TS.TasteError):
            TS.ask_update("u2", "youtube")
        with self.assertRaises(TS.TasteError):
            TS.connect("u2", "youtube", "ana")

    def test_both_sources_together(self):
        self.connected()
        TS.import_youtube("u2", yt_rows(), NOW)
        tracks, artists = TS.taste_counts("u2")
        self.assertEqual(tracks[("tide", "blue hour")][1], "one of your top songs on Last.fm")   # the stronger reason wins
        self.assertIn(("aurora band", "northern song"), tracks)


class Matching(unittest.TestCase):
    """15 Dec 2026 (code scanning alert 82): artist and title matching runs on a listener's own data, so a hostile name
    (thousands of spaces or brackets) must not stall it. Before the fix, 20,000 spaces took about 17 seconds."""

    def test_same_answers_as_before(self):
        cases = {"Blue Hour (Live) [2019]": "blue hour", "Song feat. Someone": "song", "Song ft Someone": "song",
                 "Song  with  You": "song", "H\u00e9llo W\u00f6rld": "hello world", "A (b [c) d] e": "a d e",
                 "Song (unclosed": "song unclosed", "Withheld": "withheld", "Song\tfeat.\tX": "song", "": "", None: ""}
        for raw, want in cases.items():
            self.assertEqual(TS.norm(raw), want, raw)
        artists = {"Drake, Future": "drake", "Tyler x Kali": "tyler", "Tyler X Kali": "tyler x kali",
                   "Simon and Garfunkel": "simon", "Hall & Oates": "hall", "A \u2022 B": "a", "Song\tfeat.\tX": "song"}
        for raw, want in artists.items():
            self.assertEqual(TS.norm_artist(raw), want, raw)

    def test_hostile_names_are_fast(self):
        import time
        for s in (" " * 50000 + "x", "(" * 50000, "a" + " " * 50000 + "b", "[a" * 25000, " feat" * 10000, " x" * 25000,
                  "," * 50000, "\t" * 50000 + "feat"):
            t = time.perf_counter()
            TS.norm(s)
            TS.norm_artist(s)
            self.assertLess(time.perf_counter() - t, 0.5, repr(s[:20]))

    def test_no_open_ended_whitespace_pattern(self):
        src = (Path(TS.__file__)).read_text(encoding="utf-8")
        start = src.index("# 15 Dec 2026 (code scanning alert 82)")
        block = src[start:src.index("def _plays_index(")]
        self.assertNotIn('r"\\s*', block)
        self.assertNotIn('r"\\s+', block)


class FakeApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


class FakeSettings:
    def __init__(self, on=True):
        self.on = on

    def dash(self):
        return {"taste_lastfm": self.on}


class FakeHandler:
    def __init__(self, uid):
        self.uid = uid

    def _session(self, listener=False):
        assert listener, "taste routes must ask for a listener session"
        return {"user": {"uid": self.uid, "username": "x"}}


class Web(Base):
    """sonoweb/tasteweb.py: the uid comes from the session; the request can't pick another listener."""
    def setUp(self):
        super().setUp()
        from sonoweb import tasteweb
        self.web = tasteweb

    def post(self, body, uid="u2", on=True):
        return self.web.post(FakeHandler(uid), body, FakeSettings(on), FakeApiError)

    def test_connect_level_disconnect(self):
        v = self.post({"action": "connect", "source": "lastfm", "user": "ana", "uid": "u3"})
        row = next(s for s in v["sources"] if s["id"] == "lastfm")
        self.assertTrue(row["connected"] and row["pending"])
        self.assertEqual(TS.load("u3")["sources"], {})                    # "uid" in the body is ignored
        self.assertEqual(self.post({"action": "level", "level": "more"})["level"], "more")
        self.assertEqual([lv["id"] for lv in v["levels"]], ["off", "little", "more"])
        v = self.post({"action": "disconnect", "source": "lastfm"})
        self.assertFalse(any(s["connected"] for s in v["sources"]))

    def test_errors_become_api_errors(self):
        with self.assertRaises(FakeApiError) as e:
            self.post({"action": "connect", "source": "lastfm", "user": "no spaces allowed"})
        self.assertEqual(e.exception.code, 400)
        with self.assertRaises(FakeApiError) as e:
            self.post({"action": "update", "source": "lastfm"})
        self.assertEqual(e.exception.code, 404)
        with self.assertRaises(FakeApiError):
            self.post({"action": "explode"})

    def test_admin_switch_off(self):
        self.on = False
        with self.assertRaises(FakeApiError) as e:
            self.post({"action": "connect", "source": "lastfm", "user": "ana"}, on=False)
        self.assertEqual(e.exception.code, 403)

    def test_get_shows_own_view(self):
        self.post({"action": "connect", "source": "lastfm", "user": "ana"})
        self.assertEqual(self.web.get(FakeHandler("u2"), FakeSettings(), FakeApiError)["sources"][1]["user"], "ana")
        self.assertEqual(self.web.get(FakeHandler("u3"), FakeSettings(), FakeApiError)["sources"][1]["user"], "")


class Paths(Base):
    def test_only_known_sources_make_a_path(self):
        self.assertEqual(TS.data_path("u2", "lastfm").name, "lastfm.json")
        for bad in ("../x", "/etc/passwd", "lastfm/..", "", None):
            with self.assertRaises(TS.TasteError):
                TS.data_path("u2", bad)


class Forget(Base):
    def test_forget_deletes_the_folder(self):
        self.connected()
        self.assertTrue((self.tmp / "u2").is_dir())
        TS.main(["forget", "--uid", "u2"])
        self.assertFalse((self.tmp / "u2").exists())


class UploadHandler(FakeHandler):
    def __init__(self, uid, raw, limit_hit=False):
        super().__init__(uid)
        import io
        self.rfile, self.raw = io.BytesIO(raw), raw

    def _content_length(self, limit):
        if len(self.raw) > limit:
            raise FakeApiError(413, "Too much data.")
        return len(self.raw)


class WebUpload(Base):
    def test_upload_keeps_only_reduced_rows(self):
        from sonoweb import tasteweb
        raw = json.dumps({"rows": yt_rows(now=__import__("time").time())}).encode()
        v = tasteweb.upload_youtube(UploadHandler("u2", raw), FakeSettings(), FakeApiError)
        self.assertTrue(next(r for r in v["sources"] if r["id"] == "youtube")["connected"])
        with self.assertRaises(FakeApiError) as e:
            tasteweb.upload_youtube(UploadHandler("u2", b"{not json"), FakeSettings(), FakeApiError)
        self.assertEqual(e.exception.code, 400)
        with self.assertRaises(FakeApiError) as e:
            tasteweb.upload_youtube(UploadHandler("u2", b"x" * (TS.YT_MAX_BYTES + 1)), FakeSettings(), FakeApiError)
        self.assertEqual(e.exception.code, 413)


def mal_get(calls=None, pages=1):
    """A fake MyAnimeList plus AnimeThemes. Show 1 is being watched, 2 scored 9, 3 scored 6 (left out), 4 dropped."""
    import urllib.parse as up

    def get(url, headers):
        if calls is not None:
            calls.append((url, dict(headers)))
        u = up.urlparse(url)
        q = dict(up.parse_qsl(u.query))
        if u.netloc == "api.myanimelist.net":
            name = up.unquote(u.path.split("/")[3])
            if name == "ghost":
                return 404, None
            if name == "shy":
                return 403, None
            off = int(q["offset"])
            if off == 0:
                rows = [{"node": {"id": 1, "title": "Sky Run"}, "list_status": {"status": "watching", "score": 0}},
                        {"node": {"id": 2, "title": "Iron Bloom"}, "list_status": {"status": "completed", "score": 9}},
                        {"node": {"id": 3, "title": "Meh"}, "list_status": {"status": "completed", "score": 6}},
                        {"node": {"id": 4, "title": "Gone"}, "list_status": {"status": "dropped", "score": 0}}]
                return 200, {"data": rows, "paging": {"next": "more"} if pages > 1 else {}}
            return 200, {"data": [], "paging": {}}
        if u.netloc == "api.animethemes.moe":
            ids = q["filter[external_id]"].split(",")
            anime = []
            if "1" in ids:
                anime.append({"resources": [{"site": "MyAnimeList", "external_id": 1}], "animethemes": [
                    {"type": "OP", "song": {"title": "Blue Hour", "artists": [{"name": "Tide"}, {"name": "Guest"}]}},
                    {"type": "IN", "song": {"title": "Insert", "artists": [{"name": "Tide"}]}}]})
            if "2" in ids:
                anime.append({"resources": [{"site": "AniList", "external_id": 2}, {"site": "MyAnimeList", "external_id": 2}],
                              "animethemes": [{"type": "ED", "song": {"title": "Rust", "artists": [{"name": "Stranger"}]}},
                                              {"type": "OP", "song": {"title": "No Artist", "artists": []}}]})
            anime.append({"resources": [{"site": "MyAnimeList", "external_id": 999}],
                          "animethemes": [{"type": "OP", "song": {"title": "Not Asked", "artists": [{"name": "X"}]}}]})
            return 200, {"anime": anime}
        raise AssertionError(url)
    return get


def lb_get(calls=None, pages=1, status=200):
    """A fake ListenBrainz: listens (one is a Sonomill play), one loved song, and two playlists made for the listener."""
    import urllib.parse as up
    JAMS, EXPL, OLD = ("11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222",
                       "33333333-3333-3333-3333-333333333333")

    def get(url, headers=None):
        u = up.urlparse(url)
        q = dict(up.parse_qsl(u.query))
        if calls is not None:
            calls.append((u.path, q))
        assert u.netloc == "api.listenbrainz.org", url
        if "/user/ghost/" in u.path or "/user/ghost/" in u.path.replace("feedback/", ""):
            return 404, None
        if status != 200:
            return status, None
        if u.path.endswith("/listens"):
            if pages > 1 and "max_ts" not in q:
                rows = [{"listened_at": int(NOW) - 60 - i, "track_metadata": {"artist_name": "Tide", "track_name": "Low Tide"}}
                        for i in range(100)]
                return 200, {"payload": {"count": 100, "listens": rows}}
            end = int(q.get("max_ts") or NOW)
            return 200, {"payload": {"count": 3, "listens": [r for r in [
                {"listened_at": int(NOW) - 3600, "track_metadata": {"artist_name": "Tide", "track_name": "Low Tide"}},
                {"listened_at": int(NOW) - 7200, "track_metadata": {"artist_name": "Echo", "track_name": "Played Here"}},
                {"listened_at": int(NOW) - 200 * 86400, "track_metadata": {"artist_name": "Old", "track_name": "Too Old"}},
                {"listened_at": "x", "track_metadata": {"artist_name": "Bad", "track_name": "Row"}}]
                if not isinstance(r["listened_at"], int) or r["listened_at"] < end]}}
        if u.path.endswith("/get-feedback"):
            assert q["score"] == "1"
            return 200, {"feedback": [{"score": 1, "recording_mbid": "m1",
                                       "track_metadata": {"artist_name": "Stranger", "track_name": "Not Owned"}},
                                      {"score": 1, "recording_mbid": "m2"}]}
        if u.path.endswith("/playlists/createdfor"):
            ext = lambda patch: {"https://musicbrainz.org/doc/jspf#playlist": {
                "additional_metadata": {"algorithm_metadata": {"source_patch": patch}}}}
            return 200, {"playlists": [
                {"playlist": {"title": "Weekly Jams for ana, week of 2026-12-14 Mon", "date": "2026-12-14T00:00:00+00:00",
                              "identifier": "https://listenbrainz.org/playlist/" + JAMS, "extension": ext("weekly-jams")}},
                {"playlist": {"title": "Weekly Jams for ana, week of 2026-12-07 Mon", "date": "2026-12-07T00:00:00+00:00",
                              "identifier": "https://listenbrainz.org/playlist/" + OLD, "extension": ext("weekly-jams")}},
                {"playlist": {"title": "Weekly Exploration for ana, week of 2026-12-14 Mon", "date": "2026-12-14T00:00:00+00:00",
                              "identifier": ["https://listenbrainz.org/playlist/" + EXPL]}},
                {"playlist": {"title": "Top Discoveries of 2026", "date": "2026-12-01", "identifier": "nope"}}]}
        if u.path.endswith("/playlist/" + JAMS):
            return 200, {"playlist": {"track": [{"title": "Blue Hour", "creator": "Tide"}, {"title": "", "creator": "X"}]}}
        if u.path.endswith("/playlist/" + EXPL):
            return 200, {"playlist": {"track": [{"title": "New Wave", "creator": "Far Band"}]}}
        if u.path.endswith("/playlist/" + OLD):
            raise AssertionError("an older week was read")
        raise AssertionError(url)
    return get


class ListenBrainz(Base):
    def test_keeps_only_reduced_rows_from_public_reads(self):
        calls = []
        d = TS.fetch_listenbrainz("ana", NOW, get=lb_get(calls), sleep=lambda s: None)
        self.assertEqual(d["loved"], [{"artist": "Stranger", "title": "Not Owned"}])
        self.assertEqual([(r["artist"], r["title"]) for r in d["recent"]], [("Tide", "Low Tide"), ("Echo", "Played Here")])
        self.assertEqual(d["picks"], [{"artist": "Tide", "title": "Blue Hour", "list": "weekly-jams"},
                                      {"artist": "Far Band", "title": "New Wave", "list": "weekly-exploration"}])
        self.assertEqual([(x["kind"], x["date"], x["songs"]) for x in d["lists"]],
                         [("weekly-jams", "2026-12-14", 1), ("weekly-exploration", "2026-12-14", 1)])
        self.assertFalse(any("token" in str(q).lower() for _p, q in calls))
        self.assertNotIn("stats", " ".join(p for p, _q in calls))     # totals can't tell Sonomill's own plays apart

    def test_listens_page_back_to_the_last_one_and_never_twice_in_a_second(self):
        calls, waits = [], []
        d = TS.fetch_listenbrainz("ana", NOW, get=lb_get(calls, pages=2), sleep=waits.append)
        pages = [q for p, q in calls if p.endswith("/listens")]
        self.assertEqual([q.get("max_ts") for q in pages], [None, str(int(NOW) - 60 - 99), str(int(NOW) - 200 * 86400)])
        self.assertEqual(waits, [1, 1])
        self.assertEqual((len(d["plays"]), d["back"]), (103, None))

    def test_plain_errors(self):
        with self.assertRaises(TS.TasteError) as e:
            TS.fetch_listenbrainz("ghost", NOW, get=lb_get(), sleep=lambda s: None)
        self.assertIn("no user called ghost", e.exception.msg)
        with self.assertRaises(TS.TasteError) as e:
            TS.fetch_listenbrainz("ana", NOW, get=lb_get(status=429))
        self.assertIn("slow down", e.exception.msg)

    def test_names(self):
        self.assertTrue(TS.NAME_RE["listenbrainz"].match("rob.k-2_x"))
        for bad in ("", "-dash", "a/b", "a b", "x" * 65, "../etc"):
            self.assertIsNone(TS.NAME_RE["listenbrainz"].match(bad), bad)

    def test_update_feeds_ranking_and_discovery_with_reasons(self):
        TS.connect("u2", "listenbrainz", "ana", now=NOW - 10)
        r = TS.update("u2", "listenbrainz", now=NOW, fetch=lambda n, now, key: TS.fetch_listenbrainz(n, now, key, get=lb_get(), sleep=lambda s: None))
        self.assertEqual(r["error"], "")
        self.assertEqual(r["matched"], 5)
        played = [(NOW - 7200 + 30, "d")]               # the Echo listen was a Sonomill play sent on by Navidrome
        sig = TS.signals("u2", SONGS, sonomill_plays=played)
        self.assertEqual(sig["a"], (0.6, "in your ListenBrainz Weekly Jams"))
        self.assertIn("ListenBrainz", sig["c"][1])      # Tide, from the listens
        self.assertNotIn("d", sig)
        picks = TS.discovery_picks("u2", lambda a, t: False, 5)
        self.assertEqual(picks[0], ("Stranger", "Not Owned", "loved on ListenBrainz", "listenbrainz"))
        self.assertIn(("Far Band", "New Wave", "in your ListenBrainz Weekly Exploration", "listenbrainz"), picks)

    def test_due_every_six_hours_and_never_needs_a_key(self):
        TS.connect("u2", "listenbrainz", "ana", now=NOW - 10)
        self.assertTrue(TS.due(TS.load("u2")["sources"]["listenbrainz"], NOW, "listenbrainz"))
        with mock.patch.object(TS, "fetch_listenbrainz", lambda n, now, key, have=None: self.assertEqual(key, "") or
                               {"recent": [], "loved": [], "picks": []}):
            self.assertEqual(TS.update("u2", "listenbrainz", now=NOW)["error"], "")
        entry = TS.load("u2")["sources"]["listenbrainz"]
        self.assertEqual([TS.due(entry, NOW + h * 3600, "listenbrainz") for h in (5, 6)], [False, True])
        self.assertTrue(TS.due(dict(entry, more=True), NOW + 3600, "listenbrainz"))      # older plays are still to come

    def test_switched_off_counts_nothing(self):
        TS.connect("u2", "listenbrainz", "ana", now=NOW - 10)
        TS.update("u2", "listenbrainz", now=NOW, fetch=lambda n, now, key: TS.fetch_listenbrainz(n, now, key, get=lb_get(), sleep=lambda s: None))
        self.on = False
        self.assertEqual(TS.taste_counts("u2", SONGS), ({}, {}))

    def test_page_and_admin_switch(self):
        root = Path(__file__).resolve().parents[1]
        js = (root / "sonoweb" / "static" / "taste.js").read_text(encoding="utf-8")
        self.assertIn("listenbrainz:", js)
        self.assertIn("Your music apps", js)
        from sonoweb import settings as S
        self.assertTrue(S.DASH_DEFAULTS["taste_listenbrainz"])
        self.assertIn("taste_listenbrainz", (root / "dashboard" / "static" / "app" / "js" / "pages" / "peoplesettings.js")
                      .read_text(encoding="utf-8"))


class MyAnimeList(Base):
    def test_keeps_only_openings_and_endings_of_watched_or_8_plus_shows(self):
        calls = []
        d = TS.fetch_mal("ana", NOW, "cid", get=mal_get(calls))
        self.assertEqual(d["shows"], 2)
        self.assertEqual([(t["artist"], t["title"], t["show"], t["kind"]) for t in d["themes"]],
                         [("Tide", "Blue Hour", "Sky Run", "OP"), ("Stranger", "Rust", "Iron Bloom", "ED")])
        self.assertEqual(d["themes"][0]["artists"], "Tide, Guest")
        mal_call = [c for c in calls if "myanimelist" in c[0]]
        self.assertEqual(mal_call[0][1], {"X-MAL-CLIENT-ID": "cid"})
        for url, headers in calls:
            if "animethemes" in url:
                self.assertEqual(headers, {})             # AnimeThemes never gets the key or the user name
                self.assertNotIn("ana", url)
        self.assertNotIn("Meh", json.dumps(d))           # the rest of the list isn't kept

    def test_pages_stop_when_the_list_ends(self):
        calls = []
        with mock.patch.object(TS, "MAL_PAGE", 4):          # a full page asks for the next one
            TS.fetch_mal("ana", NOW, "cid", get=mal_get(calls, pages=2))
        self.assertEqual(len([c for c in calls if "myanimelist" in c[0]]), 2)

    def test_plain_errors(self):
        for name, words in (("ghost", "no user called ghost"), ("shy", "isn't public")):
            with self.assertRaises(TS.TasteError) as e:
                TS.fetch_mal(name, NOW, "cid", get=mal_get())
            self.assertIn(words, e.exception.msg)
        with self.assertRaises(TS.TasteError) as e:
            TS.fetch_mal("ana", NOW, "", get=mal_get())
        self.assertIn("no MyAnimeList Client ID", e.exception.msg)

    def test_names(self):
        self.assertRaises(TS.TasteError, TS.connect, "u2", "mal", "a b", NOW)
        TS.connect("u2", "mal", "1_anime-fan", now=NOW)   # MyAnimeList names may start with a digit
        self.assertRaises(TS.TasteError, TS.connect, "u2", "lastfm", "1_anime-fan", NOW)

    def test_update_feeds_ranking_and_discovery_with_reasons(self):
        TS.connect("u2", "mal", "ana", now=NOW - 10)
        TS.update("u2", "mal", now=NOW, fetch=lambda n, now, key: TS.fetch_mal(n, now, key, get=mal_get()), key="cid")
        e = TS.load("u2")["sources"]["mal"]
        self.assertEqual((e["error"], e["matched"]), ("", 2))
        sig = TS.signals("u2", SONGS, [])
        self.assertIn("a", sig)
        self.assertEqual(sig["a"][1], "the opening of Sky Run, which you're watching on MyAnimeList")
        picks = TS.discovery_picks("u2", lambda a, t: (a, t) == ("Tide", "Blue Hour"), 5)
        self.assertEqual(picks, [("Stranger", "Rust", "the ending of Iron Bloom, which you scored 9 on MyAnimeList", "mal")])
        self.assertTrue(TS.due(e, NOW + TS.WEEK_S, "mal"))

    def test_update_errors_name_the_service(self):
        TS.connect("u2", "mal", "ana", now=NOW - 10)

        def down(n, now, key):
            raise OSError("down")
        TS.update("u2", "mal", now=NOW, fetch=down, key="cid")
        self.assertIn("MyAnimeList couldn't be reached", TS.load("u2")["sources"]["mal"]["error"])
        TS.update("u2", "mal", now=NOW + 1, fetch=lambda n, now, key: TS.fetch_mal(n, now, key, get=mal_get()), key="")
        self.assertIn("Client ID", TS.load("u2")["sources"]["mal"]["error"])

    def test_key_is_registered(self):
        from sonomill.core import sonokeys
        self.assertEqual(sonokeys.SERVICES["mal_client_id"]["kind"], "secret")
        self.assertIn("taste_sources.py", sonokeys.SERVICES["mal_client_id"]["used_by"])


def anilist_get(calls=None, chunks=1, answer=None):
    """A fake AniList in front of mal_get's AnimeThemes: the same four shows, one of them again in a list of the listener's own."""
    themes = mal_get(calls)

    def get(url, headers, post=None):
        if url != TS.ANILIST_API:
            return themes(url, headers)
        if calls is not None:
            calls.append((url, dict(headers), post))
        if answer:
            return answer
        entry = lambda mal, name, status, score=0: {"status": status, "score": score, "media": {"idMal": mal, "title": {"romaji": name}}}
        n = post["variables"]["chunk"]
        lists = [{"entries": [entry(1, "Sky Run", "CURRENT")]},
                 {"entries": [entry(2, "Iron Bloom", "COMPLETED", 9), entry(3, "Meh", "COMPLETED", 6), entry(None, "Nowhere Else", "COMPLETED", 10)]},
                 {"entries": [entry(4, "Gone", "DROPPED"), entry(2, "Iron Bloom", "COMPLETED", 9)]}] if n == 1 else []
        return 200, {"data": {"MediaListCollection": {"hasNextChunk": n < chunks, "lists": lists}}}
    return get


class AniList(Base):
    def test_the_same_songs_as_from_myanimelist_and_no_key(self):
        calls = []
        d = TS.fetch_anilist("ana", NOW, get=anilist_get(calls))
        self.assertEqual((d["shows"], d["themes"]), (2, TS.fetch_mal("ana", NOW, "cid", get=mal_get())["themes"]))
        asked = [c for c in calls if c[0] == TS.ANILIST_API]
        self.assertEqual((len(asked), asked[0][1], asked[0][2]["variables"]), (1, {}, {"name": "ana", "chunk": 1, "size": 500}))
        self.assertNotIn("ana", json.dumps([c for c in calls if c[0] != TS.ANILIST_API]))      # AnimeThemes never gets the name
        self.assertNotIn("Meh", json.dumps(d))

    def test_long_lists_come_in_parts_with_an_end(self):
        for chunks, reads in ((3, 3), (99, TS.ANILIST_CHUNKS)):
            calls = []
            TS.fetch_anilist("ana", NOW, get=anilist_get(calls, chunks=chunks))
            self.assertEqual([c[2]["variables"]["chunk"] for c in calls if c[0] == TS.ANILIST_API], list(range(1, reads + 1)))

    def test_plain_errors(self):
        for answer, code, words in (((404, None), 404, "profile isn't private"), ((403, None), 502, "HTTP 403"), ((429, None), 502, "HTTP 429"),
                                    ((200, {"data": None, "errors": [{"message": "x"}]}), 502, "didn't answer properly"), ((200, []), 502, "properly")):
            with self.assertRaises(TS.TasteError) as e:
                TS.fetch_anilist("ghost", NOW, get=anilist_get(answer=answer))
            self.assertEqual(e.exception.code, code)
            self.assertIn(words, e.exception.msg)

    def test_the_question_is_sent_as_json(self):
        sent = []

        class Answer:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self): return b'{"data": null}'

        def opener(req, timeout=None):
            sent.append((req.get_method(), req.get_header("Content-type"), json.loads(req.data)))
            return Answer()
        self.assertEqual(TS._get_json(TS.ANILIST_API, {}, opener=opener, post={"query": "q"}), (200, {"data": None}))
        self.assertEqual(sent, [("POST", "application/json", {"query": "q"})])

    def test_update_feeds_ranking_and_discovery_with_reasons(self):
        self.assertRaises(TS.TasteError, TS.connect, "u2", "anilist", "a b", NOW)
        TS.connect("u2", "anilist", "ana", now=NOW - 10)
        with mock.patch.object(TS, "fetch_anilist", lambda n, now, key: self.assertEqual(key, "") or REAL_ANILIST(n, now, key, get=anilist_get())):
            TS.update("u2", "anilist", now=NOW)
        e = TS.load("u2")["sources"]["anilist"]
        self.assertEqual((e["error"], e["matched"], TS.song_count("u2", "anilist")), ("", 2, 2))
        self.assertEqual(TS.signals("u2", SONGS, [])["a"][1], "the opening of Sky Run, which you're watching on AniList")
        self.assertIn(("Stranger", "Rust", "the ending of Iron Bloom, which you scored 9 on AniList", "anilist"),
                      TS.discovery_picks("u2", lambda a, t: False, 5))
        self.assertEqual([TS.due(e, NOW + s, "anilist") for s in (86400, TS.WEEK_S)], [False, True])
        TS.disconnect("u2", "anilist")
        self.assertFalse(TS.data_path("u2", "anilist").exists())

    def test_switch_and_page(self):
        from sonoweb import settings as S
        root = Path(__file__).resolve().parents[1]
        self.assertTrue(S.DASH_DEFAULTS["taste_anilist"])
        self.assertIn("taste_anilist", S.EDITABLE["listener_dashboard"])
        self.assertIn("    anilist:", (root / "sonoweb" / "static" / "taste.js").read_text(encoding="utf-8"))
        self.assertIn("taste_anilist", (root / "dashboard" / "static" / "app" / "js" / "pages" / "peoplesettings.js").read_text(encoding="utf-8"))


REAL_ANILIST = TS.fetch_anilist


class Wiring(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[1]

    def test_scheduler_and_server_task_read_due_sources(self):
        sched = json.loads((self.ROOT / "schedule.default.json").read_text(encoding="utf-8"))
        steps = json.dumps(sched)
        self.assertIn("taste_sources.py", steps)
        self.assertIn("taste_sources.py", (self.ROOT / "task-wrapper.ps1").read_text(encoding="ascii"))

    def test_admin_switch_and_page(self):
        from sonoweb import settings as S
        self.assertIn("taste_lastfm", S.EDITABLE["listener_dashboard"])
        self.assertIn("taste_youtube", S.EDITABLE["listener_dashboard"])
        self.assertIn("taste_mal", S.EDITABLE["listener_dashboard"])
        self.assertTrue(S.DASH_DEFAULTS["taste_mal"])
        self.assertTrue(S.DASH_DEFAULTS["taste_lastfm"])
        html = (self.ROOT / "sonoweb" / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("static/taste.js", html)
        js = (self.ROOT / "sonoweb" / "static" / "taste.js").read_text(encoding="utf-8")
        self.assertNotIn("style=", js)                                   # CSP style-src 'self'


if __name__ == "__main__":
    unittest.main()


def sp_rows(now=NOW):
    """What the listener page sends from Spotify's StreamingHistory files: one line per song, counted."""
    return [
        {"artist": "Tide", "title": "Blue Hour", "count": 12, "last": now - DAY},
        {"artist": "Aurora Band", "title": "Northern Song", "count": 3, "last": now - 40 * DAY},
        {"artist": "Once", "title": "Only Once", "count": 1, "last": now - 2 * DAY},
        {"artist": "Old", "title": "Last Year", "count": 50, "last": now - 400 * DAY},    # older than a year
        {"artist": "", "title": "No Artist", "count": 4, "last": now - DAY},
        {"artist": "tide", "title": "BLUE HOUR", "count": 2, "last": now - 3 * DAY},     # same song, other case
        "junk", {"artist": "x", "title": "y", "count": "many", "last": now},
    ]


class Spotify(Base):
    """42e (18 Dec): Spotify listening history from Spotify's own data download."""

    def test_only_last_year_songs_are_kept(self):
        d = TS.parse_spotify(sp_rows(), NOW)
        got = {(r["artist"], r["title"]): r["count"] for r in d["songs"]}
        self.assertEqual(got, {("Tide", "Blue Hour"): 14, ("Aurora Band", "Northern Song"): 3, ("Once", "Only Once"): 1})
        self.assertEqual(d["songs"][0]["title"], "Blue Hour")

    def test_import_connects_and_feeds_ranking_and_discovery(self):
        TS.import_spotify("u2", sp_rows(), NOW)
        v = TS.view("u2", cfg={})
        row = next(r for r in v["sources"] if r["id"] == "spotify")
        self.assertEqual((row["connected"], row["kind"], row["matched"], row["name"]), (True, "file", 3, "Spotify history"))
        self.assertNotIn("Northern", json.dumps(v))
        sig = TS.signals("u2", {"s1": {"artist": "Tide", "title": "Blue Hour"}, "s2": {"artist": "Aurora Band", "title": "Other"}})
        self.assertEqual(sig["s1"][1], "you play this on Spotify")
        self.assertIn("on Spotify", sig["s2"][1])
        picks = TS.discovery_picks("u2", lambda a, t: False, 10)
        self.assertEqual([p[:2] for p in picks], [("Tide", "Blue Hour"), ("Aurora Band", "Northern Song")])
        self.assertEqual(picks[0][2:], ("played 14 times on Spotify", "spotify"))

    def test_an_upload_replaces_the_last_and_disconnect_deletes(self):
        TS.import_spotify("u2", sp_rows(), NOW)
        TS.import_spotify("u2", [{"artist": "Fresh", "title": "New One", "count": 1, "last": NOW}], NOW)
        self.assertEqual([r["title"] for r in json.loads(TS.data_path("u2", "spotify").read_text())["songs"]], ["New One"])
        TS.disconnect("u2", "spotify")
        self.assertFalse(TS.data_path("u2", "spotify").exists())

    def test_empty_or_bad_shape_is_refused_and_switch_off(self):
        for bad in ([sp_rows()[3]], {"rows": 1}, None, []):
            with self.assertRaises(TS.TasteError):
                TS.import_spotify("u2", bad, NOW)
        self.on = False
        with self.assertRaises(TS.TasteError) as e:
            TS.import_spotify("u2", sp_rows(), NOW)
        self.assertEqual(e.exception.code, 403)
        self.assertNotIn("spotify", TS.load("u2")["sources"])

    def test_never_read_on_a_schedule_or_by_name(self):
        TS.import_spotify("u2", sp_rows(), NOW)
        self.assertFalse(TS.due(TS.load("u2")["sources"]["spotify"], NOW + 30 * DAY, "spotify"))
        with self.assertRaises(TS.TasteError):
            TS.connect("u2", "spotify", "ana")

    def test_web_upload(self):
        from sonoweb import tasteweb
        raw = json.dumps({"rows": sp_rows(now=__import__("time").time())}).encode()
        v = tasteweb.upload(UploadHandler("u2", raw), "spotify", FakeSettings(), FakeApiError)
        self.assertTrue(next(r for r in v["sources"] if r["id"] == "spotify")["connected"])
        with self.assertRaises(FakeApiError) as e:
            tasteweb.upload(UploadHandler("u2", b"x" * (TS.SP_MAX_BYTES + 1)), "spotify", FakeSettings(), FakeApiError)
        self.assertEqual(e.exception.code, 413)
        with self.assertRaises(FakeApiError) as e:
            tasteweb.upload(UploadHandler("u2", raw), "lastfm", FakeSettings(), FakeApiError)
        self.assertEqual(e.exception.code, 404)
