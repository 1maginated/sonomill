"""Roadmap 83c (25 Dec 2026): what a listener plays outside Sonomill, in one place (sonomill/listening/elsewhere.py): one listen counts once,
only artist, title, length and time are kept, and it shows in the look back, the week on Home and the taste behind the mixes.
Made-up songs and people only."""
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import sonopaths

from sonomill.listening import elsewhere as E
from sonomill.listening import lookback as L
from sonomill.listening import taste_sources as TS

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 25, 15, tzinfo=sonopaths.TZ).timestamp()
DAY, MIN = 86400, 60


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.off, self.heard, self.lib = set(), [], ({}, {})
        for m in (mock.patch.object(TS, "folder", lambda uid=None: self.tmp / (uid or "u1")),
                  mock.patch.object(TS, "allowed", lambda source, cfg=None: source not in self.off),
                  mock.patch.object(E, "browser", lambda uid, after, before=None: [r for r in self.heard if r[0] >= after]),
                  mock.patch.object(E, "library", lambda uid, now=None: self.lib),
                  mock.patch.object(E, "_scrobbles", lambda uid, after: self.scrobbles)):
            m.start()
            self.addCleanup(m.stop)
        self.scrobbles = []

    def give(self, source, rows, uid="u2", now=NOW):
        """Connect a source and put plays in it: [(time, artist, title, seconds[, place])]."""
        d = TS.load(uid)
        d["sources"].setdefault(source, {"user": "", "connected_at": now, "updated_at": now})
        TS._save(uid, d)
        return E.add(uid, source, [r if len(r) == 5 else (*r, source) for r in rows], now)


def kept(plays, songs=None, saved=NOW):
    songs = songs or {v: {"title": v.title(), "artist": "Tide", "seconds": 200, "genres": ["Funk"], "id": "nd-" + v} for _, v in plays}
    return {"v": 1, "saved": int(saved), "songs": songs, "plays": [list(p) for p in plays]}


class Names(unittest.TestCase):
    def test_one_song_under_the_names_services_give_it(self):
        same = [("Tide", "Blue Hour"), ("Tide", "Blue Hour (feat. Echo)"), ("Tide, Echo", "Blue Hour"), ("tide", "Blue Hour - Remastered 2011"),
                ("Tide", "Blue Hour - 2011 Remaster"), ("Tide feat. Echo", "Blue Hour (Official Video)"), ("Tide", "Blue Hour ft. Echo")]
        self.assertEqual({E.ident(*x) for x in same}, {E.ident("Tide", "Blue Hour")})

    def test_versions_stay_apart(self):
        for other in ("Blue Hour (slowed + reverb)", "Blue Hour - Sped Up", "Blue Hour (Live)", "Blue Hour Remix"):
            self.assertNotEqual(E.ident("Tide", other), E.ident("Tide", "Blue Hour"), other)

    def test_any_script_and_nothing_to_go_by(self):
        self.assertTrue(E.ident("\u7c73\u6d25\u7384\u5e2b", "\u6253\u4e0a\u82b1\u706b"))
        self.assertNotEqual(E.ident("\u7c73\u6d25\u7384\u5e2b", "\u6253\u4e0a\u82b1\u706b"), E.ident("\u7c73\u6d25\u7384\u5e2b", "\u30ec\u30e2\u30f3"))
        self.assertEqual([E.ident("", "Blue Hour"), E.ident("Tide", ""), E.ident(None, None)], ["", "", ""])

    def test_hostile_names_are_fast(self):
        t = time.perf_counter()
        for bad in ("(" * 5000, "feat " * 2000, " - " * 3000, "(feat " * 1500, "- 2011 " * 2000):
            E.ident(bad, bad)
        self.assertLess(time.perf_counter() - t, 1.0)

    def test_places(self):
        self.assertEqual([E.place_of(*x) for x in (("spotify.com",), ("music.youtube.com",), ("", "", "https://youtu.be/x"), (None, "Jamendo"), ("music.apple.com",))],
                         ["spotify", "youtube", "youtube", "other", "apple"])


