r"""29 Dec 2026: an album in Find shows its songs, and a listener can ask for only some of them.

The chosen songs go through the same approval and use the same one album request a day; the worker files only those, each
person's own choice; On the way shows the album as one row whose songs say how far each one is; the admin sees the choice.
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_per_user_look import NODE, run_node  # noqa: E402
from test_sonoweb import ADMIN, OWNER, USER, USER2, ServerTest, Temp  # noqa: E402

from sonomill.ops import follow, playlist_sync, release_get  # noqa: E402
from sonoweb import albums, catalog, ndclient, reqqueue  # noqa: E402

RG = "11111111-2222-3333-4444-555555555555"
ALBUM = {"source": "mb", "ext_id": RG, "artist": "Camie", "title": "Industry Standard"}
TRACKS = [{"id": "rec-%s" % n, "title": t, "artist": a, "duration": d} for n, t, a, d in (
    ("a", "Payroll", "Camie", 180), ("b", "Ladder", "Camie", 200), ("c", "Out of Office", "Camie feat. Imogen Heap", 220),
    ("d", "Severance", "Camie", 240))]
QUIET = lambda *a, **k: None  # noqa: E731


def mb(path, params, max_age=None):
    if path == "release-group":
        return {"release-groups": [{"id": RG, "title": ALBUM["title"], "primary-type": "Album", "first-release-date": "2026",
                                    "artist-credit": [{"name": "Camie"}]}]}
    return {"releases": [{"status": "Official", "date": "2026", "artist-credit": [{"name": "Camie"}], "media": [{"tracks": [
        {"title": t["title"], "length": t["duration"] * 1000, "recording": {"id": t["id"]}, "artist-credit": [{"name": t["artist"]}]}
        for t in TRACKS]}]}]}


def ytm(q, n):
    """YouTube Music has every song but Severance."""
    for i, t in enumerate(TRACKS[:3]):
        if t["title"].lower() in q.lower():
            return [{"source": "ytm", "ext_id": "vid%08d" % i, "title": t["title"], "artist": "Camie", "duration": t["duration"], "url": ""}]
    return []


class Base(Temp):
    def setUp(self):
        super().setUp()
        expand = reqqueue.expand_album

        def real(row, wants, log=print):             # the real worker step and song matching, with a made-up MusicBrainz and YouTube
            return expand(row, wants, log=QUIET, release_tracks=lambda rg: release_get.release_tracks(rg, mb),
                          request_release=lambda rg, **k: release_get.request_release(rg, mb, ytm, **k))
        p = mock.patch.dict(reqqueue.EXPANDERS, {"mb": real})
        p.start()
        self.addCleanup(p.stop)

    def ask(self, user, ids=None, **kw):
        return reqqueue.submit_album(user, ALBUM, songs=ids, tracks=TRACKS, **kw)

    def work(self, n=1):
        def dl(req, owner, log=print):
            f = self.lib / "_store" / (req["ext_id"] + ".mp3")
            f.write_bytes(b"x")
            return True, str(f), ""
        return [reqqueue.work_one(downloaders={"yt": dl}, publisher=QUIET, log=QUIET) for _ in range(n)]

    def songs(self, user):
        row = next(r for r in reqqueue.mine(user) if r["kind"] == "albumreq")
        return row, {s["title"]: s["state"] for s in reqqueue.album_view(user, row["id"])["songs"]}


class Choosing(Base):
    def test_only_the_chosen_songs_are_got(self):
        ok, r = self.ask(USER, ["rec-a", "rec-c"])
        self.assertTrue(ok)
        self.assertEqual(r["message"], "2 songs requested. An admin needs to OK them first.")
        row, songs = self.songs(USER)
        self.assertEqual((row["state"], row["note"]), ("waiting", "2 of 4 songs"))
        self.assertEqual(songs, {"Payroll": "waiting", "Out of Office": "waiting"})
        self.assertTrue(reqqueue.decide(ADMIN, r["id"], True)[0])
        self.assertEqual(self.work(2), ["ready", "ready"])            # the album's step, then its first song
        row, songs = self.songs(USER)
        self.assertEqual((row["state"], row["note"]), ("queued", "1 of 2 songs ready"))
        self.assertEqual(songs, {"Payroll": "ready", "Out of Office": "queued"})
        self.assertEqual(len(reqqueue.mine(USER)), 1)                 # its songs are inside it, not rows of their own
        self.assertEqual(self.work(2), ["ready", "idle"])
        row, _ = self.songs(USER)
        self.assertEqual((row["state"], row["note"], row["reason"]), ("ready", "2 songs", ""))
        self.assertEqual({r["title"] for r in reqqueue.all_requests() if r["source"] == "yt"}, {"Payroll", "Out of Office"})

    def test_whole_album_and_a_song_nobody_has(self):
        self.ask(OWNER)
        self.assertEqual(self.songs(OWNER)[0]["note"], "whole album, 4 songs")
        self.work(4)
        row, songs = self.songs(OWNER)
        self.assertEqual((row["state"], row["note"]), ("ready", "3 songs, 1 not found"))
        self.assertEqual(songs["Severance"], "missing")

    def test_every_song_ticked_is_the_whole_album(self):
        self.assertEqual(self.ask(OWNER, [t["id"] for t in TRACKS])[1]["message"].split(".")[0], "Album requested")
        con = reqqueue.connect()
        self.addCleanup(con.close)
        self.assertEqual(reqqueue._picks(con, 1), set())

    def test_the_download_is_told_which_album_a_song_was_asked_for_from(self):
        """30 Dec 2026, the owner's server: two songs of one album came with their own names as the album."""
        told = {}

        def dl(req, owner, log=print):
            told[req["title"]] = req["album"]
            return False, "", "not today"
        self.ask(OWNER, ["rec-b", "rec-c"])
        reqqueue.submit(OWNER, {"source": "ytm", "ext_id": "aloneabcdef", "artist": "Nova", "title": "Alone", "duration": 200})
        for _ in range(4):
            reqqueue.work_one(downloaders={"yt": dl}, publisher=QUIET, log=QUIET)
        name = {"title": "Industry Standard", "artist": "Camie"}
        self.assertEqual(told, {"Ladder": dict(name, track=2), "Out of Office": dict(name, track=3), "Alone": None})

    def test_songs_not_on_the_album_are_refused(self):
        for ids in ([], ["rec-z"]):
            ok, r = self.ask(OWNER, ids)
            self.assertEqual((ok, r["message"]), (False, "Choose at least one song."))
        self.assertEqual(reqqueue.all_requests(), [])

    def test_one_album_request_a_day_but_adding_to_a_waiting_one_is_free(self):
        self.assertTrue(self.ask(USER, ["rec-a"])[0])
        self.assertTrue(self.ask(USER, ["rec-b"])[0])                 # still waiting: joins it
        self.assertEqual(self.songs(USER)[1], {"Payroll": "waiting", "Ladder": "waiting"})
        ok, r = reqqueue.submit_album(USER, dict(ALBUM, ext_id=RG.replace("1", "2")))
        self.assertFalse(ok)
        self.assertIn("album or top 10", r["message"])
        self.assertTrue(self.ask(USER)[0])                            # all of it, after all
        self.assertEqual(self.songs(USER)[0]["note"], "whole album, 4 songs")

    def test_more_songs_later_wait_for_an_admin_again(self):
        self.set_cfg(requests={"bulk_per_day": 5})
        rid = self.ask(USER, ["rec-a"])[1]["id"]
        reqqueue.decide(ADMIN, rid, True)
        ok, r = self.ask(USER)                                        # one song was approved, not the album
        self.assertFalse(ok)
        self.assertIn("Ask again in a few minutes", r["message"])
        self.work(2)
        self.assertEqual(self.ask(USER, ["rec-b"])[1]["state"], "waiting")
        self.assertEqual(self.songs(USER)[1], {"Payroll": "ready", "Ladder": "waiting"})
        reqqueue.decide(ADMIN, rid, True)
        self.work(2)
        self.assertEqual(self.songs(USER)[1], {"Payroll": "ready", "Ladder": "ready"})

    def test_a_denied_album_can_be_asked_for_in_part(self):
        self.set_cfg(requests={"bulk_per_day": 5})
        rid = self.ask(USER)[1]["id"]
        reqqueue.decide(ADMIN, rid, False)
        self.assertEqual(self.songs(USER)[0]["state"], "denied")
        self.ask(USER, ["rec-b"])
        self.assertEqual(self.songs(USER)[1], {"Ladder": "waiting"})

    def test_nothing_is_lost_while_the_worker_reads_the_album(self):
        self.ask(OWNER)
        con = reqqueue.connect()
        self.addCleanup(con.close)
        con.execute("update requests set state = 'downloading'")
        con.commit()
        self.assertFalse(self.ask(ADMIN | {"uid": "u9"})[0])

    def test_two_people_choose_differently(self):
        rid = self.ask(USER, ["rec-a"])[1]["id"]
        self.ask(USER2, ["rec-b", "rec-c"])
        line = next(r for r in reqqueue.all_requests() if r["id"] == rid)["songs"]
        self.assertEqual(line, "lis: 1 of 4 songs: Payroll; lis2: 2 of 4 songs: Ladder, Out of Office")
        reqqueue.decide(ADMIN, rid, True)
        self.work(4)
        self.assertEqual(self.songs(USER)[1], {"Payroll": "ready"})
        self.assertEqual(self.songs(USER2)[1], {"Ladder": "ready", "Out of Office": "ready"})

    def test_somebody_elses_later_ask_leaves_a_finished_album_alone(self):
        rid = self.ask(USER, ["rec-a"])[1]["id"]
        reqqueue.decide(ADMIN, rid, True)
        self.work(2)
        self.ask(USER2)
        self.assertEqual((self.songs(USER)[0]["state"], self.songs(USER2)[0]["state"]), ("ready", "waiting"))
        self.assertEqual(next(r for r in reqqueue.all_requests() if r["id"] == rid)["songs"], "whole album, 4 songs")
        reqqueue.decide(ADMIN, rid, True)
        self.work(4)
        self.assertEqual(self.songs(USER)[1], {"Payroll": "ready"})   # still only what they asked for

    def test_an_album_asked_for_before_this_reads_its_songs_when_opened(self):
        rid = reqqueue.submit_album(USER, ALBUM)[1]["id"]             # Request album pressed without opening it
        self.assertEqual(self.songs_note(USER), "whole album")
        got = reqqueue.album_view(USER, rid, tracks_of=lambda rg: TRACKS)
        self.assertEqual([s["state"] for s in got["songs"]], ["waiting"] * 4)
        self.assertEqual(got["songs"][2]["artist"], "Camie feat. Imogen Heap")
        self.assertEqual(got["songs"][0]["artist"], "")               # the album's own artist isn't said again
        self.assertIsNone(reqqueue.album_view(USER2, rid))            # not theirs

    def songs_note(self, user):
        return reqqueue.mine(user)[0]["note"]


