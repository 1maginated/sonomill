r"""Mixes on the listener page, first part (14 Dec 2026, roadmap item 28): the tracklist of one of your own playlists and
"Keep a copy", both with your own Navidrome login (sonoweb/playlistweb.py).
    python -m unittest tests.test_mix_tracklist -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonoweb import mydash, ndclient, playlistweb as P  # noqa: E402

USER = {"id": "nd-lis", "username": "lis", "is_admin": False}


class Err(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def song(i):
    return {"id": "s%d" % i, "title": "Song %d" % i, "artist": "Artist %d" % (i % 3), "duration": 120 + i, "coverArt": "c%d" % i}


class FakeSub:
    lists, plays, calls, down, new_id = [], {}, [], False, "new1"

    def __init__(self, user, *a, **k):
        self.user = user

    def playlists(self):
        if FakeSub.down:
            raise ndclient.NDError("navidrome unreachable: OSError")
        return [dict(p) for p in FakeSub.lists]

    def call(self, view, **kw):
        FakeSub.calls.append((view, kw))
        if FakeSub.down:
            raise ndclient.NDError("navidrome unreachable: OSError")
        if view == "getPlaylists.view":
            return {"playlists": {"playlist": [dict(p) for p in FakeSub.lists]}}
        if view == "getPlaylist.view":
            if kw["id"] not in FakeSub.plays:
                raise ndclient.NDError("not found", 70)
            p = next(x for x in FakeSub.lists if x["id"] == kw["id"])
            return {"playlist": dict(p, entry=[song(i) for i in FakeSub.plays[kw["id"]]])}
        if view == "createPlaylist.view":
            FakeSub.lists = FakeSub.lists + [{"id": FakeSub.new_id, "name": kw["name"], "owner": "lis"}]
            FakeSub.plays[FakeSub.new_id] = [int(i[1:]) for i in kw["songId"]]
            return {"playlist": {"id": FakeSub.new_id, "name": kw["name"]}}
        if view == "updatePlaylist.view":
            FakeSub.adds_left -= 1
            if FakeSub.adds_left != 0 or FakeSub.lost == "answer":
                FakeSub.plays[kw["playlistId"]] = FakeSub.plays[kw["playlistId"]] + [int(i[1:]) for i in kw.get("songIdToAdd", [])]
            if FakeSub.adds_left == 0:
                raise ndclient.NDError("navidrome unreachable: TimeoutError")
        return {}


class Base(unittest.TestCase):
    def setUp(self):
        FakeSub.lists = [{"id": "d1", "name": "Daily Mix 1", "owner": "lis", "songCount": 3},
                         {"id": "dz", "name": "Discovery", "owner": "lis", "songCount": 2},
                         {"id": "p1", "name": "Road trip", "owner": "lis", "songCount": 1},
                         {"id": "x9", "name": "Daily Mix 1", "owner": "lis2", "songCount": 3}]
        FakeSub.plays = {"d1": [1, 2, 3], "dz": [4, 5], "p1": [1], "x9": [7, 8, 9]}
        FakeSub.calls, FakeSub.down, FakeSub.adds_left, FakeSub.lost = [], False, -1, "question"      # adds_left: which add fails
        m = mock.patch.object(ndclient, "Subsonic", FakeSub)
        m.start()
        self.addCleanup(m.stop)
        self.s = {"user": dict(USER)}


class Tracks(Base):
    def test_own_mix_lists_its_songs(self):
        r = P.tracks(self.s, "d1", Err)
        self.assertEqual(r["name"], "Daily Mix 1")
        self.assertEqual(r["kind"], "daily")
        self.assertEqual([t["id"] for t in r["songs"]], ["s1", "s2", "s3"])
        self.assertEqual(r["songs"][0], {"id": "s1", "title": "Song 1", "artist": "Artist 1", "duration": 121,
                                         "cover": "c1", "loved": False, "played": None, "people": [], "album_id": None})
        self.assertTrue(r["copy_name"])
        self.assertEqual(P._kind(r["copy_name"]), "other")       # the suggested copy name is one Sonomill never remakes

    def test_a_very_long_list_is_cut_and_says_so(self):
        with mock.patch.object(P, "MAX_SONGS", 2):
            r = P.tracks(self.s, "d1", Err)
        self.assertEqual((len(r["songs"]), r["total"]), (2, 3))

    def test_someone_elses_list_is_refused(self):
        with self.assertRaises(Err) as e:
            P.tracks(self.s, "x9", Err)
        self.assertEqual(e.exception.code, 404)

    def test_bad_id(self):
        with self.assertRaises(Err) as e:
            P.tracks(self.s, "../x", Err)
        self.assertEqual(e.exception.code, 400)

    def test_server_down(self):
        FakeSub.down = True
        with self.assertRaises(Err) as e:
            P.tracks(self.s, "d1", Err)
        self.assertEqual(e.exception.code, 503)

    def test_discovery_copy_name_is_still_a_hand_made_name(self):
        self.assertEqual(P._kind(P.tracks(self.s, "dz", Err)["copy_name"]), "other")


class Copy(Base):
    def test_copy_makes_a_new_list_with_every_song(self):
        r = P.copy(self.s, {"playlist": "d1", "name": "Keepers"}, Err)
        self.assertTrue(r["ok"])
        self.assertEqual(r["id"], "new1")
        made = [c for c in FakeSub.calls if c[0] == "createPlaylist.view"]
        self.assertEqual(made, [("createPlaylist.view", {"name": "Keepers", "songId": ["s1", "s2", "s3"]})])

    def test_long_mix_is_copied_in_chunks(self):
        FakeSub.plays["d1"] = list(range(1, 251))
        P.copy(self.s, {"playlist": "d1", "name": "Big keep"}, Err)
        made = [c for c in FakeSub.calls if c[0] == "createPlaylist.view"]
        adds = [c for c in FakeSub.calls if c[0] == "updatePlaylist.view"]
        self.assertEqual(len(made[0][1]["songId"]), P.CHUNK)
        got = made[0][1]["songId"] + [s for c in adds for s in c[1]["songIdToAdd"]]
        self.assertEqual(got, ["s%d" % i for i in range(1, 251)])
        self.assertTrue(all(c[1]["playlistId"] == "new1" for c in adds))

    def test_a_copy_that_stopped_halfway_is_finished_by_the_same_again(self):
        """31 Dec 2026, a bug search with Codex: the list stayed at its first songs, and the same name was refused from then on."""
        want = list(range(1, 251))
        for lost, left in (("question", 1), ("question", 2), ("answer", 1)):
            with self.subTest(lost=lost, left=left):
                self.setUp()
                FakeSub.plays["d1"], FakeSub.lost, FakeSub.adds_left = want, lost, left
                with self.assertRaises(Err) as e:
                    P.copy(self.s, {"playlist": "d1", "name": "Big keep"}, Err)
                self.assertEqual(e.exception.code, 503)
                self.assertIn("%d of 250" % (100 * left), e.exception.msg)
                r = P.copy(self.s, {"playlist": "d1", "name": "big  keep"}, Err)
                self.assertEqual((r["id"], r["message"].split(" from")[0]), ("new1", "Kept 250 songs"))
                self.assertEqual(FakeSub.plays["new1"], want)
                self.assertEqual([c[0] for c in FakeSub.calls].count("createPlaylist.view"), 1)
                with self.assertRaises(Err) as e:                                  # whole now, so the name is taken
                    P.copy(self.s, {"playlist": "d1", "name": "Big keep"}, Err)
                self.assertEqual(e.exception.code, 409)

    def test_only_the_very_start_of_the_mix_counts_as_halfway(self):
        FakeSub.plays["d1"] = list(range(1, 251))
        for have in ([1], list(range(1, 100)), list(range(2, 102)), list(range(1, 100)) + [7], [], list(range(1, 301))):
            FakeSub.plays["p1"] = have
            with self.assertRaises(Err) as e:
                P.copy(self.s, {"playlist": "d1", "name": "Road trip"}, Err)
            self.assertEqual((e.exception.code, FakeSub.plays["p1"]), (409, have))
        FakeSub.plays["p1"] = list(range(1, 101))
        FakeSub.lists = FakeSub.lists + [{"id": "p2", "name": "road trip", "owner": "lis"}]      # two of that name: which one?
        with self.assertRaises(Err):
            P.copy(self.s, {"playlist": "d1", "name": "Road trip"}, Err)

    def test_more_lists_than_the_page_shows(self):
        """1 Jan 2027, a bug search with Codex: a name was only looked for among the first 200 lists."""
        many = [{"id": "m%d" % i, "name": "A list %03d" % i, "owner": "lis"} for i in range(P.MAX_LISTS)]
        FakeSub.lists, FakeSub.plays["d1"] = FakeSub.lists + many, list(range(1, 251))
        for press in (lambda: P.copy(self.s, {"playlist": "d1", "name": "road trip"}, Err),
                      lambda: P.new(self.s, {"song": "s1", "name": "road trip"}, Err)):
            with mock.patch.object(P, "_song", return_value={"title": "Song 1"}), self.assertRaises(Err) as e:
                press()
            self.assertEqual(e.exception.code, 409)
        FakeSub.adds_left = 1                                                     # a copy that stops halfway is found again
        with self.assertRaises(Err):
            P.copy(self.s, {"playlist": "d1", "name": "Zzz"}, Err)
        P.copy(self.s, {"playlist": "d1", "name": "Zzz"}, Err)
        self.assertEqual((FakeSub.plays["new1"], [c[0] for c in FakeSub.calls].count("createPlaylist.view")), (list(range(1, 251)), 1))
        self.assertEqual(len(P.mine(self.s, Err)["playlists"]), P.MAX_LISTS)

    def test_two_presses_make_one_copy(self):
        FakeSub.plays["d1"], again, real = list(range(1, 251)), [], FakeSub.call

        def call(sub, view, **kw):
            if view == "updatePlaylist.view" and not again:
                again.append(0)
                with self.assertRaises(Err) as e:
                    P.copy(self.s, {"playlist": "d1", "name": "Big keep"}, Err)
                again.append(e.exception.code)
            return real(sub, view, **kw)
        with mock.patch.object(FakeSub, "call", call):
            P.copy(self.s, {"playlist": "d1", "name": "Big keep"}, Err)
        self.assertEqual((again, FakeSub.plays["new1"], P._COPYING), ([0, 409], list(range(1, 251)), set()))

    def test_name_rules(self):
        for name, code in (("", 400), ("x" * 61, 400), ("Daily Mix 9", 400), ("road TRIP", 409)):
            with self.assertRaises(Err) as e:
                P.copy(self.s, {"playlist": "d1", "name": name}, Err)
            self.assertEqual(e.exception.code, code, name)
        self.assertFalse(any(c[0] == "createPlaylist.view" for c in FakeSub.calls))

    def test_cannot_copy_someone_elses_list(self):
        with self.assertRaises(Err) as e:
            P.copy(self.s, {"playlist": "x9", "name": "Mine now"}, Err)
        self.assertEqual(e.exception.code, 404)

    def test_empty_mix(self):
        FakeSub.plays["d1"] = []
        with self.assertRaises(Err) as e:
            P.copy(self.s, {"playlist": "d1", "name": "Nothing"}, Err)
        self.assertEqual(e.exception.code, 400)


class TakeOut(Base):
    """30 Dec 2026 (roadmap 79): one song out of a playlist of your own, and never out of one that would get it back."""
    def go(self, pid, sid, at=0):
        return P.takeout(self.s, {"playlist": pid, "song": sid, "at": at}, Err)

    def removed(self):
        return [c[1] for c in FakeSub.calls if c[0] == "updatePlaylist.view"]

    def test_the_place_on_the_page_counts_when_a_song_is_there_twice(self):
        FakeSub.plays["p1"] = [1, 2, 1, 3]
        self.assertIn("Road trip", self.go("p1", "s1", 2)["message"])
        self.assertEqual(self.removed(), [{"playlistId": "p1", "songIndexToRemove": 2}])

    def test_a_list_that_changed_meanwhile_loses_the_right_song(self):
        FakeSub.plays["p1"] = [9, 8, 1]
        self.go("p1", "s1", 0)
        self.assertEqual(self.removed(), [{"playlistId": "p1", "songIndexToRemove": 2}])

    def test_a_song_that_is_gone_removes_nothing(self):
        self.assertTrue(self.go("p1", "s7")["gone"])
        self.assertEqual(self.removed(), [])

    def test_lists_that_would_get_it_back_are_refused(self):
        FakeSub.lists.append({"id": "yt", "name": "Gym", "owner": "lis", "songCount": 1, "comment": "Auto-imported from 'Music/Gym.m3u'"})
        FakeSub.plays["yt"] = [1]
        for pid, code in (("d1", 400), ("dz", 400), ("yt", 400), ("x9", 404)):
            with self.assertRaises(Err) as e:
                self.go(pid, "s1")
            self.assertEqual(e.exception.code, code, pid)
        self.assertEqual(self.removed(), [])
        self.assertEqual([(t["synced"], t["editable"]) for t in (P.tracks(self.s, i, Err) for i in ("yt", "p1", "d1"))],
                         [(True, False), (False, True), (False, False)])

    def test_the_page_knows_hearts_covers_and_the_last_play(self):
        with mock.patch.object(P, "_entries", return_value=[dict(song(1), starred="2026-12-01T00:00:00Z", played="2026-12-29T03:00:00Z"), song(2)]):
            a, b = P.tracks(self.s, "p1", Err)["songs"]
        self.assertEqual((a["loved"], a["cover"], a["played"]), (True, "c1", "2026-12-29T03:00:00Z"))
        self.assertEqual((b["loved"], b["played"]), (False, None))


class MixCards(Base):
    def test_mix_cards_carry_their_id(self):
        out = mydash.mixes(USER, FakeSub(USER))
        self.assertEqual({m["id"] for m in out}, {"d1", "dz", "p1"})


class ClientWiring(unittest.TestCase):
    """The cards open the list's page (its own tests: tests/test_library_page.py)."""
    STATIC = ROOT / "sonoweb" / "static"

    def test_cards_open_the_mix(self):
        js = (self.STATIC / "home.js").read_text(encoding="utf-8")
        self.assertIn("data-mix=", js)
        mx = (self.STATIC / "mixes.js").read_text(encoding="utf-8")
        for bit in ("/api/playlists/tracks?id=", "/api/playlists/copy", "/api/playlists/feedback", "/api/playlists/takeout", "SonoAddTo.open(", "X-Sonomill"):
            self.assertIn(bit, mx)
        self.assertNotIn("style=", mx)


if __name__ == "__main__":
    unittest.main()