class Store(Base):
    def test_keeps_a_name_a_length_and_a_time(self):
        self.assertEqual(self.give("spotify", [(NOW - DAY, "Tide", "Blue Hour", 200), (NOW - 2 * DAY, "Tide", "Blue Hour", 31),
                                               (NOW - DAY + 500, "", "Nameless", 200), (NOW - 4 * 366 * DAY, "Old", "Too Old", 200)]), 2)
        d = json.loads(E.path("u2", "spotify").read_text(encoding="utf-8"))
        self.assertEqual(d, {"v": 1, "songs": [["Tide", "Blue Hour", 200]], "plays": [[int(NOW - 2 * DAY), 0], [int(NOW - DAY), 0]], "back": None})

    def test_the_same_download_twice_changes_nothing_and_a_newer_one_adds(self):
        rows = [(NOW - 5 * DAY + i * 200, "Tide", "Blue Hour", 200) for i in range(4)]       # four times in a row is four plays
        self.assertEqual([self.give("spotify", rows), self.give("spotify", rows)], [4, 4])
        minute = [(t - t % 60, a, n, s) for t, a, n, s in rows]                              # "Account data" only has minutes
        self.assertEqual(self.give("spotify", minute + [(NOW - DAY, "Echo", "Later", 180)]), 5)

    def test_an_unknown_source_never_makes_a_path(self):
        for bad in ("lastfm", "../x", "", None):
            with self.assertRaises(TS.TasteError):
                E.path("u2", bad)

    def test_disconnect_and_a_new_name_delete_the_plays(self):
        self.give("spotify", [(NOW - DAY, "Tide", "Blue Hour", 200)])
        TS.disconnect("u2", "spotify")
        self.assertFalse(E.path("u2", "spotify").exists())
        TS.connect("u2", "listenbrainz", "ana", now=NOW)
        self.give("listenbrainz", [(NOW - DAY, "Tide", "Blue Hour", 200, "spotify")])
        TS.connect("u2", "listenbrainz", "ana", now=NOW)
        self.assertTrue(E.path("u2", "listenbrainz").exists())
        TS.connect("u2", "listenbrainz", "ben", now=NOW)
        self.assertFalse(E.path("u2", "listenbrainz").exists())

    def test_removing_a_listener_removes_them(self):
        self.give("spotify", [(NOW - DAY, "Tide", "Blue Hour", 200)])
        TS.forget_user("u2")
        self.assertFalse((self.tmp / "u2").exists())


