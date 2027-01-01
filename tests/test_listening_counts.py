"""1 Jan 2027: one listen counts once, for the right listener and the right song, and new lists get their turn."""
import json
import shutil
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonomill.core import ndread, users
from sonomill.discovery import curator_apply, recommend
from sonomill.listening import gapplays, mixsongs, nowplaying_poll, skipdata, taste, ytlistens
from sonomill.mixes import brain, freshness, radio, station
from sonomill.tags import songid
from tests import test_mix_songs as M

NOW = 1_800_000_000.0


def temp(case):
    d = Path(tempfile.mkdtemp(prefix="sono-counts-"))
    case.addCleanup(shutil.rmtree, d, True)
    return d


class Starts(unittest.TestCase):
    ON = [{"id": "s1", "username": "me", "playerName": "P", "title": "Song", "artist": "Band"}]

    def test_the_same_song_after_a_stop_is_a_new_start(self):
        seen, there, rows = {}, {}, []
        for t, found in ((0, self.ON), (10, self.ON), (20, []), (300, self.ON), (310, []), (1000, []), (86400, self.ON)):
            rows += nowplaying_poll.starts(found, seen, NOW + t, 10, there)
        self.assertEqual([r["t"] - NOW for r in rows], [0, 86400], "a pause of some minutes is no new start, a day is")

    def test_a_restart_doesnt_repeat_the_song_that_is_playing(self):
        self.assertEqual(nowplaying_poll.starts(self.ON, {("me", "P"): "s1"}, NOW, 10, {}), [])

    def test_two_songs_with_one_title_are_two_starts(self):
        row = lambda t, artist: {"t": t, "user": "me", "player": "P", "title": "Intro", "artist": artist}
        merged = skipdata.merge_tiers([[row(100, "Alpha Band")], [row(104, "Beta Crew"), row(103, "Alpha Band feat. Kid"), row(102, "")]])
        self.assertEqual([r["artist"] for r in merged], ["Alpha Band", "Beta Crew"])
        cand = {("Intro", "Alpha Band"): {"a"}, ("Intro", "Beta Crew"): {"b"}}
        events, _n = skipdata.classify(merged, cand, {"a": 60, "b": 60}, {}, 1000)
        self.assertEqual([e["id"] for e in events], ["a", "b"])

    def test_fresh_events_give_fresh_dislikes(self):
        with mock.patch.dict(skipdata._cache, {"events": {}, "net": {"u7": {"old": 1.0}}}), \
                mock.patch.object(users, "feed_filter", lambda uid: lambda r: True), mock.patch.object(skipdata, "read_starts", lambda: []):
            skipdata.events("u7", fresh=True)
            self.assertEqual(skipdata.dislikes(uid="u7"), {})

    def test_recommendations_judge_this_listeners_starts_only(self):
        rows = [{"t": 100 + i, "user": u, "player": "P", "title": t, "artist": "A"} for i, (u, t) in
                enumerate((("me", "One"), ("me", "Two"), ("you", "One"), ("you", "Two"), ("you", "One")))]
        db = {"songs": [(1, "p", "One", "A", 200, ""), (2, "p", "Two", "A", 200, "")]}
        with mock.patch.object(skipdata, "read_starts", lambda *a, **k: rows), mock.patch.object(skipdata, "player_faults", lambda: []), \
                mock.patch.object(skipdata, "_stream_users", lambda: []), \
                mock.patch.object(users, "feed_filter", lambda uid=None: lambda r: r["user"] == "me"):
            evidence, n = recommend.build_skip_evidence(db, {1: "one", 2: "two"}, [], 10_000)
        self.assertEqual((evidence, n["starts"]), ({"one": [0, 1]}, 2))


