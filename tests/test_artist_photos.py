r"""Photos of artists on the listener page (roadmap 79, 1 Jan 2027): sonoweb/photos.py, and every place that shows an artist.

No network: Deezer, the picture hosts, YouTube's oEmbed answer and yt-dlp are replaced. Covered: two artists with one name, Deezer's grey
figure, a label's channel, a channel's letter picture, services that don't answer, what goes on the next night, a picture from Navidrome,
the switch, and the ids that Library, Home and the look back give to the page.
    python -m unittest tests.test_artist_photos -v
"""
import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sonopaths
from sonomill.fetch import ytwait
from sonoweb import deezer, photos, settings as S
from tests import test_shelf, test_sonoweb

ROOT = Path(__file__).resolve().parent.parent
PIC = "https://cdn-images.dzcdn.net/images/artist/%s/500x500-000000-80-0-0.jpg"
DAY = 86400


def jpeg(color=(200, 40, 40), size=(600, 500), kind="JPEG", flat=False):
    from PIL import Image
    im = Image.new("RGB", size, color)
    if not flat:                                            # a picture has more than one colour
        for x in range(0, size[0], 2):
            im.paste((x % 256, (x * 7) % 256, (x * 3) % 256), (x, 0, x + 2, size[1]))
    out = io.BytesIO()
    im.save(out, kind)
    return out.getvalue()


def artist(name, *titles, vids=()):
    from sonoweb import radar
    return {"key": photos.key_of(name), "name": name, "heard": list(titles)[:3], "titles": {radar.base(t) for t in titles}, "vids": list(vids)}


class Catalogue:
    """Deezer: {id: (name, [titles], picture)}."""

    def __init__(self, people):
        self.people, self.asked, self.down = people, [], False

    def __call__(self, path, **q):
        self.asked.append((path, q.get("q")))
        if self.down:
            raise deezer.NoAnswer("away")
        if path == "search/track":
            return {"data": [{"id": 1, "title": t, "artist": {"id": i, "name": n}} for i, (n, ts, _p) in self.people.items()
                             for t in ts if '"%s"' % n.lower() in q["q"].lower() and '"%s"' % t.lower() in q["q"].lower()]}
        if path == "search/artist":
            return {"data": [{"id": i, "name": n} for i, (n, _t, _p) in self.people.items() if n.lower() == q["q"].lower()]}
        i = int(path.split("/")[1])
        name, titles, pic = self.people[i]
        return {"data": [{"id": 5, "title": t} for t in titles]} if path.endswith("/top") else {"id": i, "name": name, "picture_big": pic}


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.t, self.cfg, self.got, self.said = Path(t.name), {"artist_photos": True}, [], []
        self.pictures = {}
        for p in (mock.patch.object(sonopaths, "DIGEST", self.t), mock.patch.object(S, "dash", lambda *_: self.cfg),
                  mock.patch.object(photos, "_download", self.download), mock.patch.object(photos, "_sleep", lambda s: None),
                  mock.patch.object(ytwait, "FILE", self.t / "wait.json"),
                  mock.patch.object(photos, "_channel", lambda vid: self.fail("YouTube was asked about " + vid))):
            p.start(); self.addCleanup(p.stop)

    def download(self, url):
        self.got.append(url)
        return self.pictures.get(url) or jpeg()

    def run_it(self, artists, dz, own=(), now=1000 * DAY, **k):
        self.said = []
        return photos.run(dz=dz, lib=(artists, list(own)), now=now, log=self.said.append, **k)

    def index(self):
        return json.loads((self.t / "artist-photos" / "index.json").read_text(encoding="utf-8"))


class Who(Base):
    def test_the_artist_whose_song_it_is_not_the_famous_one(self):
        dz = Catalogue({1: ("Light", ["Stadium Hit"], PIC % "famous"), 2: ("LIGHT", ["Bedroom Song"], PIC % "small")})
        self.run_it([artist("light", "Bedroom Song (slowed)")], dz)
        self.assertEqual(self.got, [PIC % "small"])
        cid = photos.cover("Light")
        self.assertRegex(cid, photos.PIC)
        self.assertEqual(photos.picture(cid)[:2], b"\xff\xd8")

    def test_a_name_alone_is_not_enough(self):
        self.run_it([artist("light", "Nobody Has This")], Catalogue({1: ("Light", ["Stadium Hit"], PIC % "famous")}))
        self.assertEqual(self.got, [])
        self.assertIsNone(photos.cover("light"))

    def test_deezers_grey_figure_is_no_photo(self):
        self.run_it([artist("Juno", "Eclair")], Catalogue({1: ("Juno", ["Eclair"], "https://cdn-images.dzcdn.net/images/artist//500x500-000000-80-0-0.jpg")}))
        self.assertEqual(self.got, [])
        self.assertIsNone(photos.cover("Juno"))

    def test_names_of_every_script_are_told_apart(self):
        self.run_it([artist("\u7c73\u6d25\u7384\u5e2b", "Lemon"), artist("\u30e8\u30eb\u30b7\u30ab", "Hitchcock")],
                    Catalogue({1: ("\u7c73\u6d25\u7384\u5e2b", ["Lemon"], PIC % "a")}))
        self.assertTrue(photos.cover("\u7c73\u6d25\u7384\u5e2b"))
        self.assertIsNone(photos.cover("\u30e8\u30eb\u30b7\u30ab"))