class OneListen(Base):
    def test_one_listen_reported_four_ways_is_one_play(self):
        t = int(NOW - 3 * DAY)
        self.give("spotify", [(t + 5, "Tide", "Blue", 200)])
        self.give("listenbrainz", [(t + 200, "Tide", "Blue", 200, "spotify")])                # ListenBrainz notes when it ended
        self.heard = [(t, "Tide", "Blue", 200, "spotify")]
        out = E.combine("u2", kept([(t, "blue")]), NOW)
        self.assertEqual(len(out["plays"]), 1)
        self.assertEqual(out["where"], {(t, "blue"): "spotify"})                              # the browser said where the counted one was

    def test_a_song_on_repeat_elsewhere_stays_on_repeat(self):
        t = int(NOW - 3 * DAY)
        four = [(t + i * 210, "Tide", "Blue", 200) for i in range(4)]
        self.give("spotify", four)
        self.give("listenbrainz", [(a + 200, b, c, d, "spotify") for a, b, c, d in four])
        self.assertEqual(len(E.combine("u2", kept([(t - DAY, "blue")]), NOW)["plays"]), 5)

    def test_a_song_in_the_library_adds_up_and_another_gets_its_own_row(self):
        t = int(NOW - 3 * DAY)
        self.lib = ({E.ident("Tide", "Blue"): ("blue", "nd-blue", "Blue", "Tide", 200), E.ident("Tide", "Never Played"): ("np", "nd-np", "Never Played", "Tide", 240)},
                    {"blue": E.ident("Tide", "Blue"), "np": E.ident("Tide", "Never Played")})
        self.give("spotify", [(t, "Tide", "Blue - Remastered 2011", 150), (t + 300, "Tide", "Never Played", 100), (t + 600, "Far", "Not Here", 190),
                              (t + 9000, "Far", "Not Here", 45)])
        out = E.combine("u2", kept([(t - DAY, "blue")]), NOW)
        self.assertEqual([v for _, v in out["plays"]], ["blue", "blue", "np", "~" + E.ident("Far", "Not Here"), "~" + E.ident("Far", "Not Here")])
        far = out["songs"]["~" + E.ident("Far", "Not Here")]
        self.assertEqual((far["seconds"], far["away"], "id" in far), (190, True, False))
        self.assertEqual((out["songs"]["np"]["id"], out["songs"]["np"]["seconds"]), ("nd-np", 240))

    def test_the_video_it_was_played_from_gives_it_a_picture(self):
        t = int(NOW - 3 * DAY)
        self.lib = ({E.ident("Tide", "Blue"): ("blue", "nd-blue", "Blue", "Tide", 200)}, {"blue": E.ident("Tide", "Blue")})
        self.heard = [(t, "Tide", "Blue", 200, "youtube"), (t + 900, "Far", "Not Here", 190, "youtube"), (t + 1800, "Far", "No Video", 190, "other")]
        with mock.patch.object(E, "videos", lambda uid, after: {E.ident("Tide", "Blue"): "bbbbbbbbbbb", E.ident("Far", "Not Here"): "nnnnnnnnnnn"}):
            P = L.Plays(E.combine("u2", kept([(t - DAY, "blue")]), NOW))
        self.assertEqual([P.cover(v) for v in ("blue", "~" + E.ident("Far", "Not Here"), "~" + E.ident("Far", "No Video"))], ["nd-blue", "yt-nnnnnnnnnnn", None])
        self.assertEqual(P.video_covers(), {"nnnnnnnnnnn"})

    def test_a_length_nobody_reported_is_the_usual_one(self):
        self.give("youtube", [(NOW - DAY, "Far", "No Length", 0)])
        out = E.combine("u2", kept([(NOW - 2 * DAY, "blue")]), NOW)
        self.assertEqual(out["songs"]["~" + E.ident("Far", "No Length")]["seconds"], 200)

    def test_nothing_from_elsewhere_changes_nothing(self):
        k = kept([(NOW - DAY, "blue")])
        self.assertIs(E.combine("u2", k, NOW), k)
        self.assertIsNone(E.week("u2", NOW))

    def test_the_listeners_and_the_admins_switches(self):
        self.give("spotify", [(NOW - DAY, "Far", "Not Here", 190)])
        k = kept([(NOW - 2 * DAY, "blue")])
        self.assertEqual(len(E.combine("u2", k, NOW)["plays"]), 2)
        was = E.stamp("u2")
        self.off = {"spotify"}
        self.assertIs(E.combine("u2", k, NOW), k)
        self.off = set()
        TS.set_stats("u2", False)
        self.assertIs(E.combine("u2", k, NOW), k)
        self.assertIsNone(E.week("u2", NOW))
        self.assertNotEqual(E.stamp("u2"), was)

    def test_each_listener_has_only_their_own(self):
        self.give("spotify", [(NOW - DAY, "Far", "Not Here", 190)], uid="u2")
        k = kept([(NOW - 2 * DAY, "blue")])
        self.assertIs(E.combine("u3", k, NOW), k)