class BrowserListens(unittest.TestCase):
    def test_the_library_is_the_listeners_own(self):
        asked = []
        with mock.patch.object(ytlistens, "ENABLED", True), mock.patch.object(ytlistens, "read_listens", lambda *a, **k: []), \
                mock.patch.object(ytlistens, "library", lambda *a, **k: asked.append(k["uid"]) or ({}, {})), \
                mock.patch.object(songid, "load_library", lambda *a, **k: asked.append(k["uid"]) or []):
            ytlistens.plays(uid="u7")
            ytlistens.unmatched_plays(uid="u8")
        self.assertEqual(asked, ["u7", "u7", "u8", "u8"])

    def test_one_chapter_isnt_the_whole_mix(self):
        from tests.test_browser_plays import MIX, _lib, row
        lib, songs = _lib()
        found = lambda r: [s for _t, s, _h in ytlistens.match([r], lib, songs)[0]]
        self.assertEqual(found(row(10, "Nova", "Blackhole Sun", MIX, 7_200_000)), ["s_blackhole"])
        self.assertEqual(found(row(10, "Someone", "Night Drive", MIX)), [MIX])

    def test_an_empty_history_empties_the_list(self):
        out = temp(self) / "found.tsv"
        out.write_text("artist\ttitle\nOld\tSong\n", encoding="utf-8")
        with mock.patch.object(ytlistens, "read_listens", lambda *a, **k: []), mock.patch.object(mixsongs, "candidates", lambda **k: []), \
                mock.patch.object(ytlistens.sys, "argv", ["ytlistens", "--out", str(out)]):
            ytlistens.main()
        self.assertEqual(len(out.read_text(encoding="utf-8").splitlines()), 1)


class InsideMixes(M.Heard):
    def test_a_song_started_right_after_the_mix_was_counted_ends_it(self):
        self.starts = [{"t": M.T0 - 300, "title": "Chill evening mix", "artist": "Uploader", "user": "me"},
                       {"t": M.T0 + 30, "title": "Something else", "artist": "Z", "user": "me"}]
        self.played((M.T0, "n9"))
        self.assertEqual(self.heard(), ([(M.T0 - 240, "aaaaaaaaaaa")], []), "heard for 330 seconds, not to the end")

    def test_mixes_with_one_title_keep_their_own_starts(self):
        titles = {"a": ("Live Set", "One"), "b": ("Live Set", "Two"), "c": ("Other", "One")}
        named = lambda t, a: mixsongs._named({"title": t, "artist": a}, titles)
        self.assertEqual([named("Live Set", "One"), named("Live Set", "Two"), named("Other", "x"), named("Song", "One")], ["a", "b", "c", None])
        self.assertIs(named("Live Set", "Three"), False)

    def test_one_chapter_in_the_browser_isnt_a_play_of_the_mix(self):
        self.listens = [{"listened_at": int(M.T0), "title": "First Light", "artist": "Alpha Band", "origin_url": "https://youtu.be/" + M.MIX}]
        self.assertEqual(self.heard(), ([], []))


for _name in [n for n in dir(M.Heard) if n.startswith("test_")]:          # those run in test_mix_songs
    setattr(InsideMixes, _name, None)


class OneListen(unittest.TestCase):
    def test_a_scrobble_and_the_stop_of_the_same_play(self):
        stops = [(NOW - 1000, "a", 150.0)]                    # started at -1150, stopped after 150 s
        ev, _n = taste.gather_events([(NOW - 1060, "a"), (NOW - 1500, "a"), (NOW - 1060, "b")], [], [], [], stops, {}, set(), NOW)
        self.assertEqual([(e.track_id, e.ts - NOW, e.played_s) for e in ev if e.track_id == "a"], [(
            "a", -1500, None), ("a", -1150, 150.0)], "the play before it still counts")
        self.assertEqual(len([e for e in ev if e.track_id == "b"]), 1)

    def radio(self, uid, rows, browser=()):
        f = temp(self) / "nd.db"
        con = sqlite3.connect(f)
        con.execute("create table media_file (id, path)")
        con.execute("create table scrobbles (submission_time, media_file_id, user_id)")
        for i, (t, p) in enumerate(rows):
            con.execute("insert into media_file values (?,?)", (i, p))
            con.execute("insert into scrobbles values (?,?,'me')", (t, i))
        con.commit()
        con.close()
        with mock.patch.object(ndread, "connect", lambda **k: sqlite3.connect(f)), mock.patch.object(ndread, "user_id", lambda *a: "me"), \
                mock.patch.object(radio, "TMP", f.parent), mock.patch.object(radio, "_owner_kept_trial_ids", lambda: set()), \
                mock.patch.object(users, "current", lambda: users.OWNER_UID), mock.patch.object(gapplays, "plays", lambda **k: []), \
                mock.patch.object(ytlistens, "plays", lambda **k: list(browser)), mock.patch.object(mixsongs, "plays", lambda **k: []):
            detail = {}
            return [s for _t, s in radio.read_plays(detail, uid=uid)], detail["youtube_plays"]

    def test_radio_counts_every_format_from_the_listeners_own_folders(self):
        own, theirs = radio.PREFIX, radio.LISTENER_PREFIX
        rows = [(1, own + "aaaaaaaaaaa.mp3"), (2, own + "bbbbbbbbbbb.MP3"), (3, own + "ccccccccccc.flac"), (4, own + "cover.jpg"), (5, theirs + "ddddddddddd.mp3")]
        self.assertEqual(self.radio(None, rows)[0], ["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"])
        self.assertEqual(self.radio("u7", rows)[0], ["ddddddddddd"])

    def test_radio_counts_a_listen_both_sides_reported_once(self):
        got = self.radio(None, [(1000, radio.PREFIX + "aaaaaaaaaaa.mp3")], [(1010, "aaaaaaaaaaa"), (90000, "aaaaaaaaaaa")])
        self.assertEqual(got, (["aaaaaaaaaaa", "aaaaaaaaaaa"], 1))