class YouTube(Base):
    CH = "https://www.youtube.com/channel/UC" + "a" * 22

    def go(self, channels, face="https://yt3.googleusercontent.com/x=s512", vids=("v" * 11, "w" * 11)):
        self.faces = []
        with mock.patch.object(photos, "_channel", lambda v: channels[v]), \
                mock.patch.object(photos, "_face", lambda u: self.faces.append(u) or face):
            self.run_it([artist("Nova Kid", "Undertow", vids=vids)], Catalogue({}))

    def test_the_artists_own_channel(self):
        for name in ("Nova Kid", "nova kid - Topic", "NovaKidVEVO", "Nova Kid Official"):
            self.go({"v" * 11: (name, self.CH)}, vids=("v" * 11,))
            self.assertEqual(self.faces, [self.CH], name)
            self.assertTrue(photos.cover("Nova Kid"), name)
            photos._save({"artists": {}, "own": []})

    def test_a_labels_channel_is_passed_over(self):
        self.go({"v" * 11: ("Trap Nation", self.CH), "w" * 11: ("Nova Kid", "https://www.youtube.com/@novakid")})
        self.assertEqual(self.faces, ["https://www.youtube.com/@novakid"])
        self.go({"v" * 11: ("Trap Nation", self.CH), "w" * 11: ("Nova Kid Lyrics", self.CH)})
        self.assertEqual(self.faces, [])

    def test_only_a_channels_address_is_opened(self):
        for url in ("https://evil.example/channel/UC" + "a" * 22, "http://www.youtube.com/@x", "https://www.youtube.com/watch?v=x", "--exec=x", ""):
            self.go({"v" * 11: ("Nova Kid", url)}, vids=("v" * 11,))
            self.assertEqual(self.faces, [], url)

    def test_the_letter_of_a_channel_without_a_picture(self):
        self.pictures["https://yt3.googleusercontent.com/x=s512"] = jpeg(flat=True)
        self.go({"v" * 11: ("Nova Kid", self.CH)}, vids=("v" * 11,))
        self.assertIsNone(photos.cover("Nova Kid"))

    def test_what_yt_dlp_says(self):
        def face(out, err=""):
            with mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout=out, stderr=err)) as r:
                got = photos._face(self.CH)
            self.assertEqual(r.call_args[0][0][-1], self.CH)
            return got
        thumbs = [{"url": "https://yt3.googleusercontent.com/b=s0", "id": "banner_uncropped"}, {"url": "https://yt3.googleusercontent.com/a=s0", "id": "avatar_uncropped"}]
        self.assertEqual(face(json.dumps({"thumbnails": thumbs})), "https://yt3.googleusercontent.com/a=s512")
        self.assertEqual(face(json.dumps({"id": "x"})), "")
        self.assertEqual(face("", "ERROR: This channel does not exist."), "")
        for err in ("ERROR: Sign in to confirm you\u2019re not a bot", "HTTP Error 429: Too Many Requests"):
            with self.assertRaises(photos.Down):
                face("", err)

    def test_when_youtube_stops_answering_it_is_left_alone_until_tomorrow(self):
        asked, people = [], [artist("A%d" % i, "S", vids=["%011d" % i]) for i in range(4)]

        def channel(vid):
            asked.append(vid)
            raise TimeoutError("slow")
        dz = Catalogue({})
        with mock.patch.object(photos, "_channel", channel):
            self.run_it(people, dz)
            self.assertEqual(len(asked), 1)
            before = len(dz.asked)
            self.run_it(people, dz, now=1001 * DAY)
        self.assertEqual(len(dz.asked), before)                         # Deezer has said it doesn't know them
        self.assertEqual(len(asked), 2)
        with mock.patch.object(photos, "_channel", lambda v: ("", "")):
            self.run_it(people, dz, now=1002 * DAY)
            self.run_it(people, dz, now=1003 * DAY)
        self.assertFalse(any("half" in v for v in self.index()["artists"].values()))

    def test_not_while_downloads_wait_for_youtube(self):
        ytwait.note("Sign in to confirm you're not a bot", False)
        self.run_it([artist("Nova Kid", "Undertow", vids=["v" * 11])], Catalogue({}))      # _channel fails the test when it is asked


