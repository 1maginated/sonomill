"""Songs, artists and albums in Library on the listener page (sonoweb/shelf.py, roadmap 79, 30 Dec 2026): one walk through what the listener
may see, sorted here, kept for a while. The page's side is in tests/test_shelf_page.py.
    python -m unittest tests.test_shelf -v
"""
import unittest
from unittest import mock

from sonoweb import ndclient, shelf
from tests import test_sonoweb as TS


class Refused(Exception):
    def __init__(self, code, msg, **more):
        super().__init__(msg)
        self.code = code


def song(i, title, artist="Nova", album="Low Tide", aid="al1", **k):
    return dict({"id": "s%d" % i, "title": title, "artist": artist, "artistId": "ar-" + artist, "artists": [{"id": "ar-" + artist, "name": artist}], "displayAlbumArtist": artist,
                 "album": album, "albumId": aid, "coverArt": "mf-s%d_1" % i, "duration": 100, "created": "2026-12-%02dT10:00:00Z" % i, "track": i}, **k)


SONGS = [song(1, "Undertow", playCount=2), song(2, "\u00c9clair", "Juno", "Rooms", "al2", playCount=9, starred="2026-12-01T00:00:00Z", year=2020), song(3, "...and so on", album="[Unknown Album]", aid="al9"),
         song(4, "Zebra", track=0, artists=[{"id": "ar-Nova", "name": "Nova"}, {"id": "ar-Guest", "name": "Guest"}], created="2026-12-04T23:00:00.123456789-04:00")]


class Navidrome:
    def __init__(self, songs=SONGS):
        self.songs, self.calls, self.scan, self.down = list(songs), [], "a", False
        self.folders, self.refused, self.count = [1, 2], False, len(songs)      # count is the whole server's, whoever asks

    def __call__(self, sub, view, **k):
        self.calls.append((view, k))
        if self.down:
            raise ndclient.NDError("away")
        if self.refused:
            raise ndclient.NDError("Wrong username or password", 40)
        if view == "getMusicFolders.view":
            return {"musicFolders": {"musicFolder": [{"id": i, "name": "L%d" % i} for i in self.folders]}}
        if view == "getScanStatus.view":
            return {"scanStatus": {"lastScan": self.scan, "count": self.count}}
        at, n = k["songOffset"], k["songCount"]
        return {"searchResult3": {"song": self.songs[at:at + n]}}

    def walks(self):
        return sum(v == "search3.view" for v, _ in self.calls)


class Base(unittest.TestCase):
    ME = {"id": "nd1", "uid": "u7", "username": "lis", "is_admin": False, "salt": "s", "token": "t"}

    def setUp(self):
        shelf._SHELVES.clear(); shelf._READING.clear()
        self.nd = Navidrome()
        p = mock.patch.object(ndclient.Subsonic, "call", lambda sub, view, **k: self.nd(sub, view, **k))
        p.start(); self.addCleanup(p.stop); self.addCleanup(shelf._SHELVES.clear)

    def ids(self, what, how, at=0):
        return [r["id"] for r in shelf.rows(self.ME, what, how, at, Refused)[what]]