class Lists(unittest.TestCase):
    def test_tracks_and_no_answer(self):
        self.assertEqual(albums.tracks(RG, mb), TRACKS)
        self.assertEqual(albums.tracks(RG, lambda *a, **k: {"releases": []}), [])
        with self.assertRaises(albums.NoAnswer):
            albums.tracks(RG, lambda *a, **k: {"_error": "busy"})

    def test_owned(self):
        have = [{"title": "Payroll (Remastered)", "artist": "Camie", "duration": 184},      # the same song
                {"title": "Ladder", "artist": "Somebody Else", "duration": 200},            # another artist's
                {"title": "Out of Office", "artist": "Camie", "duration": 400},             # another length
                {"title": "Severance Pay", "artist": "Camie", "duration": 240}]             # another title
        self.assertEqual(albums.owned(TRACKS, have), {"rec-a"})
        jp = [{"id": "j", "title": "金子", "artist": "金子飛鳥", "duration": 0}]
        self.assertEqual(albums.owned(jp, [{"title": "金子", "artist": "金子飛鳥", "duration": 100}]), {"j"})

    def test_an_album_here_in_part_says_how_many(self):
        row = dict(ALBUM, year="2026", kind="Album")
        self.assertEqual(albums.fold_here([row], [("Camie", "Industry Standard", 2)]), ([], [dict(row, songs=2)]))