class Pictures(Base):
    def test_only_the_services_own_hosts(self):
        for url in (PIC % "a", "https://yt3.ggpht.com/a", "https://yt3.googleusercontent.com/a=s512"):
            self.assertTrue(photos.allowed(url), url)
        for url in ("http://cdn-images.dzcdn.net/a", "https://dzcdn.net.evil.example/a", "https://evil.example/.dzcdn.net", "https://x@cdn-images.dzcdn.net/a",
                    "https://cdn-images.dzcdn.net:8443/a", "https://cdn-images.dzcdn.net:x/a", "file:///etc/passwd", "", None):
            self.assertFalse(photos.allowed(url), url)

    def test_square_small_and_clean(self):
        from PIL import Image
        im = Image.open(io.BytesIO(photos.small(jpeg(size=(1200, 900)))))
        self.assertEqual((im.size, im.format), ((500, 500), "JPEG"))
        self.assertEqual(Image.open(io.BytesIO(photos.small(jpeg(size=(300, 400), kind="PNG")))).size, (300, 300))
        for bad in (b"", b"<html>", jpeg()[:400], jpeg(size=(40, 40)), jpeg(kind="GIF")):
            self.assertIsNone(photos.small(bad))


class Night(Base):
    DZ = {1: ("Nova", ["Undertow"], PIC % "n"), 2: ("Juno", ["Eclair"], PIC % "j")}
    BOTH = [artist("Nova", "Undertow"), artist("Juno", "Eclair")]

    def test_what_is_known_is_not_asked_again_for_a_while(self):
        dz = Catalogue(dict(self.DZ))
        both = self.BOTH + [artist("Nobody", "Hum")]
        self.run_it(both, dz)
        first = photos.cover("Nova")
        n = len(dz.asked)
        self.run_it(both, dz, now=1001 * DAY)
        self.assertEqual(len(dz.asked), n)
        self.run_it(both, dz, now=1031 * DAY)                                          # only the one nobody knew
        self.assertTrue(all("Nobody" in q for _p, q in dz.asked[n:]) and len(dz.asked) > n)
        self.pictures[PIC % "n"] = jpeg(size=(900, 900))
        self.run_it(both, dz, now=1121 * DAY)
        self.assertNotEqual(photos.cover("Nova"), first)                                # a new photo has a new address
        self.assertIsNone(photos.picture(first))                                        # and the old file is gone
        dz.people.pop(2)
        self.run_it(both, dz, now=1300 * DAY)
        self.assertTrue(photos.picture(photos.cover("Juno")))                           # one that Deezer lost stays

    def test_a_service_that_is_away_says_nothing_about_anyone(self):
        dz = Catalogue(dict(self.DZ))
        dz.down = True
        self.run_it(self.BOTH, dz)
        self.assertEqual(self.index()["artists"], {})
        dz.down = False
        self.run_it(self.BOTH, dz)
        self.assertEqual(len(self.index()["artists"]), 2)
        with mock.patch.object(photos, "_download", side_effect=OSError("away")):
            self.run_it(self.BOTH, dz, now=1121 * DAY)
        self.assertTrue(photos.cover("Nova"))

    def test_the_time_of_a_night(self):
        clock = [0.0]

        def slow(path, **q):
            clock[0] += 1
            return cat(path, **q)
        cat = Catalogue({i: ("A%d" % i, ["S"], PIC % i) for i in range(1, 30)})
        with mock.patch.object(photos, "_clock", lambda: clock[0]), mock.patch("sonoweb.radar._clock", lambda: clock[0]):
            self.run_it([artist("A%d" % i, "S") for i in range(1, 30)], slow, budget=20)
            self.assertTrue(photos.cover("A1"))
            self.assertIsNone(photos.cover("A29"))
            self.assertIn("left for the next nights", self.said[-1])
            for _ in range(5):
                self.run_it([artist("A%d" % i, "S") for i in range(1, 30)], slow, budget=20)
            self.assertTrue(photos.cover("A29"))

    def test_an_artist_who_left_the_library_takes_the_photo_along(self):
        self.run_it(self.BOTH, Catalogue(dict(self.DZ)))
        gone = photos.cover("Juno")
        self.run_it(self.BOTH[:1], Catalogue(dict(self.DZ)))
        self.assertIsNone(photos.cover("Juno"))
        self.assertIsNone(photos.picture(gone))
        self.run_it([], Catalogue({}))                                                  # a library that couldn't be read empties nothing
        self.assertTrue(photos.cover("Nova"))

    def test_switched_off(self):
        self.run_it(self.BOTH, Catalogue(dict(self.DZ)), own=["id1"])
        self.cfg["artist_photos"] = False
        self.assertIsNone(photos.cover("Nova", "id1"))
        dz = Catalogue(dict(self.DZ))
        self.run_it(self.BOTH, dz)
        self.assertEqual((dz.asked, list((self.t / "artist-photos").iterdir())), ([], []))
        self.assertIs(S.DASH_DEFAULTS["artist_photos"], True)
        self.assertIn("artist_photos", S.EDITABLE["listener_dashboard"])

    def test_a_dry_run_keeps_nothing(self):
        self.run_it(self.BOTH, Catalogue(dict(self.DZ)), dry=True)
        self.assertIn("  Nova: deezer", self.said)
        self.assertFalse((self.t / "artist-photos").exists())

    def test_it_runs_at_night_on_every_kind_of_install(self):
        jobs = json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
        steps = [s["name"] for j in jobs if j["name"] == "nightly-digest" for s in j["steps"]]
        self.assertEqual(steps.index("photos"), steps.index("radar") + 1)
        self.assertIn("\\sonoweb\\photos.py", (ROOT / "run-digest.ps1").read_text(encoding="utf-8"))


