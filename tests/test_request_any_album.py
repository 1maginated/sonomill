r"""Roadmap 40b (21 Dec 2026): request any album in Find.

Find's Albums asks MusicBrainz (albums and EPs, no compilations or live records), leaves out the ones the listener has,
and a request waits for an admin like a song, using the day's "album or top 10" request. Once approved, the worker files
the album's songs as that listener's requests (release_get.request_release), which need no second OK and don't use the
daily song limit, and the album row itself never lands in a playlist.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_per_user_look import NODE, run_node  # noqa: E402
from test_sonoweb import ADMIN, OWNER, USER, USER2, Temp, item  # noqa: E402

from sonoweb import albums, reqqueue  # noqa: E402

RG = "11111111-2222-3333-4444-555555555555"
RG2 = "66666666-7777-8888-9999-000000000000"


def mb_answer(path, params, max_age=None):
    assert path == "release-group"
    ac = [{"name": "Kendrick Lamar", "joinphrase": ""}]
    return {"release-groups": [
        {"id": RG, "title": "good kid, m.A.A.d city", "primary-type": "Album", "first-release-date": "2012-10-22",
         "artist-credit": ac, "score": 100},
        {"id": RG2, "title": "Overly Dedicated", "primary-type": "Album", "secondary-types": ["Mixtape/Street"],
         "artist-credit": ac},
        {"id": "aaaaaaaa-2222-3333-4444-555555555555", "title": "Best Of", "primary-type": "Album",
         "secondary-types": ["Compilation"], "artist-credit": ac},
        {"id": "bbbbbbbb-2222-3333-4444-555555555555", "title": "HUMBLE.", "primary-type": "Single", "artist-credit": ac},
        {"id": "cccccccc-2222-3333-4444-555555555555", "title": "good kid, m.A.A.d city", "primary-type": "Album",
         "artist-credit": ac},                                                  # the same album twice
        {"id": "not-an-id", "title": "x", "primary-type": "Album"}]}


ALBUM = {"source": "mb", "ext_id": RG, "artist": "Kendrick Lamar", "title": "good kid, m.A.A.d city"}


class Search(unittest.TestCase):
    def test_albums_and_eps_only_once_each(self):
        rows = albums.search("kendrick good kid", mb=mb_answer)
        self.assertEqual([r["ext_id"] for r in rows], [RG])
        self.assertEqual(rows[0]["year"], "2012")
        self.assertEqual(albums.search("  ", mb=mb_answer), [])

    def test_no_answer_is_not_no_albums(self):
        for bad in ({"_error": "HTTPError"}, None):
            with self.assertRaises(albums.NoAnswer):
                albums.search("kendrick", mb=lambda *a, **k: bad)

    def test_already_here(self):
        rows = albums.search("kendrick", mb=mb_answer)
        get, here = albums.fold_here(rows, [("Kendrick Lamar", "good kid, m.A.A.d city (Deluxe Edition)")])
        self.assertEqual((get, [r["ext_id"] for r in here]), ([], [RG]))
        get, here = albums.fold_here(rows, [("Someone Else", "good kid, m.A.A.d city")])
        self.assertEqual(len(get), 1)


class AlbumRequests(Temp):
    def test_listener_waits_and_uses_the_day(self):
        ok, r = reqqueue.submit_album(USER, ALBUM)
        self.assertTrue(ok, r)
        self.assertEqual(r["state"], "waiting")
        ok, r = reqqueue.submit_album(USER, dict(ALBUM, ext_id=RG2))
        self.assertFalse(ok)
        self.assertIn("album or top 10", r["message"])
        con = reqqueue.connect()
        try:
            row = con.execute("select * from requests where key = ?", ("mb:" + RG,)).fetchone()
            self.assertEqual((row["source"], row["ext_id"]), ("mb", RG))
        finally:
            con.close()

    def test_admin_skips_the_wait(self):
        self.assertEqual(reqqueue.submit_album(OWNER, ALBUM)[1]["state"], "queued")

    def test_switch_and_bad_ids(self):
        self.assertFalse(reqqueue.submit_album(USER, dict(ALBUM, ext_id="../etc"))[0])
        self.set_cfg(requests={"enabled": False})
        self.assertFalse(reqqueue.submit_album(USER, ALBUM)[0])

    def test_approved_album_becomes_song_requests(self):
        rid = reqqueue.submit_album(USER, ALBUM)[1]["id"]
        self.set_cfg(requests={"per_day": 1})                       # a used-up song limit doesn't stop the album's songs
        self.assertTrue(reqqueue.submit(USER, item("u0000000000"))[0])
        self.assertTrue(reqqueue.decide(ADMIN, rid, True)[0])
        calls = []

        def release(rg, submit=None, user=None, log=print, only=None):
            calls.append((rg, user["uid"]))
            n = sum(1 for i in range(3) if submit(user, item("t000000000%d" % i, title="Song %d" % i))[0])
            return {"ok": True, "tracks": 3, "requested": n, "missed": [], "msg": "All 3 songs requested."}

        orig = reqqueue.EXPANDERS["mb"]
        reqqueue.EXPANDERS["mb"] = lambda row, wants, log=print: orig(row, wants, request_release=release, log=log)
        try:
            con = reqqueue.connect()
            try:
                con.execute("update requests set state = 'denied' where key = 'yt:u0000000000'")  # out of the way
                con.commit()
                self.assertEqual(reqqueue.work_one(con=con, downloaders={}, publisher=lambda *a, **k: None), "ready")
                self.assertEqual(calls, [(RG, "u7")])
                album = con.execute("select * from requests where id = ?", (rid,)).fetchone()
                self.assertEqual(album["state"], "ready")
                songs = con.execute("select r.state, w.kind, w.uid from requests r join wants w on w.request_id = r.id "
                                    "where r.source = 'yt' and r.ext_id like 't%'").fetchall()
                self.assertEqual(sorted(tuple(s) for s in songs), [("queued", "album", "u7")] * 3)
                self.assertEqual(reqqueue.deliver_late(con=con, publisher=lambda *a, **k: None), 0)   # no playlist line
            finally:
                con.close()
        finally:
            reqqueue.EXPANDERS["mb"] = orig

    def test_musicbrainz_down_tries_again_later(self):
        rid = reqqueue.submit_album(OWNER, ALBUM)[1]["id"]
        orig = reqqueue.EXPANDERS["mb"]
        reqqueue.EXPANDERS["mb"] = lambda row, wants, log=print: (None, "MusicBrainz didn't answer.")
        try:
            con = reqqueue.connect()
            try:
                self.assertEqual(reqqueue.work_one(con=con, downloaders={}, publisher=lambda *a, **k: None), "busy")
                self.assertEqual(con.execute("select state from requests where id = ?", (rid,)).fetchone()[0], "queued")
            finally:
                con.close()
        finally:
            reqqueue.EXPANDERS["mb"] = orig

    def test_two_listeners_one_album(self):
        reqqueue.submit_album(USER, ALBUM)
        reqqueue.submit_album(USER2, ALBUM)
        con = reqqueue.connect()
        try:
            self.assertEqual(con.execute("select count(*) from requests where source = 'mb'").fetchone()[0], 1)
            self.assertEqual(con.execute("select count(*) from wants w join requests r on r.id = w.request_id "
                                         "where r.source = 'mb'").fetchone()[0], 2)
        finally:
            con.close()


class Page(unittest.TestCase):
    def test_find_has_albums(self):
        root = Path(__file__).resolve().parents[1]
        app = (root / "sonoweb" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("/api/search/albums", app)
        self.assertIn("/api/request/album", app)
        srv = (root / "sonoweb" / "server.py").read_text(encoding="utf-8")
        self.assertIn('item.get("source") != "mb"', srv)      # an album request names a result this server returned

    @unittest.skipUnless(NODE, "node is not installed")
    def test_find_says_it_gets_albums(self):
        """23 Dec 2026: albums were only a chip after a search, so nobody could tell. The words change only where they can be asked for."""
        app = (Path(__file__).resolve().parents[1] / "sonoweb" / "static" / "app.js").read_text(encoding="utf-8")
        fn = "function findWords() {" + app.split("function findWords() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        got = run_node("""const els = {}, $ = (k) => els[k] = els[k] || { setAttribute(n, v) { this[n] = v; } };
let ME; const out = [];
""" + fn + """for (const [enabled, albums, listener] of [[true, true, true], [true, false, true], [false, true, true], [true, true, false]]) {
  ME = { requests: { enabled, albums }, user: { listener } }; findWords();
  out.push([els["#findTitle"].textContent, els["#findPill span"].textContent, els["#q"].placeholder, els["#q"]["aria-label"]]);
}
console.log(JSON.stringify(out));""")
        self.assertEqual(got[0], ["Find a song or album", "Request a song or album", "Songs, artists or albums", "Search songs, artists or albums"])
        html = (Path(__file__).resolve().parents[1] / "sonoweb" / "static" / "index.html").read_text(encoding="utf-8")
        for words in got[1:]:
            self.assertEqual(words, ["Find a song", "Search or request a song", "Songs or artists", "Search songs or artists"])
        for w in got[1]:
            self.assertIn(w, html)                          # what the page says before it knows
        self.assertIn("\n  findWords();\n", app)


if __name__ == "__main__":
    unittest.main()
