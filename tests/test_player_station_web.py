r"""The player's station and choices on the listener page (roadmap 79d, sonoweb/stationweb.py): what the page may ask, what steers the
next songs, and what it is told about each. The library, the plays and Navidrome are made up; nothing here reads the live server.
    python -m unittest tests.test_player_station_web -v
"""
import gc
import json
import sqlite3
import time
import unittest
import weakref
from unittest import mock

import numpy as np

from sonomill.audio import similar_service
from sonomill.core import ndread, users
from sonomill.listening import mixsongs, skipdata
from sonomill.mixes import station
from sonoweb import handoffweb, mydash, ndclient, playweb, server, stationweb, wordsweb
from tests import test_sonoweb as base

N, DAY, LIB = 120, 86400, 1
KINDS = ("House", "Jazz", "Ambient", "Drill")


def snapshot():
    """120 songs of one library in four kinds, three to an artist, and one song of somebody else's library."""
    rng = np.random.default_rng(1)
    vec = rng.normal(size=(N, 16)) + 2.5 * rng.normal(size=(4, 16))[np.arange(N) % 4]
    vec /= np.linalg.norm(vec, axis=1, keepdims=True)
    keys = ["k%03d" % i for i in range(N)]
    songs = {"n%03d" % i: (keys[i], LIB, "al%d" % i, "ar%d" % (i // 3), "song %03d" % i, "artist %d" % (i // 3)) for i in range(N)}
    songs["other"] = ("k999", 2, "al", "ar", "not yours", "artist 1")
    return similar_service.Snapshot(keys, vec, {}, songs, "", None, {k: [KINDS[i % 4]] for i, k in enumerate(keys)})


class Index:
    def __init__(self, snap, error="", loading=False):
        self.snap, self.state = snap, {"error": error, "loading": loading}

    def get(self):
        return self.snap

    def status(self):
        return self.state


class Station(base.ServerTest):
    def setUp(self):
        super().setUp()
        self.set_cfg(listener_web={"player": True})
        stationweb._HISTORY.clear(); stationweb._SONGS.clear()
        self.played, self.gone, self.asked = [], set(), []
        for m in (mock.patch.object(stationweb, "_INDEX", Index(snapshot())),
                  mock.patch.object(users, "state_dir", side_effect=lambda uid=None: self.tmp / "state" / str(uid)),
                  mock.patch.object(ndread, "library_ids", lambda uid=None, con=None: [LIB]),
                  mock.patch.object(stationweb, "_plays", lambda uid, lib: self.played),
                  mock.patch.object(stationweb, "_starred", lambda uid, lib: []),
                  mock.patch.object(skipdata, "events", lambda uid=None, fresh=False: []),
                  mock.patch.object(ndclient.Subsonic, "call", self.navidrome)):
            m.start()
            self.addCleanup(m.stop)
        self.ck, self.me = self.login()

    def navidrome(self, view, **k):
        self.asked.append((view, k))
        if k.get("id") in self.gone:
            raise ndclient.NDError("gone", 70)
        return {"song": {"id": k.get("id"), "title": "Song " + str(k.get("id")), "artist": "Someone", "duration": 200, "coverArt": "c"}}

    def post(self, what, body, want=200):
        st, d, _ = self.call("POST", "/api/play/" + what, body, cookie=self.ck)
        self.assertEqual(st, want, d)
        return d

    def test_the_parts_of_a_mix(self):
        """/api/play/chapters: asked in Navidrome as the listener first, then read from what mix-detect wrote."""
        db = self.tmp / "nd.db"
        con = sqlite3.connect(db)
        con.execute("create table media_file (id, path)"); con.execute("insert into media_file values ('n001', 'Up/dQw4w9WgXcQ.mp3')"); con.commit(); con.close()
        f = self.tmp / "mix-chapters.json"
        f.write_text(json.dumps({"items": {"dQw4w9WgXcQ": {"seconds": 900, "chapters": [[0, "Alpha - One"], [300.26, "Beta - Two"]]}}}), encoding="utf-8")
        ask = lambda song: self.call("GET", "/api/play/chapters/" + song, cookie=self.ck)[:2]  # noqa: E731
        with mock.patch.object(ndread, "connect", lambda **k: sqlite3.connect(db)), mock.patch.object(mixsongs, "CHAPTERS", f):
            self.assertEqual(ask("n001"), (200, {"parts": [{"start": 0.0, "artist": "", "title": "Alpha - One"}, {"start": 300.3, "artist": "", "title": "Beta - Two"}]}))
            self.assertEqual(self.asked[-1], ("getSong.view", {"id": "n001"}))
            self.assertEqual(ask("n002"), (200, {"parts": []}))
            self.gone.add("n001")
            self.assertEqual(ask("n001")[0], 404)          # not theirs: nothing of it is told
            self.assertEqual(ask("bad!")[0], 400)

    def test_the_words_of_a_song(self):
        """/api/play/words: asked in Navidrome as the listener, with times before without, and never a translation."""
        line = lambda start, text: {"start": start, "value": text}  # noqa: E731
        timed = {"synced": True, "offset": 100, "line": [line(0, wordsweb.NOTE), line(5100, " One  two "), line(9000, ""), line(5100, "Uno dos"), line(50, "")]}
        plain = {"synced": False, "line": [{"value": x} for x in ("", "A", "", "", "B", "")]}
        words, real = {}, self.navidrome
        def call(_sub, view, **k):
            if view != "getLyricsBySongId.view":
                return real(view, **k)
            if k["id"] in self.gone:
                raise ndclient.NDError("gone", 70)
            if isinstance(words[k["id"]], Exception):
                raise words[k["id"]]
            return {"lyricsList": {"structuredLyrics": words[k["id"]]}}
        ask = lambda song: self.call("GET", "/api/play/words/" + song, cookie=self.ck)[:2]  # noqa: E731
        with mock.patch.object(ndclient.Subsonic, "call", call):
            words.update(n001=[dict(timed, kind="translation", line=[line(1, "Nein")]), plain, timed], n002=[plain], n003=[], n004=ndclient.NDError("no such view", 404), n005=ndclient.NDError("away"))
            self.assertEqual(ask("n001"), (200, {"synced": True, "ai": True, "lines": [{"at": 5.0, "text": "One two\nUno dos"}, {"at": 8.9, "text": ""}]}))
            self.assertEqual(ask("n002"), (200, {"synced": False, "ai": False, "lines": [{"at": None, "text": "A"}, {"at": None, "text": ""}, {"at": None, "text": "B"}]}))
            none = (200, {"synced": False, "ai": False, "lines": []})
            self.assertEqual((ask("n003"), ask("n004"), ask("n005")[0], ask("bad!")[0]), (none, none, 503, 400))
            self.gone.add("n001")
            self.assertEqual(ask("n001")[0], 404)

    # ---------------------------------------------------------------------------- the listener's other devices (handoffweb.py)
    def queue(self, device, now, song="n001", position=30, playing=True, **state):
        state = dict({"now": {"id": song, "title": "One"}, "next": [], "list": [{"id": "n002"}], "station": []}, **state)
        return handoffweb.keep({"id": "nd-user"}, {"device": device, "name": "Chrome  on Windows", "song": song, "position": position, "playing": playing, "state": state}, server.ApiError, now)

    def test_another_device_can_go_on_with_the_queue_and_the_first_one_stops(self):
        me, pc, phone, T = {"id": "nd-user"}, "a" * 16, "b" * 16, 1_000_000
        other = lambda d, now: handoffweb.other(me, d, server.ApiError, now)["other"]  # noqa: E731
        said = lambda d, now, **k: handoffweb.after_report(me, dict({"device": d, "song": "n001", "position": 60}, **k), now)  # noqa: E731
        self.assertIsNone(other(phone, T))
        self.queue(pc, T)
        self.assertEqual(said(pc, T + 30), "")
        got = other(phone, T + 40)
        self.assertEqual((got["device"], got["name"], got["playing"], got["position"], got["ago"], got["state"]["list"]), (pc, "Chrome on Windows", True, 60, 10, [{"id": "n002"}]))
        self.assertFalse(other(phone, T + 200)["playing"])                 # silent for longer than a report takes: it isn't playing now
        self.assertIsNone(other(pc, T + 40))                               # the last one was this device itself
        self.assertIsNone(handoffweb.other({"id": "someone"}, phone, server.ApiError, T + 40)["other"])
        handoffweb.take(me, {"device": phone, "from": pc, "name": "Safari on iPhone"}, server.ApiError, T + 41)
        self.assertEqual(said(pc, T + 50, reason="finished"), "")          # an ending doesn't ask; the next song's report does
        self.assertEqual([said(pc, T + 51), said(pc, T + 52)], ["Safari on iPhone", ""])        # told once: Play pressed there again is meant

    def test_the_answer_to_a_report_says_where_the_music_went(self):
        pc, phone = "a" * 16, "b" * 16
        report = lambda: self.post("report", {"play": "play0001", "song": "n001", "listened": 1, "position": 5, "reason": "", "source": "list", "device": pc})  # noqa: E731
        self.assertEqual(report(), {"ok": True, "counted": False})
        self.queue(pc, time.time())
        self.post("queue/take", {"device": phone, "from": pc, "name": "Safari on iPhone"})
        self.assertEqual(report(), {"ok": True, "counted": False, "moved": "Safari on iPhone"})

    def test_a_long_list_of_japanese_titles_fits_as_the_page_counts_it(self):
        songs = [{"id": f"n{i:03}", "title": "残酷な天使のテーゼ" * 8} for i in range(200)]
        self.assertEqual(self.queue("a" * 16, 1_000_000, list=songs)["ok"], True)
        with self.assertRaises(server.ApiError):
            self.queue("a" * 16, 1_000_000, list=songs * 5)

    def test_a_paused_or_sleeping_device_is_not_stopped_later(self):
        me, pc, phone, T = {"id": "nd-user"}, "a" * 16, "b" * 16, 1_000_000
        take = lambda now: handoffweb.take(me, {"device": phone, "from": pc, "name": "x"}, server.ApiError, now)  # noqa: E731
        self.queue(pc, T, playing=False); take(T + 5)
        self.assertEqual(self.queue(pc, T + 10)["moved"], "")
        take(T + 20)
        self.assertEqual(self.queue(pc, T + 500)["moved"], "")
        self.assertEqual(self.queue(pc, T + 501)["moved"], "")

    def test_a_queue_is_checked_and_kept_for_two_weeks(self):
        post = lambda **k: self.call("POST", "/api/play/queue", dict({"device": "c" * 16, "song": "n001", "state": {"now": {}, "next": [], "list": [], "station": []}}, **k), cookie=self.ck)[0]  # noqa: E731
        self.assertEqual([post(), post(device="C"), post(song="a b"), post(state=[]), post(state={"now": {}, "next": 1, "list": [], "station": []})], [200, 400, 400, 400, 400])
        self.assertEqual(self.call("GET", "/api/play/queue/" + "d" * 16, cookie=self.ck)[1]["other"]["device"], "c" * 16)
        self.assertEqual(self.call("GET", "/api/play/queue/x", cookie=self.ck)[0], 400)
        for i in range(12):
            self.queue("%016x" % i, time.time() + i)
        con = playweb.connect()
        self.assertEqual(con.execute("select count(*) from player_queue").fetchone()[0], handoffweb.DEVICES)
        self.queue("e" * 16, time.time() + handoffweb.KEEP + 60)
        self.assertEqual(con.execute("select count(*) from player_queue").fetchone()[0], 1)
        con.close()

    def test_songs_that_were_turned_down_can_be_taken_back(self):
        """/api/play/no: this listener's own, newest first; a song that left the library isn't shown but stays turned down."""
        ask = lambda: self.call("GET", "/api/play/no", cookie=self.ck)[:2]  # noqa: E731
        self.assertEqual(ask(), (200, {"total": 0, "songs": []}))
        for song, kind in (("n001", "no"), ("n002", "no"), ("n003", "more"), ("n004", "no")):
            self.post("mark", {"song": song, "kind": kind})
        con = playweb.connect()
        with con:
            con.execute("insert into player_marks values ('someone', 'n009', 'no', 5)")
            con.execute("update player_marks set at = 1000 + substr(song, 2)")
        con.close()
        self.gone.add("n002")
        st, d = ask()
        self.assertEqual((st, d["total"], [(s["id"], s["title"], s["since"]) for s in d["songs"]]), (200, 2, [("n004", "Song n004", 1004), ("n001", "Song n001", 1001)]))
        self.post("mark", {"song": "n004", "kind": "no", "on": False})
        self.assertEqual([s["id"] for s in ask()[1]["songs"]], ["n001"])
        with mock.patch.object(stationweb, "SHOWN", 1):
            self.post("mark", {"song": "n005", "kind": "no"})
            self.assertEqual((ask()[1]["total"], len(ask()[1]["songs"])), (3, 1))         # what is further down isn't looked up, so it still counts
        with mock.patch.object(ndclient.Subsonic, "call", side_effect=ndclient.NDError("away")):
            self.assertEqual(ask()[0], 503)

    def test_how_loud_a_song_is(self):
        """/api/play/loud: the measured gain of songs in the listener's libraries. What wasn't measured, or isn't theirs, is left out."""
        db = self.tmp / "nd.db"
        con = sqlite3.connect(db)
        con.executescript("""create table media_file (id, library_id, rg_track_gain); create table user_library (user_id, library_id);
            insert into user_library values ('nd-user', 1), ('someone', 2); insert into media_file values ('a', 1, -9.314), ('b', 1, null), ('c', 1, 0), ('d', 2, -5), ('e', 1, 2.5);""")
        con.commit(); con.close()
        with mock.patch.object(ndread, "connect", lambda **k: sqlite3.connect(db)):
            self.assertEqual(self.post("loud", {"songs": list("abcde")}), {"gains": {"a": -9.31, "e": 2.5}})
            for bad in ([], ["a b"], "a", [1], ["a"] * 51):
                self.post("loud", {"songs": bad}, 400)
        with mock.patch.object(ndread, "connect", lambda **k: sqlite3.connect(":memory:")):
            self.assertEqual(self.post("loud", {"songs": ["a"]}), {"gains": {}})

    def more(self, want=200, **body):
        return self.post("more", body, want)

    def heard(self, song, reason="finished", listened=200, ago=0):
        """One play in the player, written down as the page's reports would."""
        con, now = playweb.connect(), time.time() - ago
        with con:
            con.execute("insert into player_plays (nd_user, play, uid, song, started, seen, length, listened, position, reason) values "
                        "('nd-user', ?, 'u7', ?, ?, ?, 200, ?, 0, ?)", ("p%s%f" % (song, now), song, now - listened, now, listened, reason))
        con.close()

    def ids(self, d):
        return [s["id"] for s in d["songs"]]

    # ---------------------------------------------------------------------------- who may ask
    def test_nothing_is_there_while_the_admin_has_it_off(self):
        self.set_cfg(listener_web={"player": False})
        self.assertIsNone(self.call("GET", "/api/me", cookie=self.ck)[1]["player"])
        self.assertEqual(self.call("GET", "/api/play/station", cookie=self.ck)[0], 404)
        for what in ("more", "mark", "choice", "report"):
            self.post(what, {}, 404)

    def test_it_needs_a_signed_in_listener(self):
        self.assertEqual(self.call("GET", "/api/play/station")[0], 401)
        self.assertEqual(self.call("POST", "/api/play/more", {})[0], 401)
        self.assertEqual(self.call("POST", "/api/play/nothing", {}, cookie=self.ck)[0], 404)

    # ---------------------------------------------------------------------------- the listener's choices
    def test_a_new_listener_has_no_player_until_they_switch_it_on(self):
        self.assertEqual(self.me["player"], {"on": False, "orbit": True, "share": "balanced", "even": True, "asked": False})
        self.assertEqual(self.post("choice", {"on": True, "share": "explore"}), {"on": True, "orbit": True, "share": "explore", "even": True, "asked": True})
        self.post("choice", {"orbit": False})
        self.assertEqual(self.call("GET", "/api/me", cookie=self.ck)[1]["player"], {"on": True, "orbit": False, "share": "explore", "even": True, "asked": True})

    def test_they_are_asked_until_they_said_yes_or_no(self):
        asked = lambda: self.call("GET", "/api/me", cookie=self.ck)[1]["player"]["asked"]
        self.assertFalse(self.post("choice", {"orbit": False})["asked"])               # that says nothing about playing here
        self.assertFalse(asked())
        self.assertEqual(self.post("choice", {"on": False}), {"on": False, "orbit": False, "share": "balanced", "even": True, "asked": True})
        self.assertTrue(asked())
        self.post("choice", {"asked": False}, 400)
        self.post("choice", {"orbit": True})
        self.assertTrue(asked())
        self.assertNotIn("asked", mydash._read_json(mydash._prefs_file("u7"))["player"])

    def test_a_choice_keeps_the_other_ones_and_is_kept_by_them(self):
        mydash.save_prefs("u7", {"tempo_in_mixes": mydash.TEMPO_CHOICES[0]})
        self.post("choice", {"on": True})
        mydash.save_prefs("u7", {"tempo_in_mixes": mydash.TEMPO_CHOICES[-1]})
        self.assertEqual(mydash._read_json(mydash._prefs_file("u7"))["tempo_in_mixes"], mydash.TEMPO_CHOICES[-1])
        self.assertTrue(stationweb.choice("u7")["on"])

    def test_odd_choices_are_turned_down(self):
        for bad in ({}, {"on": "yes"}, {"share": "all"}, {"orbit": 1}, {"other": True}):
            self.post("choice", bad, 400)

    # ---------------------------------------------------------------------------- the next songs
    def test_it_fills_the_queue_with_songs_of_the_listeners_own_library(self):
        d = self.more(n=6)
        self.assertEqual((d["state"], len(d["songs"]), d["ask"]), ("ready", 6, []))
        self.assertNotIn("other", self.ids(d))
        self.assertEqual(set(d["songs"][0]) >= {"id", "title", "artist", "cover", "duration", "why"}, True)
        again = self.more(n=6, queue=self.ids(d))
        self.assertFalse(set(self.ids(d)) & set(self.ids(again)))

    def test_the_number_of_songs_and_odd_questions_are_held_in(self):
        self.assertEqual(len(self.more(n=500)["songs"]), stationweb.MOST)
        for bad in ({"n": "x"}, {"share": "all"}, {"queue": "n001"}, {"begun": "nan"}, {"n": 1e400}):
            self.more(400, **bad)
        self.more(queue=["n001", "<script>", None, {"a": 1}, "gone"])           # what it doesn't know is left out

    def test_a_station_begins_with_the_song_it_was_started_from_and_stays_near(self):
        d = self.more(n=6, start={"song": "n001"})
        self.assertEqual(self.ids(d)[0], "n001")
        self.assertGreater(sum(int(i[1:]) % 4 == 1 for i in self.ids(d)), 3)    # the same kind
        self.assertIn("where you started", " ".join(s["why"] for s in d["songs"]))
        later = self.more(n=3, start={"song": "n001"}, begun=d["begun"], queue=self.ids(d))
        self.assertNotIn("n001", self.ids(later))
        self.assertEqual(later["begun"], d["begun"])

    def test_a_station_from_an_artist_begins_with_one_of_their_songs(self):
        self.assertIn(self.ids(self.more(start={"artist": " ARTIST 4 "}))[0], ("n012", "n013", "n014"))
        self.more(404, start={"artist": "nobody"})
        self.more(404, start={"song": "other"})                                 # somebody else's library

    def test_what_was_finished_steers_and_what_came_before_this_station_does_not(self):
        now = time.time()
        kinds = lambda d: [int(i[1:]) % 4 for i in self.ids(d)]  # noqa: E731
        self.heard("n002")
        self.assertGreaterEqual(kinds(self.more(n=6)).count(2), 4)
        self.assertGreaterEqual(kinds(self.more(n=6, start={"song": "n001"}, begun=now + 60)).count(1), 4)

    def test_the_sitting_is_cut_after_half_an_hour_without_music(self):
        p = lambda song, start, **k: dict({"song": song, "started": start, "listened": 200, "length": 200, "reason": "finished"}, **k)  # noqa: E731
        plays = [p("a", 1000), p("b", 1200), p("c", 4000), p("d", 4300, listened=5, reason="next")]
        got = stationweb.sitting(plays, 4400, more={"c"}, begun=0)
        self.assertEqual([(x["id"], x["end"], x["more"]) for x in got], [("c", "finished", True), ("d", "next", False)])
        got = stationweb.sitting(plays, 4400, begun=4200)
        self.assertEqual([(x["id"], x["end"]) for x in got], [("c", "chosen"), ("d", "next")])      # heard, but it doesn't steer
        self.assertEqual(stationweb.sitting(plays, 9000), [])

    def test_not_for_me_holds_until_it_is_taken_back(self):
        near = self.ids(self.more(n=10, start={"song": "n001"}))[1:]
        for s in near:
            self.post("mark", {"song": s, "kind": "no"})
        for _ in range(3):
            self.assertFalse(set(near) & set(self.ids(self.more(n=10, start={"song": "n001"}))))
        self.post("mark", {"song": near[0], "kind": "no", "on": False})
        con = stationweb.connect()
        self.assertEqual({r["song"] for r in con.execute("select song from player_marks where kind = 'no'")}, set(near[1:]))
        con.close()
        self.post("mark", {"song": "n001", "kind": "maybe"}, 400)
        self.post("mark", {"song": "../x", "kind": "no"}, 400)

    def test_after_six_skips_in_a_row_it_asks_instead_of_guessing(self):
        for i in range(6):
            self.heard("n%03d" % (i * 7), "next", 4, ago=60 - i * 5)
        d = self.more(n=5)
        self.assertEqual((d["state"], d["songs"], len(d["ask"])), ("ready", [], 4))

    def test_a_song_that_is_gone_is_left_out(self):
        first = self.ids(self.more(n=3, start={"song": "n001"}))[0]
        self.gone.add(first)
        self.assertNotIn(first, self.ids(self.more(n=3, start={"song": "n001"})))

    def test_every_pick_is_written_down_with_its_chance(self):
        d = self.more(n=4)
        con = stationweb.connect()
        rows = con.execute("select song, chance, pool, by, rule from player_picks order by rowid").fetchall()
        con.close()
        self.assertEqual([r["song"] for r in rows], self.ids(d))
        self.assertTrue(all(0 < r["chance"] <= 1 and r["pool"] and r["by"] and r["rule"] for r in rows))

    def test_the_library_is_read_in_the_background(self):
        for index, state in ((Index(None, loading=True), "loading"), (Index(None, "OSError: x"), "error")):
            with mock.patch.object(stationweb, "_INDEX", index):
                self.assertEqual(self.more()["state"], state)
                self.assertEqual(self.call("GET", "/api/play/station", cookie=self.ck)[1]["state"], state)
        self.assertNotIn("OSError", str(self.more()))
        self.assertEqual(self.call("GET", "/api/play/station", cookie=self.ck)[1], {"state": "ready", "songs": N})

    def test_songs_worked_out_for_a_library_never_meet_another_one(self):
        """They are found by the snapshot's id, which Python gives to the next object once the snapshot is gone."""
        old = weakref.ref(stationweb._INDEX.snap)
        self.more(n=2)
        stationweb._INDEX.snap = None
        gc.collect()
        self.assertIsNotNone(old())
        stationweb._INDEX.snap = snapshot()
        self.more(n=2)
        gc.collect()
        self.assertIsNone(old())                                                # and no longer than they are needed

    def test_a_very_big_library_keeps_fewer_likenesses(self):
        songs = station.Songs(["k%d" % i for i in range(60)])
        with mock.patch.object(station, "KEPT_LIKES", (500, 60 * 20)):
            for i in range(60):
                songs.like(i)
                self.assertLessEqual(len(songs._like), 20)

    # ---------------------------------------------------------------------------- why
    def test_the_reason_is_a_true_line_or_nothing(self):
        now = time.mktime((2026, 12, 30, 12, 0, 0, 0, 0, -1))
        why = lambda r, title="", last=None: stationweb.why(r, title, last, now)  # noqa: E731
        self.assertEqual(why({"kind": "like", "song": "k", "finished": True}, "Copper Sky"), "Because you finished Copper Sky")
        self.assertEqual(why({"kind": "like", "song": "k", "finished": False}, "Copper Sky"), "Like Copper Sky, where you started")
        self.assertEqual(why({"kind": "like", "song": "k", "finished": True}), "")               # that song is gone
        self.assertEqual(why({"kind": "other", "genre": "Jazz"}), "Something else you like: Jazz")
        self.assertEqual(why({"kind": "habit", "days": 1.1}, last=now - DAY), "You play this most days")
        self.assertEqual(why({"kind": "habit", "days": 20}, last=now - 80 * DAY), "You haven't played this since October")
        self.assertEqual(why(None, last=now - 400 * DAY), "You haven't played this since November 2025")
        self.assertEqual(why({"kind": "unplayed"}), "You haven't played this yet")
        self.assertEqual(why(None, last=now - DAY), "")


if __name__ == "__main__":
    unittest.main()