class Order(Base):
    def test_songs(self):
        self.assertEqual(self.ids("songs", "new"), ["s4", "s3", "s2", "s1"])            # 11 PM in Trinidad is the next day in UTC
        self.assertEqual(self.ids("songs", "name"), ["s3", "s2", "s1", "s4"])             # accents and a sign in front don't count
        self.assertEqual(self.ids("songs", "artist"), ["s2", "s3", "s1", "s4"])
        self.assertEqual(self.ids("songs", "plays"), ["s2", "s1", "s3", "s4"])
        self.assertEqual(self.ids("songs", "whatever"), self.ids("songs", "new"))

    def test_a_row_has_what_the_page_shows(self):
        r = shelf.rows(self.ME, "songs", "name", 0, Refused)
        self.assertEqual(r["total"], 4)
        self.assertEqual(r["songs"][1], {"id": "s2", "title": "\u00c9clair", "artist": "Juno", "people": [{"id": "ar-Juno", "name": "Juno"}], "album": "Rooms", "album_id": "al2", "duration": 100,
                                         "cover": "mf-s2_1", "loved": True, "played": None, "added": "2026-12-02T10:00:00Z"})
        self.assertEqual((r["songs"][0]["album"], r["songs"][0]["album_id"]), ("", None))          # "[Unknown Album]" is no album

    def test_artists_with_their_guests(self):
        r = shelf.rows(self.ME, "artists", "songs", 0, Refused)
        self.assertEqual([(a["name"], a["songs"]) for a in r["artists"]], [("Nova", 3), ("Guest", 1), ("Juno", 1)])
        self.assertEqual(r["artists"][0]["cover"], "mf-s1_1")                               # the song of theirs that was played most
        self.assertEqual(self.ids("artists", "name"), ["ar-Guest", "ar-Juno", "ar-Nova"])
        self.assertEqual(self.ids("artists", "plays"), ["ar-Juno", "ar-Nova", "ar-Guest"])

    def test_albums(self):
        self.assertEqual(self.ids("albums", "new"), ["al1", "al2"])
        self.assertEqual(self.ids("albums", "artist"), ["al2", "al1"])
        self.nd.songs.append(song(5, "Two of us", "Someone else")); shelf._SHELVES.clear()
        r = shelf.rows(self.ME, "albums", "name", 0, Refused)["albums"][0]
        self.assertEqual((r["name"], r["artist"], r["songs"], r["year"]), ("Low Tide", "Various artists", 3, None))

    def test_singles_are_named_after_their_artist(self):
        """1 Jan 2027: songs without an album are kept as "Singles", one for each artist, and the page showed that name over and over."""
        self.nd.songs = [song(1, "One", "Nova", "Singles", "al1"), song(2, "Two", "Juno", "Singles", "al2"), song(3, "Three", "Juno", "Rooms", "al3"),
                         song(4, "Four", "Ivy", "Singles", "al4"), song(5, "Five", "Kito", "Singles", "al4")]
        names = [a["name"] for a in shelf.rows(self.ME, "albums", "name", 0, Refused)["albums"]]
        self.assertEqual(names, ["Rooms", "Singles", "Singles by Juno", "Singles by Nova"], "one shared by two artists keeps its name")
        self.assertEqual(shelf.rows(self.ME, "songs", "name", 0, Refused)["songs"][0]["album"], "Singles", "the song's own tag is shown as it is")

    def test_an_artist_and_an_album(self):
        a = shelf.artist(self.ME, "ar-Nova", Refused)
        self.assertEqual(([s["id"] for s in a["songs"]], [b["id"] for b in a["albums"]]), (["s1", "s3", "s4"], ["al1"]))
        b = shelf.album(self.ME, "al1", Refused)
        self.assertEqual(([(s["id"], s["track"]) for s in b["songs"]], b["artist_id"]), ([("s4", None), ("s1", 1)], "ar-Nova"))
        for f, i in ((shelf.artist, "ar-Nobody"), (shelf.album, "al9")):
            with self.assertRaises(Refused) as e:
                f(self.ME, i, Refused)
            self.assertEqual(e.exception.code, 404)

    def test_covers_the_page_can_ask_for(self):
        self.assertEqual(shelf.cover({"coverArt": "dc-al1:2_ab", "albumId": "al1"}), "al-al1")       # a disc's own picture
        self.assertEqual([shelf.cover({"coverArt": c, "albumId": "al1"}) for c in ("mf-1_a", "", None)], ["mf-1_a", None, None])

    def test_an_older_server_knows_one_artist(self):
        self.assertEqual(shelf.people({"artist": "Nova", "artistId": "a1"}), [{"id": "a1", "name": "Nova"}])
        self.assertEqual(shelf.people({"artist": "[Unknown Artist]", "artistId": "a1"}), [])