class Server(ServerTest):
    def test_look_then_choose(self):
        have = [{"nd_id": "1", "sid": "x", "title": "Ladder", "artist": "Camie", "duration": 200, "plays": 0, "genres": []}]
        with mock.patch.object(follow, "_mb_default", mb), mock.patch.object(follow, "_mb_soon", mb), \
             mock.patch.object(ndclient, "Subsonic"), mock.patch.object(albums, "server_albums", return_value=[]), \
             mock.patch.object(catalog, "load", return_value=have):
            ck, _ = self.login()
            tok = self.call("GET", "/api/search/albums?q=camie", cookie=ck)[1]["get"][0]["token"]
            st, d, _ = self.call("POST", "/api/request/album", {"token": tok, "songs": ["rec-a"]}, cookie=ck)
            self.assertEqual(st, 400)                                 # its songs weren't looked at yet
            self.assertEqual(self.call("GET", "/api/search/album?token=nope", cookie=ck)[0], 400)
            st, d, _ = self.call("GET", "/api/search/album?token=" + tok, cookie=ck)
            self.assertEqual((st, [s["title"] for s in d["songs"] if s["here"]]), (200, ["Ladder"]))
            self.assertEqual(self.call("POST", "/api/request/album", {"token": tok, "songs": "rec-a"}, cookie=ck)[0], 400)
            st, d, _ = self.call("POST", "/api/request/album", {"token": tok, "songs": ["rec-a", "rec-d"]}, cookie=ck)
            self.assertEqual((st, d["ok"], d["state"]), (200, True, "waiting"))
            st, d, _ = self.call("GET", "/api/search/album?token=" + tok, cookie=ck)
            self.assertEqual([s["state"] for s in d["songs"]], ["waiting", "", "", "waiting"])
            row = self.call("GET", "/api/requests", cookie=ck)[1]["mine"][0]
            self.assertEqual(row["note"], "2 of 4 songs")
            st, d, _ = self.call("GET", "/api/requests/album?id=%d" % row["id"], cookie=ck)
            self.assertEqual((st, len(d["songs"])), (200, 2))
            self.assertEqual(self.call("GET", "/api/requests/album?id=99", cookie=ck)[0], 404)
            self.assertEqual(self.call("GET", "/api/requests/album?id=x", cookie=ck)[0], 400)
            self.assertEqual(self.call("GET", "/api/requests/album?id=1")[0], 401)


class Page(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_rows_escape_and_open(self):
        root = Path(__file__).resolve().parents[1]
        app = (root / "sonoweb" / "static" / "app.js").read_text(encoding="utf-8")
        part = app.split("// album-songs:start", 1)[1].split("// album-songs:end", 1)[0]
        esc = next(x for x in app.splitlines() if x.startswith("const esc ="))
        row = run_node(esc + "\n" + part + """
console.log(JSON.stringify(albumRow('<b>x', 'Camie', '', 'data-rid="1"')));""")
        self.assertIn("&lt;b&gt;x", row)
        self.assertIn('aria-expanded="false" aria-controls="alb1"', row)
        self.assertIn('id="alb1" hidden', row)
        self.assertIn("/api/search/album?token=", part)
        self.assertIn("/api/requests/album?id=", part)


del Base, ServerTest, Temp                           # run where they belong, not again here

if __name__ == "__main__":
    unittest.main()