class LookBack(Base):
    def test_places_minutes_and_genres(self):
        day = datetime(2026, 11, 10, 12, tzinfo=sonopaths.TZ).timestamp()
        self.give("spotify", [(day + i * 900, "Far", "Song %d" % (i % 6), 180) for i in range(30)])
        d = L.look(L.Plays(E.combine("u2", kept([(day - DAY - i * 900, "blue") for i in range(20)]), NOW)), "2026-11")
        self.assertEqual(d["places"], [{"place": "Spotify", "id": "spotify", "plays": 30, "minutes": 90},
                                       {"place": "Sonomill", "id": "sonomill", "plays": 20, "minutes": 67}])
        self.assertEqual((d["plays"], d["artists"]), (50, 2))
        self.assertEqual(d["genres"], [{"genre": "Funk", "share": 1.0}])       # of the plays whose genre is known

    def test_only_sonomill_has_no_places(self):
        d = L.look(L.Plays(kept([(NOW - 5 * DAY - i * 900, "blue") for i in range(25)])), "2026-12")
        self.assertIsNone(d["places"])

    def test_a_listener_without_a_nightly_run_yet_still_gets_one(self):
        self.give("spotify", [(NOW - 5 * DAY - i * 900, "Far", "Not Here", 190) for i in range(25)])
        P = L.Plays(E.combine("u2", L.empty(), NOW))
        self.assertEqual([p["id"] for p in L.periods(P)], ["2026", "2026-H2", "2026-12", "all"])
        self.assertEqual(L.song_ids(P, "2026"), [])                            # nothing to put in a playlist: none is in the library

    def test_before_the_first_nightly_run_the_music_app_counts_too(self):
        """25 Dec 2026, on the owner's phone: "2,709 plays from 15 November", the day the browser was connected, while the music app had
        plays from 12 October on."""
        first, browser = (datetime(2026, m, d, 12, tzinfo=sonopaths.TZ).timestamp() for m, d in ((10, 12), (11, 15)))
        self.scrobbles = [(first + i * 900, "Tide", "Blue", 200, "sonomill") for i in range(30)] + [(browser + 60, "Far", "Song 0", 180, "sonomill")]
        self.heard = [(int(browser + i * 900), "Far", "Song %d" % (i % 6), 180, "youtube") for i in range(30)]
        d = L.look(L.Plays(E.combine("u2", L.empty(), NOW)), "2026")
        self.assertEqual((d["since"], d["plays"]), ("2026-10-12", 60))           # the song both reported counts once
        self.assertEqual({p["id"]: p["plays"] for p in d["places"]}, {"sonomill": 31, "youtube": 29})
        night = kept([(first, "blue")])                                         # after that night only what is kept counts
        self.assertEqual(L.look(L.Plays(E.combine("u2", night, NOW)), "2026")["plays"], 31)


class Week(Base):
    def test_everything_together(self):
        self.scrobbles = [(NOW - DAY, "Tide", "Blue", 200, "sonomill"), (NOW - 9 * DAY, "Tide", "Blue", 200, "sonomill")]
        self.heard = [(int(NOW - DAY), "Tide", "Blue", 200, "youtube"), (NOW - 2 * DAY, "Echo", "Clip", 180, "youtube")]
        self.give("spotify", [(NOW - i * 3600, "Far", "Song %d" % i, 190) for i in range(1, 6)] + [(NOW - 40 * DAY, "Far", "Older", 190)])
        w = E.week("u2", NOW)
        self.assertEqual((w["last7"], w["prev7"]), (7, 1))
        self.assertEqual(w["places"], [["Spotify", 5], ["Sonomill", 1], ["YouTube", 1]])
        self.assertEqual(len(w["days"]), 14)
        self.assertEqual(sum(n for _, n in w["days"]), 8)


class Quiet(Base):
    def test_a_spotify_link_that_ended_is_noticed(self):
        rows = [(NOW - 20 * DAY - i * 3600, "Far", "Song %d" % i, 190, "spotify") for i in range(25)]
        self.give("listenbrainz", rows)
        self.assertEqual(E.about("u2", "listenbrainz", NOW)["quiet"], int(NOW - 20 * DAY))
        self.give("listenbrainz", [(NOW - DAY, "Far", "Again", 190, "spotify")])
        self.assertIsNone(E.about("u2", "listenbrainz", NOW)["quiet"])

    def test_a_few_plays_are_no_link(self):
        self.give("listenbrainz", [(NOW - 20 * DAY - i * 3600, "Far", "Song %d" % i, 190, "spotify") for i in range(5)])
        self.assertIsNone(E.about("u2", "listenbrainz", NOW)["quiet"])

    def test_the_page_gets_counts_never_songs(self):
        self.give("spotify", [(NOW - DAY, "Far", "Not Here", 190)])
        v = TS.view("u2", cfg={}, now=NOW)
        self.assertNotIn("Not Here", json.dumps(v))
        self.assertEqual(next(s for s in v["sources"] if s["id"] == "spotify")["plays"]["plays"], 1)