class Lists(unittest.TestCase):
    def test_starting_points_are_never_two_versions_of_one_song(self):
        from tests.test_station import library, listener
        songs = library(n=8)
        songs.families = np.zeros(8, dtype=int)
        songs.families[4:] = np.arange(1, 5)
        for seed in range(20):
            got = station.starts(songs, listener(songs, 0), 4, np.random.default_rng(seed))
            fam = [int(songs.families[songs.pos[k]]) for k in got]
            self.assertEqual(len(set(fam)), len(fam), got)

    def test_scores_run_out_while_the_program_runs(self):
        f = temp(self) / "scores.json"
        f.write_text(json.dumps({"generated": NOW, "weights": {"a": 1.5}}), encoding="utf-8")
        now = [NOW + 60]
        with mock.patch.object(brain, "SCORES", f), mock.patch.dict(brain._cache, {"mtime": None, "weights": {}, "made": 0.0}), \
                mock.patch.object(brain.time, "time", lambda: now[0]):
            self.assertEqual(brain._load(), {"a": 1.5})
            now[0] += brain.MAX_AGE_HOURS * 3600
            self.assertEqual(brain._load(), {})

    def test_newness_knows_every_format(self):
        d = temp(self)
        f = d / "list.m3u8"
        f.write_text("#EXTM3U\n#PLAYLIST:old.mp3\nA/one.mp3\nA/%s.flac\nA/two.MP3\n" % ("c" * 11), encoding="utf-8")
        with mock.patch.object(freshness, "_lists", lambda: [f]), mock.patch.object(freshness, "GYM", d / "none.txt"), \
                mock.patch.dict(freshness._cache, {"key": None, "pos": {}}):
            self.assertEqual(sorted(freshness.positions().values()), [0.0, 1.0, 2.0])

    def test_a_new_list_is_made_before_eight_are_refreshed(self):
        now, songs = time.time(), [{"id": "v%02d" % n} for n in range(30)]
        owned = {"L%d" % i: {"key": "k%d" % i, "name": "List %d" % i, "created": now - 9e5, "refreshed": now - 86400 * (i + 1)} for i in range(8)}
        slate = [{"key": "k%d" % i, "name": "List %d" % i, "rank": i, "song_rows": songs} for i in range(8)] + \
                [{"key": "new", "name": "Brand New", "rank": 9, "song_rows": songs}]
        with mock.patch.object(curator_apply, "nd_ids", return_value={s["id"]: "nd-" + s["id"] for s in songs}), \
                mock.patch.object(curator_apply.brainreg, "pinned_entries", return_value=[]), mock.patch.object(curator_apply.brainreg, "CAP", 30):
            acts, _n = curator_apply.plan({"slate": slate}, {"lists": {}, "owned": owned}, [(i, o["name"]) for i, o in owned.items()], 9)
        self.assertEqual([(a["op"], a["name"]) for a in acts],
                         [("create", "Brand New")] + [("refresh", "List %d" % i) for i in (7, 6, 5, 4, 3)], "the longest ago first")


if __name__ == "__main__":
    unittest.main()
