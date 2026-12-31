r"""Home's rows on a page that plays music (roadmap 79e, sonoweb/homerows.py). The library, the plays and Navidrome are made up.
    python -m unittest tests.test_home_rows -v
"""
import re
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from sonoweb import homerows, ndclient, playweb, shelf, stationweb
from tests import test_player_station_web as station_test

N, DAY = station_test.N, 86400


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


class Rows(station_test.Station):
    """Station's made-up library: 120 songs, three to an artist, an album of four songs for every four."""

    def setUp(self):
        super().setUp()
        shelf._SHELVES.clear(); shelf._READING.clear()
        self.now, self.scrobbled, self.extra = time.time(), [], {}
        m = mock.patch.object(homerows, "_heard", lambda user, now, con: sorted(self.scrobbled, reverse=True))
        m.start(); self.addCleanup(m.stop)

    def navidrome(self, view, **k):
        if view == "getScanStatus.view":
            return {"scanStatus": {"lastScan": "x", "count": N}}
        if view != "search3.view":
            return super().navidrome(view, **k)
        songs = [dict({"id": "n%03d" % i, "title": "Song %03d" % i, "duration": 200, "coverArt": "c%d" % i, "album": "Album %d" % (i // 4), "albumId": "al%d" % (i // 4),
                       "artists": [{"id": "ar%d" % (i // 3), "name": "Artist %d" % (i // 3)}], "artist": "Artist %d" % (i // 3), "playCount": 0,
                       "created": iso(self.now - 300 * DAY), "track": i % 4 + 1}, **self.extra.get(i, {})) for i in range(N)]
        return {"searchResult3": {"song": songs if not k.get("songOffset") else []}}

    def listen(self, times=4, artists=range(8)):
        """Plays of the last days: the first artists, `times` for each of their songs."""
        for a in artists:
            for i in range(a * 3, a * 3 + 3):
                self.extra[i] = {"playCount": times, "played": iso(self.now - 3 * DAY)}
                self.scrobbled += [(self.now - 3 * DAY - n * 3600 - i, "n%03d" % i) for n in range(times)]
        self.played = [(t, "k" + s[1:]) for t, s in self.scrobbled]

    def rows(self, want=200):
        st, d, _ = self.call("GET", "/api/home/rows", cookie=self.ck)
        self.assertEqual(st, want, d)
        self.assertFalse(want == 200 and {len(r["items"]) for r in d["rows"]} & {0, 1, 2}, "no row is nearly empty")
        return d

    def row(self, name):
        return next((r["items"] for r in self.rows()["rows"] if r["id"] == name), None)

    def save(self, body, want=200):
        st, d, _ = self.call("POST", "/api/home/rows", body, cookie=self.ck)
        self.assertEqual(st, want, d)
        return d

    def forget(self):
        shelf._SHELVES.clear()

    def test_only_with_the_player_on(self):
        self.set_cfg(listener_web={"player": False})
        self.rows(404)
        self.save({"played": "p1"}, 404)

    def test_somebody_without_plays_gets_songs_to_start_with_and_no_empty_rows(self):
        self.assertEqual([r["id"] for r in self.rows()["rows"]], ["today"])

    def test_the_rows_stand_in_their_order(self):
        self.listen()
        self.extra.update({i: {"starred": "x", "playCount": 9, "played": iso(self.now - 200 * DAY)} for i in range(60, 80)})
        self.extra.update({i: {"created": iso(self.now - DAY)} for i in range(100, 110)})
        ids = [r["id"] for r in self.rows()["rows"]]
        self.assertEqual(ids, [i for i in homerows.IDS if i in ids])
        self.assertLessEqual({"jump", "today", "like1", "lately", "stations", "artists", "again", "albums", "new", "like2"}, set(ids))

    def test_today_stays_the_same_until_tomorrow(self):
        self.listen()
        first = self.row("today")
        self.assertEqual(len(first), homerows.TODAY)
        self.forget(); self.listen(artists=range(8, 16))
        self.assertEqual([s["id"] for s in self.row("today")], [s["id"] for s in first])
        user = {"id": "u", "uid": self.me["user"]["uid"] if "uid" in self.me["user"] else "u1"}
        with mock.patch.object(time, "strftime", lambda *a: "2099-01-01"):
            self.assertNotEqual([s["id"] for s in self.row("today")], [s["id"] for s in first], user)

    def test_no_song_is_there_because_it_is_like_itself(self):
        self.listen()
        self.extra.update({i: dict(self.extra.get(i, {}), title="Tough & Alone") for i in range(0, N, 2)})      # by several artists
        notes = [(s["title"], s.get("note")) for s in self.row("today")]
        self.assertNotIn(("Tough & Alone", "Like Tough & Alone"), notes)
        self.assertTrue([n for _t, n in notes if n], notes)

    def test_not_for_me_leaves_every_row_at_once(self):
        self.listen()
        song = self.row("today")[0]["id"]
        self.post("mark", {"song": song, "kind": "no"})
        for r in self.rows()["rows"]:
            self.assertNotIn(song, [s.get("id") for s in r["items"]], r["id"])

    def test_a_song_is_picked_for_one_row_only(self):
        self.listen()
        rows = {r["id"]: [s["id"] for s in r["items"]] for r in self.rows()["rows"]}
        picked = rows["today"] + rows["like1"] + rows["like2"]
        self.assertEqual(len(picked), len(set(picked)))

    def test_more_like_an_artist_is_by_others_and_sounds_alike(self):
        self.listen()
        r = next(r for r in self.rows()["rows"] if r["id"] == "like1")
        name = r["title"].removeprefix("More like ")
        self.assertNotIn(name, {s["artist"] for s in r["items"]})

    def test_stations_have_three_or_four_artists_and_each_artist_stands_on_one(self):
        self.listen(artists=range(16))
        cards = self.row("stations")
        names = [a["name"] for c in cards for a in c["artists"]]
        self.assertTrue(all(3 <= len(c["artists"]) <= 4 for c in cards))
        self.assertEqual(len(names), len(set(names)))

    def test_a_station_starts_from_all_its_artists(self):
        d = self.more(start={"artists": ["Artist 1", "Artist 2", "Artist 3"]}, n=5)
        self.assertIn(d["songs"][0]["id"], {"n%03d" % i for i in range(3, 12)})
        self.more(start={"artists": ["Nobody"]}, want=404)
        self.more(start={"artists": "Artist 1"}, want=404)

    def test_guides_take_every_artist_in_turn(self):
        songs = mock.Mock(pos={k: i for i, k in enumerate("abcdefg")}, artists=[0, 0, 0, 0, 0, 1, 2])
        taste = mock.Mock(count=[9, 8, 7, 6, 5, 1, 0])
        self.assertEqual(set(stationweb._guides(list("abcdefg"), songs, taste)), set("abcfg"))

    def test_not_heard_for_a_while_is_liked_and_long_ago(self):
        self.extra = {i: {"starred": "x", "played": iso(self.now - (90 if i < 6 else 5) * DAY)} for i in range(0, 40, 1)}
        self.extra[50] = {"playCount": 1, "played": iso(self.now - 300 * DAY)}
        got = self.row("again")
        self.assertLessEqual({s["id"] for s in got}, {"n%03d" % i for i in range(6)})
        self.assertTrue(all(s["note"].startswith("Last played in ") for s in got))

    def test_a_long_mix_is_no_song_for_a_row(self):
        self.extra = {i: {"created": iso(self.now - DAY), "duration": 3600 if i == 3 else 200} for i in range(8)}
        self.assertEqual({s["id"] for s in self.row("new")}, {"n%03d" % i for i in range(8) if i != 3})

    def test_what_was_started_comes_back_in_jump_back_in_and_top_mixes(self):
        self.listen()
        self.save({"played": "artist/ar30"})
        for i in ("p1", "p2", "p3", "p4", "p4", "p3", "p2", "p1"):
            self.save({"played": i})
        got = self.row("jump")
        self.assertEqual({x["id"] for x in got[:5]}, {"p1", "p2", "p3", "p4", "ar30"})
        self.assertEqual({x["id"] for x in self.row("top")}, {"p1", "p2", "p3", "p4"})
        for bad in ("", "library/songs", "row/today", "a b", "artist/", "x/y"):
            self.save({"played": bad}, 400)

    def test_lists_of_another_listener_stay_theirs(self):
        self.listen()
        con = homerows.connect()
        with con:
            con.executemany("insert into home_lists values ('somebody', ?, ?)", [("theirs", self.now)] * 3)
        con.close()
        self.assertNotIn("theirs", [x["id"] for x in self.row("jump")])

    def test_rows_can_be_hidden_and_come_back(self):
        self.assertEqual(self.save({"hidden": ["again", "today"]})["hidden"], ["today", "again"])
        self.assertEqual(self.rows()["hidden"], ["today", "again"])
        self.assertFalse(stationweb.choice(self.me["user"].get("uid") or "u1")["on"], "the player's own choices are kept beside it")
        self.save({"hidden": ["nothing"]}, 400)
        self.save({"hidden": "today"}, 400)
        self.save({"hidden": []})
        self.assertEqual(self.rows()["hidden"], [])

    def test_while_the_station_reads_the_library_the_other_rows_are_there(self):
        self.listen()
        with mock.patch.object(stationweb, "_INDEX", station_test.Index(None, loading=True)):
            d = self.rows()
        self.assertTrue(d["loading"])
        self.assertIn("lately", [r["id"] for r in d["rows"]])
        self.assertFalse(self.rows()["loading"])

    def test_once_picked_the_day_needs_no_station(self):
        self.listen(artists=range(16))
        first = {r["id"]: r["items"] for r in self.rows()["rows"]}
        with mock.patch.object(stationweb, "_INDEX", station_test.Index(None, loading=True)):
            d = self.rows()
        self.assertFalse(d["loading"])
        self.assertEqual({r["id"]: r["items"] for r in d["rows"]}, first)


for name in [n for n in dir(station_test.Station) if n.startswith("test_")]:
    setattr(Rows, name, None)               # Station's own tests run in their own file


class Heard(unittest.TestCase):
    def test_navidrome_and_this_page_together_newest_first(self):
        import sqlite3
        con = sqlite3.connect(":memory:")
        con.execute("create table scrobbles (user_id text, media_file_id text, submission_time integer)")
        con.executemany("insert into scrobbles values (?, ?, ?)", [("me", "a", 1000), ("me", "b", 900), ("you", "c", 1000)])
        plays = [{"started": 1100.0, "song": "d", "listened": 40, "reason": ""}, {"started": 1200.0, "song": "e", "listened": 5, "reason": "next"}]
        with mock.patch.object(playweb, "plays", return_value=plays), mock.patch("sonomill.core.ndread.connect", return_value=con):
            self.assertEqual([i for _t, i in homerows._heard({"id": "me"}, 1500, None)], ["d", "a", "b"])

    def test_without_navidromes_file_the_page_still_answers(self):
        with mock.patch.object(playweb, "plays", return_value=[]), mock.patch("sonomill.core.ndread.connect", side_effect=OSError):
            self.assertEqual(homerows._heard({"id": "me"}, 1500, None), [])


class Page(unittest.TestCase):
    """static/rows.js: what must agree with the server and with the page's rules (no inline styles, colours from the tokens)."""

    def setUp(self):
        self.at = Path(homerows.__file__).parent / "static"
        self.js, self.css = (self.at / "rows.js").read_text("utf-8"), (self.at / "rows.css").read_text("utf-8")

    def test_the_page_and_the_server_have_the_same_rows_in_the_same_order(self):
        order = re.search(r"const ORDER = \[(.*?)\];", self.js).group(1)
        self.assertEqual(tuple(re.findall(r'"(\w+)"', order)), homerows.IDS)

    def test_it_comes_with_the_player_only(self):
        self.assertNotIn("rows.js", (self.at / "index.html").read_text("utf-8"))
        playing = (self.at / "playing.js").read_text("utf-8")
        self.assertIn('"rows.js"', playing)
        self.assertIn('"rows.css"', playing)

    def test_no_inline_styles_and_no_colours_of_its_own(self):
        self.assertNotRegex(self.js, r"style=|cssText")
        self.assertNotRegex(self.css, r"#[0-9a-fA-F]{3,8}\b|rgb\(")

    def test_calm_motion_and_the_device_stop_the_movement(self):
        self.assertIn(":root[data-calm]", self.css)
        self.assertIn("prefers-reduced-motion: reduce", self.css)


if __name__ == "__main__":
    unittest.main()