class Library(Base):
    def db(self, art=True):
        con = sqlite3.connect(":memory:"); self.addCleanup(con.close)
        con.executescript("create table artist (id text, name text); create table media_file (id text, path text, title text, missing int);"
                          "create table media_file_artists (media_file_id text, artist_id text, role text);"
                          "create table annotation (item_id text, item_type text, play_count int);")
        con.executemany("insert into artist values (?, ?)", [("a1", "Nova"), ("a2", "Juno"), ("a3", "[Unknown Artist]"), ("a4", "Producer")])
        con.executemany("insert into media_file values (?, ?, ?, ?)", [("m1", "x/aaaaaaaaaaa.mp3", "Undertow", 0), ("m2", "x/bbbbbbbbbbb.mp3", "Zebra", 0),
                                                                       ("m3", "u2/aaaaaaaaaaa.mp3", "Undertow", 0), ("m4", "x/ccccccccccc.mp3", "Eclair", 0), ("m5", "x/ddddddddddd.mp3", "Gone", 1)])
        con.executemany("insert into media_file_artists values (?, ?, ?)", [("m1", "a1", "artist"), ("m2", "a1", "artist"), ("m3", "a1", "artist"), ("m4", "a2", "artist"),
                                                                            ("m4", "a3", "artist"), ("m4", "a4", "producer"), ("m5", "a2", "artist")])
        con.executemany("insert into annotation values (?, 'media_file', ?)", [("m1", 1), ("m3", 4), ("m2", 2), ("m4", 30)])
        if art:
            con.executescript("create table item_artwork (item_kind text, item_id text, image_type text, hash text, source text);"
                              "insert into item_artwork values ('ar', 'a1', 'primary', 'h', 'upload'), ('ar', 'a2', 'primary', 'h', 'external:deezer'),"
                              "('ar', 'a4', 'primary', '', ''), ('al', 'x1', 'primary', 'h', 'folder');")
        return con

    def test_who_is_in_it(self):
        people, own = photos.library(self.db())
        self.assertEqual([a["name"] for a in people], ["Juno", "Nova"])                 # most played first, and only who made a song that is there
        self.assertEqual((people[1]["heard"], people[1]["vids"]), (["Undertow", "Zebra"], ["a" * 11, "b" * 11]))      # plays of both libraries together
        self.assertEqual(own, ["a1"])                                                   # a picture Navidrome found by the name alone isn't one's own
        self.assertEqual(photos.library(self.db(art=False))[1], [])