class FromTheDatabase(unittest.TestCase):
    """What is read from Navidrome and from the browser's own file, with the real queries."""

    def setUp(self):
        import sqlite3
        from sonomill.core import ndread
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        db = str(self.tmp / "nd.db")
        con = sqlite3.connect(db)
        con.executescript("""create table media_file (id text, path text, title text, artist text, duration real, missing int, created_at text);
            create table scrobbles (user_id text, media_file_id text, submission_time int);""")
        con.executemany("insert into media_file values (?,?,?,?,?,?,?)", [
            ("n1", "Music/abc.mp3", "Tide - Blue Hour (Official Video)", "Uploads", 201.5, 0, "1"), ("n2", "Music/def.mp3", "Blue Hour (slowed)", "Tide", 240, 0, "2"),
            ("n3", "Music/ghi.mp3", "Blue Hour", "Tide", 200, 0, "3"), ("n4", "Music/jkl.mp3", "Gone", "Tide", 200, 1, "4")])
        con.executemany("insert into scrobbles values (?,?,?)", [("me", "n3", int(NOW - DAY)), ("other", "n3", int(NOW - DAY)), ("me", "n2", int(NOW - 30 * DAY))])
        con.commit()
        con.close()
        for m in (mock.patch.object(ndread, "connect", lambda **k: sqlite3.connect(db)), mock.patch.object(ndread, "lib_sql", lambda *a: (" 1 = ?", [1])),
                  mock.patch.object(ndread, "user_id", lambda uid, con: {"u2": "me"}[uid]), mock.patch.dict(E._LIBRARY, clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def test_the_library_by_the_songs_real_names(self):
        by, of = E.library("u2", NOW)
        self.assertEqual(by[E.ident("Tide", "Blue Hour")][:2], ("abc", "n1"))          # the video's own title gives it away; the first copy wins
        self.assertEqual(by[E.ident("Tide", "Blue Hour - Slowed")][:2], ("def", "n2"))
        self.assertEqual(of["ghi"], of["abc"])
        self.assertNotIn("jkl", of)

    def test_a_database_that_cannot_be_read_is_asked_again(self):
        from sonomill.core import ndread
        with mock.patch.object(ndread, "connect", side_effect=OSError):
            self.assertEqual(E.library("u2", NOW), ({}, {}))
            self.assertIsNone(E._scrobbles("u2", 0))
        self.assertTrue(E.library("u2", NOW)[0])

    def test_only_this_listeners_own_plays(self):
        self.assertEqual(E._scrobbles("u2", NOW - 15 * DAY), [(NOW - DAY, "Tide", "Blue Hour", 200, "sonomill")])

    def test_browser_plays_music_only_and_chapters_by_name(self):
        from sonomill.listening import ytlistens
        f = self.tmp / "l.jsonl"
        t = int(NOW - DAY)
        rows = [dict(title="Blue Hour", artist="Tide", listened_at=t, duration_ms=200000, origin_url="https://music.youtube.com/watch?v=aaaaaaaaaaa", music_service="music.youtube.com"),
                dict(title="One", artist="Far", listened_at=t + 1, duration_ms=3600000, origin_url="https://youtu.be/bbbbbbbbbbb", music_service="youtube.com"),
                dict(title="Two", artist="Far", listened_at=t + 2, duration_ms=3600000, origin_url="https://youtu.be/bbbbbbbbbbb", music_service="youtube.com"),
                dict(title="My podcast", artist="Talkers", listened_at=t + 3, duration_ms=200000), dict(title="No Artist", artist="", listened_at=t + 4),
                dict(title="On Spotify", artist="Far", listened_at=t + 5, duration_ms=190000, music_service="open.spotify.com"),
                dict(title="Someone else's", artist="Far", listened_at=t + 6, user="u3"), dict(title="Too early", artist="Far", listened_at=t - 9 * DAY)]
        f.write_text("\n".join(json.dumps(dict({"user": "u2"}, **r)) for r in rows), encoding="utf-8")
        with mock.patch.object(ytlistens, "DATA", f):
            got = E.browser("u2", NOW - 2 * DAY)
            pics = E.videos("u2", NOW - 2 * DAY)
        self.assertEqual(pics, {E.ident("Tide", "Blue Hour"): "aaaaaaaaaaa"})                 # a chapter's video shows the mix, not the song
        self.assertEqual([(r[2], r[3], r[4]) for r in got], [("Blue Hour", 200, "youtube"), ("One", 0, "youtube"), ("Two", 0, "youtube"), ("On Spotify", 190, "spotify")])


class ReadingOn(Base):
    """A long ListenBrainz history comes in parts, and later reads only ask for what is new."""

    def fake(self, listens, calls):
        import urllib.parse as up

        def get(url, headers=None):
            u = up.urlparse(url)
            q = dict(up.parse_qsl(u.query))
            if not u.path.endswith("/listens"):
                return 200, {}
            calls.append(q)
            rows = [r for r in listens if r["listened_at"] < int(q.get("max_ts") or 1e12)]
            return 200, {"payload": {"listens": rows[:int(q["count"])]}}
        return get

    def listen(self, t, **info):
        return {"listened_at": int(t), "track_metadata": {"artist_name": "Far", "track_name": "Song %d" % t, "additional_info": info}}

    def test_in_parts_then_only_the_new_ones(self):
        listens = [self.listen(NOW - i * 3600, music_service="spotify.com", duration_ms=190000) for i in range(1, 101)]
        calls = []

        def read(now):
            return TS.update("u2", "listenbrainz", now=now, fetch=lambda n, at, key: TS.fetch_listenbrainz(
                n, at, key, get=self.fake(listens, calls), have=TS._have("u2"), sleep=lambda s: None))
        TS.connect("u2", "listenbrainz", "ana", now=NOW - 10)
        with mock.patch.object(TS, "LB_PAGE", 20), mock.patch.object(TS, "LB_PAGES", 3):
            self.assertTrue(read(NOW)["more"])
            self.assertEqual(E.about("u2", "listenbrainz", NOW)["plays"], 60)
            self.assertFalse(read(NOW + 3600)["more"])
            self.assertEqual(E.about("u2", "listenbrainz", NOW)["plays"], 100)
            listens.insert(0, self.listen(NOW + 3 * DAY))
            calls.clear()
            read(NOW + 3 * DAY + 60)
        self.assertEqual(E.about("u2", "listenbrainz", NOW)["plays"], 101)
        self.assertLessEqual(len(calls), 4)

    def test_what_navidrome_sent_there_is_left_out(self):
        calls = []
        d = TS.fetch_listenbrainz("ana", NOW, get=self.fake([self.listen(NOW - 60, submission_client="navidrome"), self.listen(NOW - 90, origin_url="https://youtu.be/x")], calls),
                                  sleep=lambda s: None)
        self.assertEqual(d["plays"], [[int(NOW - 90), "Far", "Song %d" % (NOW - 90), 0, "youtube"]])

    def test_removed_while_it_was_being_read(self):
        def fetch(name, at, key):
            TS.disconnect("u2", "listenbrainz")
            return TS.fetch_listenbrainz(name, at, key, get=self.fake([self.listen(NOW - 60)], []), sleep=lambda s: None)
        TS.connect("u2", "listenbrainz", "ana", now=NOW - 10)
        self.assertIsNone(TS.update("u2", "listenbrainz", now=NOW, fetch=fetch))
        self.assertFalse(E.path("u2", "listenbrainz").exists())
        self.assertFalse(TS.data_path("u2", "listenbrainz").exists())

    def test_busy_halfway_keeps_what_came(self):
        listens, n = [self.listen(NOW - i * 3600) for i in range(1, 41)], []

        def get(url, headers=None):
            n.append(url)
            return (429, None) if len(n) == 2 else self.fake(listens, [])(url) if "/listens" in url else (200, {})
        with mock.patch.object(TS, "LB_PAGE", 20):
            d = TS.fetch_listenbrainz("ana", NOW, get=get, sleep=lambda s: None)
        self.assertEqual((len(d["plays"]), d["back"]), (20, int(NOW - 20 * 3600)))


class Upload(Base):
    def test_spotify_files_feed_the_taste_with_dates(self):
        now = time.time()
        body = {"songs": [["Tide", "Blue Hour"], ["Far", "Not Here"], ["", "Nameless"], "x"],
                "plays": [[int(now - i * DAY), 0, 200] for i in range(1, 5)] + [[int(now - i * DAY - 3600), 1, 190] for i in range(1, 4)]
                + [[int(now - DAY), 2, 200], [int(now - DAY), 9, 200], ["x"], [int(now - 400 * DAY), 0, 200]]}
        TS.import_spotify("u2", body, now)
        self.assertEqual(E.about("u2", "spotify", now)["plays"], 8)
        self.assertEqual(TS.load("u2")["sources"]["spotify"]["matched"], 2)
        self.assertEqual(TS.signals("u2", {"s": {"artist": "Tide", "title": "Blue Hour"}})["s"][1], "you play this on Spotify")
        self.assertIn(("Far", "Not Here", "played 3 times on Spotify", "spotify"), TS.discovery_picks("u2", lambda a, t: False, 5))
        self.assertIn(("Far", "Not Here"), TS.heard_songs("u2"))

    def test_counts_from_an_older_version_go_once_dated_plays_are_in(self):
        now = time.time()
        TS.import_spotify("u2", [{"artist": "Tide", "title": "Blue Hour", "count": 4, "last": now - DAY}], now)
        self.assertIn(("Tide", "Blue Hour"), TS.heard_songs("u2"))
        TS.import_spotify("u2", {"songs": [["Far", "Not Here"]], "plays": [[int(now - DAY), 0, 190]]}, now)
        self.assertEqual(TS.heard_songs("u2"), [("Far", "Not Here")])

    def test_youtube_keeps_music_only(self):
        now = time.time()
        body = {"songs": [["Watched Blue Hour", "Tide - Topic", False], ["Watched Far - Not Here", "Far", False], ["Watched My podcast episode 4", "Talkers - Topic", False],
                          ["Watched How to cook", "A Cook", False]], "plays": [[int(now - DAY - i * 900), i, 0] for i in range(4)]}
        TS.import_youtube("u2", body, now)
        self.assertEqual({(r[1], r[2]) for r in E.rows("u2", "youtube")}, {("Tide", "Blue Hour"), ("Far", "Not Here")})

    def test_nothing_usable_is_refused_in_words(self):
        for bad in ({"songs": [], "plays": []}, {"songs": {}, "plays": 3}, {"songs": [["a", "b"]], "plays": [[1, 0, 5]]}):
            with self.assertRaises(TS.TasteError) as e:
                TS.import_spotify("u2", bad, NOW)
            self.assertEqual(e.exception.code, 400)
        self.assertEqual(TS.load("u2")["sources"], {})

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_the_page_sends_nothing_private(self):
        js = (ROOT / "sonoweb" / "static" / "taste.js").read_text(encoding="utf-8")
        now = time.time()
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))   # noqa: E731
        account = [{"endTime": iso(now - DAY)[:16].replace("T", " "), "artistName": "Tide", "trackName": "Blue Hour", "msPlayed": 200000},
                   {"endTime": iso(now - DAY)[:16].replace("T", " "), "artistName": "Tide", "trackName": "Blue Hour", "msPlayed": 5000}]
        extended = [{"ts": iso(now - 2 * DAY), "ms_played": 180000, "ip_addr": "203.0.113.9", "conn_country": "TT", "platform": "phone",
                     "master_metadata_album_artist_name": "Tide", "master_metadata_track_name": "Blue Hour", "incognito_mode": False},
                    {"ts": iso(now - 2 * DAY), "ms_played": 180000, "incognito_mode": True,
                     "master_metadata_album_artist_name": "Tide", "master_metadata_track_name": "Secret"},
                    {"ts": iso(now - 2 * DAY), "ms_played": 900000, "episode_name": "A Podcast", "master_metadata_track_name": None,
                     "master_metadata_album_artist_name": None}]
        watched = [{"header": "YouTube Music", "title": "Watched Blue Hour", "time": iso(now - DAY), "subtitles": [{"name": "Tide - Topic"}]},
                   {"header": "YouTube Music", "title": "Watched Skipped", "time": iso(now - DAY - 10), "subtitles": [{"name": "Tide - Topic"}]},
                   {"header": "YouTube", "title": "Watched something private", "time": iso(now - 2 * DAY), "subtitles": [{"name": "Someone"}]}]
        script = "const window = {};\n%s\nconst T = window.SonoTaste; console.log(JSON.stringify([T._reduceSpotify(%s), T._reduce(%s)]));" % (
            js, json.dumps([account, extended]), json.dumps(watched))
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        sp, yt = json.loads(out.stdout)
        self.assertEqual(sp["songs"], [["Tide", "Blue Hour"]])                                  # no podcast, no private session
        self.assertEqual([p[1:] for p in sp["plays"]], [[0, 180], [0, 200]])
        self.assertAlmostEqual(sp["plays"][0][0], now - 2 * DAY - 180, delta=2)                 # when it began, not when it ended
        self.assertEqual((yt["songs"], len(yt["plays"])), ([["Watched Blue Hour", "Tide - Topic", True]], 1))

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_the_page_opens_the_zip_as_it_came(self):
        """The .zip from Spotify or Google, packed or not: only the history files in it are opened."""
        import base64
        import io
        import zipfile
        js = (ROOT / "sonoweb" / "static" / "taste.js").read_text(encoding="utf-8")
        zips = {}
        for name, how in (("packed", zipfile.ZIP_DEFLATED), ("plain", zipfile.ZIP_STORED)):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w", how) as z:
                z.writestr("Spotify Account Data/StreamingHistory_music_0.json", json.dumps([{"trackName": "Blue \u6d77"}]))
                z.writestr("Spotify Extended Streaming History/Streaming_History_Audio_2024-2025_1.json", "[]")
                z.writestr("Spotify Extended Streaming History/Streaming_History_Video_2024.json", "[1]")
                z.writestr("Spotify Account Data/Payments.json", "[2]")
                z.writestr("Takeout/YouTube and YouTube Music/history/watch-history.json", "[3]")
                z.comment = b"made by a test"
            zips[name] = base64.b64encode(out.getvalue()).decode()
        script = "const window = {};\n%s\nconst Z = %s; const f = (b, n) => Object.assign(new Blob([Buffer.from(b, 'base64')]), { name: n });\n" \
            "(async () => { const T = window.SonoTaste, o = [];\n" \
            "for (const k of ['packed', 'plain']) o.push(await T._open('spotify', [f(Z[k], 'my.zip')]), await T._open('youtube', [f(Z[k], 'my.ZIP')]));\n" \
            "for (const x of [f('eA==', 'x.zip'), f('eA==', 'x.json'), f('eA==', 'x.txt')]) o.push(await T._open('spotify', [x]).catch((e) => e.message));\n" \
            "console.log(JSON.stringify(o)); })();" % (js, json.dumps(zips))
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        *found, broken, wrong, other = json.loads(out.stdout)
        self.assertEqual(found, [[[{"trackName": "Blue \u6d77"}], []], [[3]]] * 2)
        self.assertIn("can't be opened", broken)
        self.assertIn("isn't Spotify's download", wrong)
        self.assertEqual(wrong, other)

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_the_card_in_plain_words(self):
        js = (ROOT / "sonoweb" / "static" / "taste.js").read_text(encoding="utf-8")
        self.give("listenbrainz", [(NOW - 20 * DAY - i * 3600, "Far", "Song %d" % i, 190, "spotify" if i % 5 else "youtube") for i in range(50)])
        rows = {s["id"]: s for s in TS.view("u2", cfg={}, now=NOW)["sources"]}
        rows["listenbrainz"]["user"] = "<ana>"
        rows["listenbrainz"]["late_since"] = None
        script = "const window = {};\n%s\nconst r = %s;\nconsole.log(JSON.stringify(Object.fromEntries(Object.entries(r).map(([k, s]) => [k, window.SonoTaste._row(s)]))));"
        out = subprocess.run(["node", "-e", script % (js, json.dumps(rows))], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertIn("Spotify: what you played before", got["spotify"])
        self.assertEqual(got["spotify"].count("<li>"), 3)
        for words in ("No Spotify plays have come in since", "Record listening history", "50 plays, from ", "40 on Spotify, 10 on YouTube", "&lt;ana&gt;"):
            self.assertIn(words, got["listenbrainz"])


if __name__ == "__main__":
    unittest.main()