class Reading(Base):
    def test_pages(self):
        self.nd.songs = [song(1, "T%03d" % i, id="x%d" % i, created="") for i in range(250)]
        with mock.patch.object(shelf, "CHUNK", 100):
            r = [shelf.rows(self.ME, "songs", "name", at, Refused) for at in (0, 100, "200", 300)]
        self.assertEqual([(x["total"], len(x["songs"])) for x in r], [(250, 100), (250, 100), (250, 50), (250, 0)])
        self.assertEqual([k["songOffset"] for v, k in self.nd.calls if v == "search3.view"], [0, 100, 200])      # read once for all four
        with self.assertRaises(Refused):
            shelf.rows(self.ME, "songs", "name", "x", Refused)

    def test_the_player_gets_many_at_once(self):
        self.nd.songs = [song(1, "T%03d" % i, id="x%d" % i, created="") for i in range(250)]
        q = {"sort": "name", "from": "100", "all": "1"}
        r = shelf.route_get(self.ME, "/api/library/songs", lambda k: q.get(k, ""), Refused)
        self.assertEqual((r["total"], len(r["songs"]), r["songs"][0]["title"]), (250, 150, "T100"))
        self.assertEqual(set(r["songs"][0]), {"id", "title", "artist", "duration", "cover"})

    def test_read_again_when_navidrome_scanned_or_after_a_while(self):
        at = lambda t, **k: shelf.shelf_of(self.ME, Refused, now=t, **k)
        at(1000); at(1030); self.assertEqual((self.nd.walks(), len(self.nd.calls)), (1, 3))            # within a minute nobody is asked
        at(1100); self.assertEqual(self.nd.walks(), 1)                                                  # nothing changed
        self.nd.scan = "b"; at(1200); self.assertEqual(self.nd.walks(), 2)
        self.nd.scan = "c"; at(1300, keep=True); self.assertEqual(self.nd.walks(), 2)                    # the next page of what is on screen
        at(1400); at(1400 + shelf.LASTS); self.assertEqual(self.nd.walks(), 4)

    def lose(self, library, *songs):
        """The admin takes one library away from the listener; its songs with it. No scan runs."""
        self.nd.folders.remove(library)
        self.nd.songs = [s for s in self.nd.songs if s["id"] not in songs]

    def test_access_taken_away_ends_the_pages_of_the_old_shelf(self):
        """31 Dec 2026, a bug search with Codex: any page but the first came from the kept shelf without a question, for as long as
        somebody kept asking for one."""
        at = lambda t, **k: sorted(shelf.shelf_of(self.ME, Refused, now=t, **k).songs)
        at(1000)
        self.lose(2, "s2")
        self.assertIn("s2", at(1059, keep=True))                                                # asked less than a minute ago
        self.assertEqual(at(1060, keep=True), ["s1", "s3", "s4"])
        self.assertEqual(at(1061), ["s1", "s3", "s4"])
        self.nd.folders.append(2); self.nd.songs.append(SONGS[1])                                  # given back: there without a scan too
        self.assertIn("s2", at(1200))

    def test_the_first_page_and_a_page_of_its_own_see_it_too(self):
        shelf.shelf_of(self.ME, Refused, now=1000)
        self.lose(2, "s2")
        with mock.patch.object(shelf.time, "time", return_value=1060):
            self.assertNotIn("s2", self.ids("songs", "new"))
            with self.assertRaises(Refused) as e:
                shelf.artist(self.ME, "ar-Juno", Refused)
        self.assertEqual(e.exception.code, 404)

    def test_scrolling_asks_once_a_minute_and_hides_no_scan(self):
        at = lambda t, **k: shelf.shelf_of(self.ME, Refused, now=t, **k)
        first = at(1000)
        self.nd.scan = "b"
        for t in range(1010, 3000, 10):
            self.assertIs(at(t, keep=True), first)                                                  # the rows stand still, also past LASTS
        asked = [v for v, _ in self.nd.calls].count("getMusicFolders.view")
        self.assertEqual((self.nd.walks(), asked), (1, 1 + 33))
        self.assertIsNot(at(3000), first)                                                          # and opening the list again sees the scan

    def test_access_changed_and_navidrome_away_while_reading_again(self):
        shelf.shelf_of(self.ME, Refused, now=1000)
        self.lose(2, "s2")
        with mock.patch.object(shelf, "_walk", side_effect=ndclient.NDError("away")), self.assertRaises(Refused) as e:
            shelf.shelf_of(self.ME, Refused, keep=True, now=1100)
        self.assertEqual(e.exception.code, 503)
        self.assertEqual(shelf._SHELVES, {})

    def test_a_login_navidrome_refuses_gets_nothing_kept(self):
        for keep in (True, False):
            self.nd.refused = False; shelf.shelf_of(self.ME, Refused, now=1000); self.nd.refused = True
            with self.assertRaises(Refused) as e:
                shelf.shelf_of(self.ME, Refused, keep=keep, now=1100)
            self.assertEqual((e.exception.code, shelf._SHELVES), (401, {}))

    def test_navidrome_away_while_scrolling(self):
        first = shelf.shelf_of(self.ME, Refused, now=1000)
        self.nd.down, n = True, len(self.nd.calls)
        for t in (1100, 1110, 1120):
            self.assertIs(shelf.shelf_of(self.ME, Refused, keep=True, now=t), first)
        self.assertEqual(len(self.nd.calls), n + 1)                                                  # one time-out, not one a page

    def test_navidrome_away(self):
        self.nd.down = True
        with self.assertRaises(Refused) as e:
            shelf.shelf_of(self.ME, Refused, now=1000)
        self.assertEqual(e.exception.code, 503)
        self.nd.down = False; shelf.shelf_of(self.ME, Refused, now=1000); self.nd.down = True
        self.assertEqual(len(shelf.shelf_of(self.ME, Refused, now=9000).songs), 4)                      # what was read before is better than nothing

    def test_a_heart_given_here_shows_at_once_and_only_for_that_listener(self):
        other = dict(self.ME, id="nd2")
        for u in (self.ME, other):
            shelf.shelf_of(u, Refused, now=1000)
        shelf.loved(self.ME, "s1", True); shelf.loved(self.ME, "s2", False); shelf.loved(self.ME, "gone", True); shelf.loved({}, "s1", True)
        hearts = lambda u: [i for i, s in sorted(shelf._SHELVES[u["id"]].songs.items()) if s.loved]
        self.assertEqual((hearts(self.ME), hearts(other)), (["s1"], ["s2"]))

    def test_only_so_many_are_kept(self):
        with mock.patch.object(shelf, "SHELVES", 2):
            for i, who in enumerate(("a", "b", "a", "c")):
                shelf.shelf_of(dict(self.ME, id=who), Refused, now=1000 + i)
        self.assertEqual(sorted(shelf._SHELVES), ["a", "c"])

    def test_a_navidrome_admin_reads_their_own_library_and_their_collections_only(self):
        from sonomill.accounts import shared
        from sonomill.core import ndread
        con = mock.Mock(); con.execute.return_value = [(1, "/music"), (2, "/listeners/u2"), (5, "/listeners/_shared/x")]
        with mock.patch.object(ndread, "connect", return_value=con), mock.patch.object(ndread, "library_ids", return_value=[1]), \
                mock.patch.object(shared, "wanted_ids", side_effect=lambda uid, libs: [libs["/listeners/_shared/x"]]):
            shelf.shelf_of(dict(self.ME, is_admin=True), Refused)
        self.assertEqual(self.nd.calls[-1][1]["musicFolderId"], [1, 5])
        shelf._SHELVES.clear(); shelf.shelf_of(self.ME, Refused)
        self.assertNotIn("musicFolderId", self.nd.calls[-1][1])                                      # everyone else: what Navidrome lets them see


