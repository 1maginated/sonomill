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
            return {"playlist": {"id": FakeSub.new_id, "name": kw["name"]}}
        return {}


class Base(unittest.TestCase):
    def setUp(self):
        FakeSub.lists = [{"id": "d1", "name": "Daily Mix 1", "owner": "lis", "songCount": 3},
                         {"id": "dz", "name": "Discovery", "owner": "lis", "songCount": 2},
                         {"id": "p1", "name": "Road trip", "owner": "lis", "songCount": 1},
                         {"id": "x9", "name": "Daily Mix 1", "owner": "lis2", "songCount": 3}]
        FakeSub.plays = {"d1": [1, 2, 3], "dz": [4, 5], "p1": [1], "x9": [7, 8, 9]}
        FakeSub.calls, FakeSub.down = [], False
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
        self.assertEqual(r["songs"][0], {"id": "s1", "title": "Song 1", "artist": "Artist 1", "duration": 121})
        self.assertTrue(r["copy_name"])
        self.assertEqual(P._kind(r["copy_name"]), "other")       # the suggested copy name is one Sonomill never remakes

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


class MixCards(Base):
    def test_mix_cards_carry_their_id(self):
        out = mydash.mixes(USER, FakeSub(USER))
        self.assertEqual({m["id"] for m in out}, {"d1", "dz", "p1"})


class ClientWiring(unittest.TestCase):
    """The page loads the dialog and cards open it; no inline styles or raw colours (CSP and token rules)."""
    STATIC = ROOT / "sonoweb" / "static"

    def test_page_has_dialog_and_script(self):
        html = (self.STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="mixDlg"', html)
        self.assertLess(html.index("static/addto.js"), html.index("static/mixes.js"))
        self.assertLess(html.index("static/mixes.js"), html.index("static/home.js"))

    def test_cards_open_the_mix(self):
        js = (self.STATIC / "home.js").read_text(encoding="utf-8")
        self.assertIn("data-mix=", js)
        mx = (self.STATIC / "mixes.js").read_text(encoding="utf-8")
        for bit in ("/api/playlists/tracks?id=", "/api/playlists/copy", "/api/playlists/feedback", "data-addto=", "X-Sonomill"):
            self.assertIn(bit, mx)
        self.assertNotIn("style=", mx)

    def test_new_css_uses_tokens_only(self):
        import re
        css = (self.STATIC / "style.css").read_text(encoding="utf-8")
        block = css[css.index("(item 28a)"):]
        block = block[:block.index("@media (max-width: 520px) { dialog.mixsheet")]
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", block))


if __name__ == "__main__":
    unittest.main()