class Shown(test_shelf.Base):
    """The same picture of an artist wherever the page shows one."""

    def setUp(self):
        super().setUp()
        self.pics = {"Nova": "ph-" + "1" * 12 + "-" + "2" * 12}
        p = mock.patch.object(photos, "cover", lambda name, aid=None: self.pics.get(name)); p.start(); self.addCleanup(p.stop)

    def test_library_and_the_artists_page(self):
        from sonoweb import shelf
        rows = {a["name"]: a["cover"] for a in shelf.rows(self.ME, "artists", "name", 0, test_shelf.Refused)["artists"]}
        self.assertEqual(rows, {"Nova": self.pics["Nova"], "Juno": "mf-s2_1", "Guest": "mf-s4_1"})
        d = shelf.artist(self.ME, "ar-Nova", test_shelf.Refused)
        self.assertEqual(d["cover"], self.pics["Nova"])
        self.assertTrue(all(s["cover"].startswith("mf-") for s in d["songs"]))          # songs and albums keep their covers
        self.assertEqual(d["albums"][0]["cover"], "mf-s4_1")

    def test_home(self):
        from sonoweb import homerows, shelf
        k = mock.Mock(shelf=shelf.shelf_of(self.ME, test_shelf.Refused))
        self.assertEqual(homerows._place(k, "artist", "ar-Nova")["cover"], self.pics["Nova"])
        self.assertEqual(homerows._place(k, "artist", "ar-Juno")["cover"], "mf-s2_1")
        self.assertEqual(homerows._place(k, "album", "al1")["cover"], "mf-s4_1")
        st = homerows._shown(k, "stations", [["ar-Nova", "ar-Juno"]])[0]
        self.assertEqual([a["cover"] for a in st["artists"]], [self.pics["Nova"], "mf-s2_1"])


class Address(Base):
    def test_whose_picture_comes_first(self):
        photos._save({"artists": {"nova": {"at": 1, "from": "deezer", "pic": "ph-" + "a" * 12 + "-" + "b" * 12}}, "own": ["id1"]})
        self.assertEqual(photos.cover("Nova", "id1"), "ar-id1")                         # the one somebody put in Navidrome
        self.assertEqual(photos.cover("NOVA", "id2"), "ph-" + "a" * 12 + "-" + "b" * 12)
        self.assertIsNone(photos.cover("Juno", "id3"))
        for bad in ("ph-../../secret", "ph-", "index", "ph-" + "a" * 12 + "-" + "c" * 12, "ph-" + "a" * 12 + "-" + "b" * 12):
            self.assertIsNone(photos.picture(bad))
        (self.t / "artist-photos" / "index.json").write_text("{", encoding="utf-8")
        self.assertIsNone(photos.cover("Nova", "id1"))


class Served(test_sonoweb.ServerTest):
    def test_only_for_somebody_who_is_signed_in(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(sonopaths, "DIGEST", Path(t)):
            cid = photos._keep("nova", jpeg())
            photos._save({"artists": {"nova": {"at": 1, "from": "deezer", "pic": cid}}, "own": []})
            self.assertEqual(self.call("GET", "/api/cover/" + cid)[0], 401)
            ck, _ = self.login()
            self.assertEqual(self.call("GET", "/api/cover/" + cid, cookie=ck)[:2], (200, jpeg()))
            self.assertEqual(self.call("GET", "/api/cover/" + cid[:-1] + "x", cookie=ck)[0], 404)


class LookBack(unittest.TestCase):
    def test_the_artist_is_in_front_on_their_card(self):
        from sonoweb import lookbackweb as W
        L = mock.Mock(ALL="all")
        L.periods.return_value = [{"id": "2026"}]
        L.look.return_value = {"top_artists": [{"artist": "Nova"}]}
        with mock.patch.object(W, "kinds", lambda uid: ["year"]), mock.patch.object(W, "plays", mock.MagicMock()), mock.patch.object(W, "_mod", lambda: L), \
                mock.patch.object(W, "tells", lambda kind: True), mock.patch.object(photos, "cover", lambda name, aid=None: {"Nova": "ph-1"}.get(name)):
            L.story.return_value = {"artist_covers": ["a", "b", "c", "d", "e"]}
            self.assertEqual(W.view("u1", "2026")["story"]["artist_covers"], ["ph-1", "a", "b", "c", "d"])
            L.look.return_value = {"top_artists": [{"artist": "Juno"}]}
            L.story.return_value = {"artist_covers": ["a"]}
            self.assertEqual(W.view("u1", "2026")["story"]["artist_covers"], ["a"])
            L.story.return_value = None
            self.assertIsNone(W.view("u1", "2026")["story"])


if __name__ == "__main__":
    unittest.main()