class Pages(TS.ServerTest):
    def setUp(self):
        super().setUp()
        shelf._SHELVES.clear()
        self.nd = Navidrome()
        self.addCleanup(shelf._SHELVES.clear)
        self._m.append(mock.patch.object(ndclient.Subsonic, "call", lambda sub, view, **k: self.nd(sub, view, **k) if view[:4] in ("sear", "getS") else {})); self._m[-1].start()

    def test_only_for_a_signed_in_listener(self):
        self.assertEqual(self.call("GET", "/api/library/songs")[0], 401)
        self.assertEqual(self.call("GET", "/api/library/songs", cookie=self.login("boss")[0])[0], 403)

    def test_answers(self):
        ck, _ = self.login()
        get = lambda p: self.call("GET", "/api/library/" + p, cookie=ck)[:2]
        st, d = get("songs?sort=name")
        self.assertEqual((st, [s["id"] for s in d["songs"]]), (200, ["s3", "s2", "s1", "s4"]))
        self.assertEqual([get(p)[0] for p in ("artists", "albums?sort=artist&from=100", "artist?id=ar-Nova", "album?id=al1", "album?id=al9", "album", "artist?id=a/b", "other", "songs?from=x")],
                         [200, 200, 200, 200, 404, 400, 400, 404, 400])
        self.assertEqual(self.call("POST", "/api/home/love", {"id": "s1", "on": True}, cookie=ck)[0], 200)
        self.assertTrue(get("songs?sort=plays")[1]["songs"][1]["loved"])


for _n in [n for n in dir(TS.ServerTest) if n.startswith("test_")]:      # run only this file's own tests, not the parent's again
    setattr(Pages, _n, None)


if __name__ == "__main__":
    unittest.main()
