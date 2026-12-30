r"""Release Radar (roadmap 82, 25 Dec 2026): new songs by the artists each listener plays, sonoweb/radar.py.
YouTube Music, MusicBrainz, Navidrome's database and the downloads are stand-ins; the request queue and the files are real.
    python -m unittest tests.test_release_radar -v
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sonopaths  # noqa: E402
from sonomill.accounts import library as mirror  # noqa: E402
from sonomill.core import ndread, users  # noqa: E402
from sonomill.fetch import sources  # noqa: E402
from sonomill.listening import taste  # noqa: E402
from sonomill.settings import admin_setup, mixes  # noqa: E402
from sonoweb import catalog, deezer, mydash, radar, reqqueue, settings as S  # noqa: E402
from tests.test_sonoweb import USER, Temp  # noqa: E402

DAY = 86400
QUIET = lambda *a, **k: None  # noqa: E731


def vid(s):
    return (s + "00000000000")[:11]


def song(sid, artist, title, dur=200.0):
    return {"nd_id": "nd-" + sid, "sid": sid, "artist": artist, "title": title, "duration": dur, "genres": [], "plays": 1}


def ago(days, now=None):
    return (date.fromtimestamp(now or time.time()) - timedelta(days=days)).isoformat()


def track(v, title, artist="Nova", secs=200):
    return {"videoId": v, "title": title, "artists": [{"name": artist, "id": "UCnova"}], "duration_seconds": secs, "isAvailable": True}


class FakeYT:
    """YouTube Music as ytmusicapi answers: artist pages, albums, one song's publish day, and who made a song."""

    def __init__(self):
        self.made, self.pages, self.albums, self.days, self.found, self.calls = {}, {}, {}, {}, [], []

    def get_watch_playlist(self, videoId, limit):
        self.calls.append(("watch", videoId))
        return {"tracks": [{"videoId": videoId, "artists": self.made[videoId]}]} if videoId in self.made else {"tracks": []}

    def get_artist(self, cid):
        self.calls.append(("artist", cid))
        return self.pages[cid]

    def get_album(self, rid):
        self.calls.append(("album", rid))
        return self.albums[rid]

    def get_song(self, v):
        d = self.days.get(v)
        return {"microformat": {"microformatDataRenderer": {"publishDate": d + "T00:00:00-07:00"}}} if d else {}

    def search(self, q, filter, limit):
        self.calls.append(("search", q))
        return self.found

    def release(self, cid, rid, title, days_ago, tracks, kind="singles", year=None):
        day = ago(days_ago)
        page = self.pages.setdefault(cid, {"songs": {"results": []}, "singles": {"results": []}, "albums": {"results": []}})
        page[kind]["results"].insert(0, {"browseId": rid, "title": title, "year": year or day[:4]})
        self.albums[rid] = {"title": title, "type": "Single", "year": year or day[:4], "tracks": tracks}
        for t in tracks:
            self.days[t["videoId"]] = day


def nobody_mb(path, params, max_age=None):
    return {"artists": [], "release-groups": [], "release-group-count": 0}


def nobody_dz(path, **q):
    return {"data": []}


class RadarTemp(Temp):
    def setUp(self):
        super().setUp()
        self.library = [song(vid("nova1"), "Nova", "First Light"), song(vid("nova2"), "Nova", "Second Light"),
                        song(vid("once1"), "Heard Once", "Only")]
        self.weights = {s["sid"]: 1.0 for s in self.library}
        state = lambda uid=None: self.tmp / "state" / (uid or "u1")   # noqa: E731
        extra = [mock.patch.object(sonopaths, "DIGEST", self.tmp / "digest"), mock.patch.object(sonopaths, "MUSIC", self.tmp),
                 mock.patch.object(users, "state_dir", side_effect=state), mock.patch.object(catalog, "load", side_effect=lambda *a: self.library),
                 mock.patch.object(radar, "_weights", side_effect=lambda *a: self.weights),
                 mock.patch.object(mydash, "_tempo_prefs", return_value={"tempo_in_mixes": "default"}),
                 mock.patch.object(reqqueue, "publish"), mock.patch.object(mirror, "LISTENERS", self.tmp / "listeners"),
                 mock.patch.object(sources, "STORES", (self.lib / "FULL PLAYLIST V2", self.lib / "_store")),
                 mock.patch.object(sources, "refs", side_effect=lambda: self.refs)]
        self.refs = {}
        for p in extra:
            p.start()
        self._p += extra
        self.yt = FakeYT()
        self.yt.made[vid("nova1")] = [{"name": "Nova", "id": "UCnova"}]
        self.yt.release("UCnova", "MPRE_new", "Bright", 3, [track(vid("bright"), "Bright")])
        self.now = time.time()
        self.set_cfg(requests={"radar_enabled": True})

    def run_radar(self, now=None, people=(USER,), log=QUIET, **kw):
        kw = dict({"mb": nobody_mb, "dz": nobody_dz, "search": lambda q, n: [], "day": lambda v: ago(1)}, **kw)
        return radar.run(now=now or self.now, yt=self.yt, people=list(people), log=log, **kw)

    def rows(self):
        con = reqqueue.connect()
        try:
            return {r["key"]: dict(r) for r in con.execute("select r.key, r.state, r.file, r.reason, w.kind, w.starred, w.listed from requests r "
                                                           "left join wants w on w.request_id = r.id")}
        finally:
            con.close()

    def download_all(self):
        def fetch(req, owner, log):
            f = self.lib / "_store" / (req["ext_id"] + ".mp3")
            f.write_bytes(b"x" * 1000)
            f.with_suffix(".lrc").write_text("la")
            return True, str(f), ""
        while reqqueue.work_one(downloaders={"yt": fetch}, log=QUIET) == "ready":
            pass

    def playlist(self, uid="u7", name="Release Radar"):
        f = self.lib / "_playlists" / uid / (name + ".m3u8")
        return [Path(x).stem for x in f.read_text(encoding="utf-8").splitlines()[1:]] if f.exists() else None


class WhoTest(RadarTemp):
    def test_two_songs_heard_make_an_artist(self):
        got = radar.artists(self.library, self.weights)
        self.assertEqual([a["name"] for a in got], ["Nova"])
        self.assertEqual(got[0]["titles"], {"firstlight", "secondlight"})

    def test_the_song_they_have_says_who_the_artist_is(self):
        a = radar.artists(self.library, self.weights)[0]
        self.assertEqual(radar.identify(a, self.yt, nobody_mb), "yt:UCnova")
        self.assertNotIn(("search", "Nova"), self.yt.calls)

    def test_a_namesake_is_never_followed(self):
        """Spotify's best-known complaint: another artist with the same name on your Release Radar."""
        self.yt.made.clear()
        self.yt.pages["UCother"] = {"songs": {"results": [{"title": "Somebody Else's Hit"}]}, "singles": {"results": [{"title": "Nope"}]}}
        self.yt.found = [{"browseId": "UCother", "artist": "Nova"}]
        a = radar.artists(self.library, self.weights)[0]
        self.assertIsNone(radar.identify(a, self.yt, nobody_mb))
        self.yt.pages["UCother"]["songs"]["results"].append({"title": "Second Light (Live)"})
        self.assertEqual(radar.identify(a, self.yt, nobody_mb), "yt:UCother")

    def test_an_uploaders_channel_is_not_the_artist(self):
        self.yt.made[vid("nova1")] = [{"name": "Nova", "id": "UCfan"}]
        self.yt.pages["UCfan"] = {"songs": {"results": []}}
        self.assertIsNone(radar.identify(radar.artists(self.library, self.weights)[0], self.yt, nobody_mb))

    def test_musicbrainz_when_youtube_music_breaks(self):
        broken = mock.Mock()
        broken.get_watch_playlist.side_effect = broken.search.side_effect = KeyError("page changed")
        ids = ["%08d-0000-4000-8000-000000000000" % i for i in (1, 2)]

        def mb(path, params, max_age=None):
            if path == "artist":
                return {"artists": [{"id": i, "name": "Nova", "score": 100} for i in ids]}
            title = "Second Light" if params["artist"] == ids[1] else "Not Theirs"
            return {"release-groups": [{"id": "x", "title": title}], "release-group-count": 1}
        a = radar.artists(self.library, self.weights)[0]
        self.assertEqual(radar.identify(a, broken, mb), "mb:" + ids[1])

    def test_a_bad_night_is_not_not_found(self):
        broken = mock.Mock()
        broken.get_watch_playlist.side_effect = broken.search.side_effect = OSError("offline")
        with self.assertRaises(RuntimeError):
            radar.identify(radar.artists(self.library, self.weights)[0], broken, nobody_mb)


class ReleasesTest(RadarTemp):
    def read(self, known=None, weeks=4):
        return radar.read_yt("UCnova", "Nova", known, self.yt, ago(0), ago(weeks * 7))

    def test_only_the_last_weeks_count(self):
        self.yt.release("UCnova", "MPRE_old", "Dim", 60, [track(vid("dim"), "Dim")])
        new, seen = self.read()
        self.assertEqual([r["title"] for r in new], ["Bright"])
        self.assertEqual(seen, {"MPRE_new", "MPRE_old"})
        self.assertEqual(self.read(seen), ([], set()))

    def test_an_old_record_put_on_youtube_now_is_not_new(self):
        self.yt.release("UCnova", "MPRE_re", "Classic", 2, [track(vid("classic"), "Classic")], year="1998")
        self.assertEqual([r["title"] for r in self.read()[0]], ["Bright"])
        self.yt.pages["UCnova"]["singles"]["results"][0].pop("year")            # the page doesn't always say
        self.assertEqual([r["title"] for r in self.read()[0]], ["Bright"])

    def test_a_song_due_next_week_waits(self):
        self.yt.release("UCnova", "MPRE_soon", "Tomorrow", -3, [track(vid("soon"), "Tomorrow")])
        new, seen = self.read()
        self.assertEqual([r["title"] for r in new], ["Bright"])
        self.assertNotIn("MPRE_soon", seen)

    def test_a_song_due_in_january_waits_in_december(self):
        self.yt.release("UCnova", "MPRE_jan", "January", 0, [track(vid("jan"), "January")], year="2027")
        self.yt.days[vid("jan")] = "2027-01-01"
        new, seen = radar.read_yt("UCnova", "Nova", set(), self.yt, "2026-12-29", "2026-12-01")
        self.assertNotIn("MPRE_jan", seen)            # read again once it is out, not lost
        self.assertNotIn("January", [r["title"] for r in new])
        self.assertIn("January", [r["title"] for r in radar.read_yt("UCnova", "Nova", seen, self.yt, "2027-01-01", "2026-12-04")[0]])

    def test_a_long_page_the_first_time(self):
        for i in range(8):
            self.yt.release("UCnova", "MPRE_%d" % i, "S%d" % i, 1, [track(vid("s%d" % i), "S%d" % i)])
        new, seen = self.read()
        self.assertEqual(len(new), radar.READS_PER_ARTIST)
        self.assertEqual(len(seen), 9)
        new, seen = self.read(known={"MPRE_new"})                               # later on, what didn't fit waits a night
        self.assertEqual((len(new), len(seen)), (4, 4))

    def test_which_songs_of_a_release(self):
        T = lambda t, d=200: {"title": t, "duration": d, "vid": vid(t[:4])}     # noqa: E731
        got = lambda ts, per=3, tempo="mixed": [t["title"] for t in radar.pick(ts, per, tempo)]   # noqa: E731
        self.assertEqual(got([T("Glow (Sped Up)"), T("Glow"), T("Glow (Slowed + Reverb)"), T("Glow (Instrumental)")]), ["Glow"])
        self.assertEqual(got([T("Glow - Live at Home"), T("Live Forever"), T("Skit", 30), T("Demo Days")]), ["Live Forever", "Demo Days"])
        self.assertEqual(got([T("Glow (Slowed)")]), ["Glow (Slowed)"])
        self.assertEqual(got([T("Glow (Slowed)")], tempo="none"), [])
        self.assertEqual(len(got([T("Aa"), T("Bb"), T("Cc"), T("Dd")])), 3)


class NightTest(RadarTemp):
    def test_a_new_song_arrives_by_itself(self):
        """The roadmap's own test: a new song by an artist a listener plays shows up there by itself."""
        self.run_radar()
        row = self.rows()["yt:" + vid("bright")]
        self.assertEqual((row["state"], row["kind"], row["starred"]), ("queued", "radar", 1))
        self.download_all()
        self.assertEqual(self.playlist(), [vid("bright")])
        self.assertEqual(reqqueue.to_star(USER), [])                            # no heart: that is how they keep one
        self.assertEqual(reqqueue.mine(USER), [])
        self.assertIsNone(self.playlist(name="Requested"))
        v = radar.view("u7")
        self.assertEqual((v["songs"][0]["title"], v["artists"], v["unknown"]), ("Bright", 1, []))
        self.run_radar(now=self.now + DAY)
        self.assertEqual(len(self.rows()), 1)

    def test_newest_release_first(self):
        self.yt.release("UCnova", "MPRE_b", "Older", 9, [track(vid("older"), "Older")])
        self.yt.release("UCnova", "MPRE_c", "Newest", 1, [track(vid("newest"), "Newest")])
        self.run_radar()
        self.download_all()
        self.run_radar(now=self.now + DAY)
        self.assertEqual(self.playlist(), [vid("newest"), vid("bright"), vid("older")])

    def test_songs_they_have_are_left_out(self):
        self.library.append(song(vid("upload"), "Nova", "Bright"))
        self.run_radar()
        self.assertEqual(self.rows(), {})

    def test_one_artist_is_read_once_for_everybody(self):
        other = {"id": "nd-user2", "username": "lis2", "is_admin": False, "uid": "u8"}
        self.run_radar(people=(USER, other))
        self.assertEqual(sum(1 for c in self.yt.calls if c == ("album", "MPRE_new")), 1)
        self.download_all()
        self.assertEqual((self.playlist("u7"), self.playlist("u8")), ([vid("bright")], [vid("bright")]))

    def test_requests_left_stay_theirs(self):
        self.set_cfg(requests={"per_day": 1, "per_week": 1})
        self.run_radar()
        con = reqqueue.connect()
        try:
            self.assertEqual(reqqueue.quota_left(con, USER)["day"], 1)
        finally:
            con.close()

    def test_the_limits_hold(self):
        for i in range(12):
            self.yt.release("UCnova", "MPRE_%d" % i, "S%d" % i, 1, [track(vid("s%d" % i), "S%d" % i)])
        self.set_cfg(requests={"radar_per_night": 2})
        self.run_radar()
        self.assertEqual(len(self.rows()), 2)
        with mock.patch.object(radar, "storage", return_value=3 * 10**9):
            self.run_radar(now=self.now + DAY)
        self.assertEqual(len(self.rows()), 2)

    def test_off_for_the_server_or_for_one_person(self):
        mydash._save_radar("u7", {"radar": False})
        self.run_radar()
        self.assertEqual(self.rows(), {})
        mydash._save_radar("u7", {"radar": True})
        self.set_cfg(requests={"radar_enabled": False})
        self.run_radar()
        self.assertEqual(self.rows(), {})
        self.assertFalse(radar.view("u7")["allowed"])

    def test_a_new_or_updated_install_has_it_off(self):
        """The owner, 25 Dec 2026: default off."""
        self.cfg.write_text(json.dumps({"requests": {"grow_enabled": True}}), encoding="utf-8")
        S.reset()
        out = []
        self.run_radar(log=out.append)
        self.assertEqual((self.rows(), radar.state_file("u7").exists(), radar.view("u7")["allowed"]), ({}, False, False))
        self.assertEqual((len(out), self.yt.calls), (1, []))
        self.run_radar(dry=True, log=out.append)                                # a dry run shows what it would bring
        self.assertTrue(any("would add Nova - Bright" in x for x in out))

    def test_an_artist_left_out(self):
        mydash._save_radar("u7", {"radar_mute": "nova"})
        self.run_radar()
        self.assertEqual((self.rows(), radar.view("u7")["muted"]), ({}, ["nova"]))
        mydash._save_radar("u7", {"radar_unmute": "Nova"})
        self.run_radar()
        self.assertEqual(len(self.rows()), 1)

    def test_one_broken_page_does_not_stop_the_night(self):
        self.library += [song(vid("beta1"), "Beta", "A"), song(vid("beta2"), "Beta", "B")]
        self.weights = {s["sid"]: 1.0 for s in self.library}
        self.yt.made[vid("beta1")] = [{"name": "Beta", "id": "UCbeta"}]
        self.yt.release("UCbeta", "MPRE_beta", "Gone", 1, [track(vid("gone"), "Gone", "Beta")])
        real = self.yt.get_album
        self.yt.get_album = lambda rid: (_ for _ in ()).throw(KeyError("changed")) if rid == "MPRE_beta" else real(rid)
        out = []
        self.run_radar(log=out.append)
        self.assertEqual(list(self.rows()), ["yt:" + vid("bright")])
        self.assertIn("1 of 2 artist(s) couldn't be read tonight", " ".join(out))

    def test_a_dry_run_keeps_only_what_it_looked_up(self):
        out = []
        self.run_radar(dry=True, log=out.append)
        self.assertTrue(any("would add Nova - Bright" in x for x in out))
        self.assertEqual((self.rows(), self.playlist()), ({}, None))
        self.assertEqual(set(json.loads(radar.state_file("u7").read_text(encoding="utf-8"))), {"who", "tried"})
        self.assertFalse(radar.view("u7")["ready"])
        self.yt.calls.clear()
        self.run_radar(now=self.now + 60)                    # the real night goes on from there
        self.assertEqual((self.yt.calls, list(self.rows())), ([], ["yt:" + vid("bright")]))

    def test_a_dry_run_never_undoes_a_night_that_ran_meanwhile(self):
        real, ran = self.yt.get_album, []

        def album(rid):
            if not ran:
                ran.append(1)
                self.run_radar(now=self.now + 1)
            return real(rid)
        self.yt.get_album = album
        self.run_radar(dry=True)
        self.assertIn(vid("bright"), json.loads(radar.state_file("u7").read_text(encoding="utf-8"))["songs"])


class SlowTest(RadarTemp):
    """25 Dec 2026, a real server: 420 seconds went on finding out who 12 artists are, and none of their releases was read."""
    N = 30

    def setUp(self):
        super().setUp()
        self.t = [0.0]
        p = mock.patch.object(radar, "_clock", side_effect=lambda: self.t[0])
        p.start()
        self._p.append(p)
        self.library, self.yt = [], FakeYT()
        for i in range(self.N):
            a, name = "a%02d" % i, "Artist %02d" % i
            self.library += [song(vid(a + "x"), name, "One"), song(vid(a + "y"), name, "Two")]
            self.yt.made[vid(a + "x")] = [{"name": name, "id": "UC" + a}]
            self.yt.release("UC" + a, "MPRE_" + a, "New " + a, 3, [track(vid("new" + a), "New " + a, name)])
        self.weights = {s["sid"]: 100.0 - n for n, s in enumerate(self.library)}
        for call in ("get_watch_playlist", "get_artist", "get_album", "get_song", "search"):
            setattr(self.yt, call, self.slow(getattr(self.yt, call), 9))
        self.set_cfg(requests={"radar_enabled": True, "radar_per_night": 100, "radar_songs": 100})
        mydash._save_radar("u7", {"radar_songs": 100})

    def slow(self, call, secs):
        def f(*a, **k):
            self.t[0] += secs
            return call(*a, **k)
        return f

    def test_the_first_night_already_brings_songs(self):
        out = []
        self.run_radar(log=out.append)
        self.assertGreater(len(self.rows()), 8)
        self.assertLessEqual(self.t[0], radar.BUDGET_S + 9)
        self.assertRegex(" ".join(out), r"out of time, \d+ artist\(s\) wait for the next night")

    def test_the_most_played_come_first_and_the_next_nights_do_the_rest(self):
        self.run_radar()
        first = set(self.rows())
        self.assertIn("yt:" + vid("newa00"), first)
        for n in range(1, 5):
            self.run_radar(now=self.now + n * DAY)
        self.assertEqual(len(self.rows()), self.N)

    def test_a_dry_run_shows_songs_and_the_next_one_goes_on(self):
        shown = []
        for _run in range(3):
            out = []
            self.run_radar(dry=True, log=out.append)
            shown.append(sum("would add Artist" in x for x in out))
        self.assertGreater(shown[0], 20)
        self.assertEqual(shown[-1], self.N)
        self.assertEqual(self.rows(), {})

    def test_everybody_gets_a_turn(self):
        other = {"id": "nd-user2", "username": "lis2", "is_admin": False, "uid": "u8"}
        mine, theirs = self.library[:40], self.library[40:]
        with mock.patch.object(catalog, "load", side_effect=lambda uid, *a: theirs if uid == "u8" else mine):
            self.run_radar(people=(USER, other))
        who = [len(json.loads(radar.state_file(u).read_text(encoding="utf-8"))["who"]) for u in ("u7", "u8")]
        self.assertGreater(min(who), 3)

    def test_artists_nobody_can_look_up_do_not_hold_up_the_others(self):
        """A MusicBrainz that doesn't answer takes a minute and a half per call; two calls are enough to know."""
        for i in range(10):
            del self.yt.made[vid("a%02dx" % i)]
        asked = []

        def mb(path, params, max_age=None):
            asked.append(path)
            self.t[0] += 60
            return {"_error": "HTTPError"}
        out = []
        with mock.patch(__name__ + ".nobody_mb", mb):
            self.run_radar(log=out.append)
            self.assertEqual(len(asked), radar.MB_GIVE_UP)
            self.run_radar(now=self.now + DAY)
        self.assertRegex(" ".join(out), r"\d+ artist\(s\) couldn't be looked up")
        self.assertGreater(len(self.rows()), 5)
        self.assertEqual(radar.view("u7")["unknown"], [])       # no answer isn't "can't tell"


class NotOffered(FakeYT):
    """YouTube Music as it answered the owner's server on 28 Dec 2026, in a country where it isn't offered: the artist is
    found, but the page is an ordinary channel page (ytmusicapi raises on it), and no song, album or single is ever shown."""

    def get_artist(self, cid):
        self.calls.append(("artist", cid))
        raise KeyError("musicImmersiveHeaderRenderer")

    def search(self, q, filter, limit):
        self.calls.append(("search", q))
        return [{"browseId": "UC" + q, "artist": q}]


class FakeDeezer:
    """Deezer's public catalogue: two artists called Nova, and the listener has songs by the second."""

    def __init__(self):
        self.calls, self.albums, self.tracks = [], {}, {}
        self.artists = {1: ("Nova", ["Other Hit"]), 2: ("Nova", ["Second Light (Live)", "First Light"])}

    def release(self, aid, rid, title, days_ago, names, kind="single", made=None):
        """made: {song: the year in its ISRC}."""
        self.albums.setdefault(aid, []).append({"id": rid, "title": title, "release_date": ago(days_ago), "record_type": kind})
        self.tracks[rid] = [{"id": rid * 10 + n, "title": t, "duration": 200, "artist": {"id": aid, "name": self.artists[aid][0]},
                             **({"isrc": "QZES7%02d%05d" % (made[t] % 100, n)} if t in (made or {}) else {})} for n, t in enumerate(names)]

    def __call__(self, path, **q):
        self.calls.append((path, q.get("q")))
        bits = path.split("/")
        if path == "search/artist":
            return {"data": [{"id": i, "name": n} for i, (n, _t) in self.artists.items() if n.lower() == q["q"].lower()]}
        if path == "search/track":
            return {"data": [{"id": 1, "title": t, "artist": {"id": i, "name": n}} for i, (n, ts) in self.artists.items() for t in ts
                             if q["q"] == 'artist:"%s" track:"%s"' % (n, t)]}
        if bits[0] == "artist" and bits[2] == "top":
            return {"data": [{"id": 1, "title": t} for t in self.artists[int(bits[1])][1]]}
        if bits[0] == "artist":
            return {"data": self.albums.get(int(bits[1]), [])}
        return {"data": self.tracks[int(bits[1])]}


def on_youtube(*names, artist="Nova", secs=201):
    """A YouTube search that has these songs."""
    rows = [{"source": "yt", "ext_id": vid("yt" + "".join(n.split()).lower()), "title": n, "artist": artist, "duration": secs} for n in names]
    return lambda q, n: [r for r in rows if r["title"].lower() in q.lower()]


class DeezerTest(RadarTemp):
    """28 Dec 2026, the owner's server: two dry runs, 66 artists nobody could look up, no songs."""

    def setUp(self):
        super().setUp()
        self.yt, self.dz = NotOffered(), FakeDeezer()
        self.dz.release(2, 20, "Brighter", 3, ["Brighter"])
        self.dz.release(2, 21, "Dim", 60, ["Dim"])
        self.dz.release(2, 22, "Best Of", 2, ["First Light"], kind="compile")
        self.dz.release(2, 23, "Tomorrow", -3, ["Tomorrow"])

    def night(self, *names, **kw):
        return self.run_radar(dz=self.dz, search=on_youtube(*names), **kw)

    def test_songs_come_without_youtube_music(self):
        self.night("Brighter", "Dim", "Tomorrow", "First Light")
        self.assertEqual(list(self.rows()), ["yt:" + vid("ytbrighter")])
        self.download_all()
        self.assertEqual(self.playlist(), [vid("ytbrighter")])
        v = radar.view("u7")
        self.assertEqual((v["songs"][0]["title"], v["artists"], v["unknown"]), ("Brighter", 1, []))
        n = len(self.dz.calls)
        self.night("Brighter", now=self.now + DAY)                              # the next night: only what is new
        self.assertEqual(self.dz.calls[n:], [("artist/2/albums", None)])

    def test_a_namesake_is_never_followed(self):
        a = radar.artists(self.library, self.weights)[0]
        self.assertEqual(radar.identify(a, None, nobody_mb, self.dz), "dz:2")
        a["heard"] = []                                                         # no song search found theirs
        self.assertEqual(radar.identify(a, None, nobody_mb, self.dz), "dz:2")
        self.dz.artists[2] = ("Nova", ["Not Theirs"])
        self.assertIsNone(radar.identify(a, None, nobody_mb, self.dz))

    def test_names_with_brackets_and_quotes(self):
        self.dz.artists[2] = ("Nova", ['Second Light'])
        a = dict(radar.artists(self.library, self.weights)[0], heard=['Second "Light" (Official Audio)'])
        self.assertEqual(radar.identify(a, None, nobody_mb, self.dz), "dz:2")

    def test_a_song_not_on_youtube_yet_is_looked_for_again(self):
        self.night()
        self.assertEqual(self.rows(), {})
        self.night("Brighter", now=self.now + DAY)
        self.assertEqual(list(self.rows()), ["yt:" + vid("ytbrighter")])

    def test_a_song_of_that_name_by_somebody_else_is_not_theirs(self):
        self.dz.artists[2] = ("Nova Kings", ["First Light"])
        self.library = [dict(s, artist="Nova Kings") for s in self.library]
        self.run_radar(dz=self.dz, search=on_youtube("Brighter", artist="Nova Twins"))
        self.assertEqual(self.rows(), {})
        self.run_radar(dz=self.dz, search=on_youtube("Brighter", artist="Nova Kings - Topic"), now=self.now + DAY)
        self.assertEqual(len(self.rows()), 1)

    def test_but_not_for_ever(self):
        for n in range(9):
            self.night(now=self.now + n * DAY)
        asked = sum(p == "album/20/tracks" for p, _q in self.dz.calls)
        self.night(now=self.now + 10 * DAY)
        self.assertEqual(sum(p == "album/20/tracks" for p, _q in self.dz.calls), asked)

    def test_youtube_music_is_left_alone_after_a_few_artists(self):
        for i in range(12):
            self.library += [song(vid("a%02dx" % i), "Artist %d" % i, "One"), song(vid("a%02dy" % i), "Artist %d" % i, "Two")]
            self.dz.artists[100 + i] = ("Artist %d" % i, ["One"])
            self.dz.release(100 + i, 1000 + i, "New %d" % i, 1, ["New Song %d" % i])
        self.weights = {s["sid"]: 1.0 for s in self.library}
        out = []
        self.night(log=out.append)
        self.assertEqual(sum(c[0] == "search" for c in self.yt.calls), radar.YT_BARE)
        self.assertEqual(sum("isn't offered in every country" in x for x in out), 1)
        self.assertEqual(json.loads(radar.state_file("u7").read_text(encoding="utf-8"))["artists"], 13)

    def test_where_it_is_offered_youtube_music_comes_first(self):
        self.yt = FakeYT()
        self.yt.made[vid("nova1")] = [{"name": "Nova", "id": "UCnova"}]
        self.yt.release("UCnova", "MPRE_new", "Bright", 3, [track(vid("bright"), "Bright")])
        self.night("Brighter")
        self.assertEqual((list(self.rows()), self.dz.calls), (["yt:" + vid("bright")], []))

    def test_a_deezer_that_is_down_is_asked_twice_and_musicbrainz_goes_on(self):
        asked = []

        def down(path, **q):
            asked.append(path)
            raise deezer.NoAnswer("down")
        mbid = "00000001-0000-4000-8000-000000000000"

        def mb(path, params, max_age=None):
            if path == "artist":
                return {"artists": [{"id": mbid, "name": "Nova", "score": 100}] if "Nova" in params["query"] else []}
            if path == "release-group":
                return {"release-group-count": 2, "release-groups": [
                    {"id": "g1", "title": "Second Light", "primary-type": "Single", "first-release-date": "2020-01-01"},
                    {"id": "g2", "title": "Brighter", "primary-type": "Single", "first-release-date": ago(2)}]}
            return {"releases": [{"status": "Official", "media": [{"tracks": [{"title": "Brighter", "length": 200000, "recording": {"id": "r"}}]}],
                                  "artist-credit": [{"name": "Nova"}]}]}
        for i in range(3):
            self.library += [song(vid("b%dx" % i), "Band %d" % i, "One"), song(vid("b%dy" % i), "Band %d" % i, "Two")]
        self.weights = {s["sid"]: 1.0 for s in self.library}
        out = []
        self.run_radar(dz=down, mb=mb, search=on_youtube("Brighter"), log=out.append)
        self.assertEqual(list(self.rows()), ["yt:" + vid("ytbrighter")])
        self.assertEqual(len(asked), radar.DZ_GIVE_UP)
        self.assertEqual(sum("Deezer doesn't answer" in x for x in out), 1)

    def test_a_busy_musicbrainz_gets_more_chances_than_a_dead_one(self):
        net = lambda ans, asked: radar._Net(None, lambda *a, **k: asked.append(1) or dict(ans), None, time.time() + 60, QUIET)   # noqa: E731
        for ans, most in (({"_error": "HTTPError", "_busy": True}, radar.MB_BUSY), ({"_error": "TimeoutError"}, radar.MB_GIVE_UP)):
            asked = []
            n = net(ans, asked)
            for _ in range(20):
                self.assertTrue(n.mb("artist", {})["_error"])
            self.assertEqual(len(asked), most)

    def test_a_dry_run_says_where_an_artist_was_found(self):
        out = []
        self.night("Brighter", dry=True, log=out.append)
        text = "\n".join(out)
        self.assertIn("Nova: found on Deezer", text)
        self.assertIn("would add Nova - Brighter", text)
        self.assertEqual(self.rows(), {})


class OldSongsTest(RadarTemp):
    """30 Dec 2026, the owner's server: 3 of 12 songs offered had been on YouTube since 2022 and 2024. Only the album that
    collects them was new on Deezer, and nobody asked how old the songs are."""

    def setUp(self):
        super().setUp()
        self.yt, self.dz, self.asked = NotOffered(), FakeDeezer(), []
        self.set_cfg(requests={"radar_enabled": True, "radar_per_release": 2})
        self.year = date.fromtimestamp(self.now).year

    def night(self, names, days, **kw):
        """names on YouTube; days: {song: days ago it was put there}, a song left out has no day."""
        by = {vid("yt" + "".join(n.split()).lower()): ago(d) for n, d in days.items()}
        return self.run_radar(dz=self.dz, search=on_youtube(*names), day=lambda v: self.asked.append(v) or by.get(v, ""), **kw)

    def got(self):
        return sorted(r[3:].rstrip("0") for r in self.rows())

    def test_old_songs_on_a_new_album_are_left_out_and_the_new_ones_found_behind_them(self):
        names = ["Alpha", "Bravo", "Gamma", "Delta"]
        self.dz.release(2, 20, "Collected", 5, names, kind="album")
        self.night(names, {"Alpha": 1500, "Bravo": 800, "Gamma": 5, "Delta": 5})
        self.assertEqual(self.got(), ["ytdelta", "ytgamma"])

    def test_an_album_of_old_songs_only_is_not_opened_again(self):
        self.dz.release(2, 20, "Collected", 5, ["Alpha", "Bravo"], kind="album")
        self.night(["Alpha", "Bravo"], {"Alpha": 1500, "Bravo": 800})
        n = len(self.dz.calls)
        self.night(["Alpha", "Bravo"], {"Alpha": 1500, "Bravo": 800}, now=self.now + DAY)
        self.assertEqual((self.got(), self.dz.calls[n:]), ([], [("artist/2/albums", None)]))

    def test_the_code_of_a_recording_tells_its_year_when_the_video_is_new(self):
        """An album puts its songs on YouTube again under the album's day."""
        self.dz.release(2, 20, "Collected", 5, ["Alpha", "Gamma"], kind="album", made={"Alpha": self.year - 4, "Gamma": self.year})
        self.night(["Alpha", "Gamma"], {"Alpha": 5, "Gamma": 5})
        self.assertEqual(self.got(), ["ytgamma"])
        self.assertNotIn(vid("ytalpha"), self.asked)                            # known without a look-up

    def test_a_song_recorded_last_year_and_put_up_now_is_new(self):
        self.dz.release(2, 20, "Late", 5, ["Alpha"], made={"Alpha": self.year - 1})
        self.night(["Alpha"], {"Alpha": 5})
        self.assertEqual(self.got(), ["ytalpha"])

    def test_no_day_on_the_video(self):
        self.dz.release(2, 20, "One", 5, ["Alpha"], made={"Alpha": date.fromisoformat(ago(5)).year})
        self.dz.release(2, 21, "Two", 5, ["Bravo"])
        self.night(["Alpha", "Bravo"], {})
        self.assertEqual(self.got(), ["ytalpha"])                               # nobody can say how old Bravo is ...
        self.night(["Alpha", "Bravo"], {"Bravo": 5}, now=self.now + DAY)
        self.assertEqual(self.got(), ["ytalpha", "ytbravo"])                    # ... so it was asked again

    def test_musicbrainz_songs_are_checked_too(self):
        mbid = "00000001-0000-4000-8000-000000000000"

        def mb(path, params, max_age=None):
            if path == "artist":
                return {"artists": [{"id": mbid, "name": "Nova", "score": 100}]}
            if path == "release-group":
                return {"release-group-count": 2, "release-groups": [
                    {"id": "g1", "title": "Second Light", "primary-type": "Single", "first-release-date": "2020-01-01"},
                    {"id": "g2", "title": "Collected", "primary-type": "Album", "first-release-date": ago(2)}]}
            return {"releases": [{"status": "Official", "artist-credit": [{"name": "Nova"}], "media": [{"tracks": [
                {"title": n, "length": 200000, "recording": {"id": n}} for n in ("Alpha", "Gamma")]}]}]}
        self.dz.artists.clear()
        self.night(["Alpha", "Gamma"], {"Alpha": 900, "Gamma": 2}, mb=mb)
        self.assertEqual(self.got(), ["ytgamma"])

    def test_what_an_earlier_run_took_for_new_is_looked_at_again(self):
        self.dz.release(2, 20, "Collected", 5, ["Alpha", "Gamma"], kind="album")
        f = radar.shared_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"artists": {"dz:2": {"name": "Nova", "at": self.now - 60, "seen": ["20"], "releases": [
            {"id": "20", "title": "Collected", "date": ago(5), "type": "Album", "tracks": [
                {"vid": vid("ytalpha"), "title": "Alpha", "artist": "Nova", "duration": 200}]}]}}}), encoding="utf-8")
        self.night(["Alpha", "Gamma"], {"Alpha": 1500, "Gamma": 5})
        self.assertEqual(self.got(), ["ytgamma"])

    def test_albums_on_youtube_music(self):
        """Where it is offered: an old single first on a new album neither hides the album nor comes along."""
        self.yt = FakeYT()
        self.yt.made[vid("nova1")] = [{"name": "Nova", "id": "UCnova"}]
        self.yt.release("UCnova", "MPRE_lp", "Collected", 5, [track(vid(n), n.title()) for n in ("alpha", "gamma", "delta")], kind="albums")
        self.yt.days[vid("alpha")] = ago(900)
        self.run_radar()
        self.assertEqual(self.got(), ["delta", "gamma"])

    def test_an_album_whose_other_songs_are_not_out_yet_waits(self):
        self.yt = FakeYT()
        self.yt.release("UCnova", "MPRE_lp", "Soon", 5, [track(vid(n), n.title()) for n in ("alpha", "gamma")], kind="albums")
        self.yt.days[vid("gamma")] = ago(-9)
        self.assertEqual(radar.read_yt("UCnova", "Nova", set(), self.yt, ago(0), ago(28), 3), ([], set()))

    def test_the_day_of_a_video(self):
        from sonoweb import songsearch
        asked = []
        with mock.patch.object(songsearch, "_ytdlp_json", side_effect=lambda args, timeout=60: asked.append(args) or {"upload_date": "20240307"}):
            self.assertEqual(radar.video_day("abcdefghijk"), "2024-03-07")
        self.assertEqual(asked[0][-2:], ["--", "https://www.youtube.com/watch?v=abcdefghijk"])
        for bad in ({}, {"upload_date": None}, {"upload_date": "soon"}):
            with mock.patch.object(songsearch, "_ytdlp_json", return_value=bad):
                self.assertEqual(radar.video_day("abcdefghijk"), "")
        with mock.patch.object(songsearch, "_ytdlp_json", side_effect=subprocess.TimeoutExpired("yt-dlp", 60)):
            self.assertEqual(radar.video_day("abcdefghijk"), "")

    def test_the_year_in_a_code(self):
        self.assertEqual([deezer.year_made(c, 2026) for c in ("QZES72212345", "US-RC1-99-00001", "GBAAA2712345", "", None, "nonsense")],
                         [2022, 1999, 2027, 0, 0, 0])


class NotAnArtistsPageTest(RadarTemp):
    """30 Dec 2026, the owner's server: three artists "couldn't be looked up (KeyError)". YouTube Music showed an ordinary channel
    page, which ytmusicapi can't read, and Deezer's and MusicBrainz's own answer, "nobody of that name with their songs", was lost."""

    def test_the_others_answer_counts(self):
        out = []
        self.yt = NotOffered()
        self.run_radar(dry=True, log=out.append)
        self.assertIn("Nova: can't tell which artist this is", "\n".join(out))
        self.assertNotIn("couldn't be looked up", "\n".join(out))

    def test_but_not_when_one_of_them_did_not_answer(self):
        def down(path, **q):
            raise deezer.NoAnswer("down")
        a = radar.artists(self.library, self.weights)[0]
        with self.assertRaisesRegex(RuntimeError, "Deezer: NoAnswer"):
            radar.identify(a, NotOffered(), nobody_mb, down)

    def test_and_not_when_nobody_else_was_asked(self):
        a = radar.artists(self.library, self.weights)[0]
        with self.assertRaisesRegex(RuntimeError, "YouTube Music: KeyError"):
            radar.identify(a, NotOffered(), None)


class DeezerAskTest(unittest.TestCase):
    def ask(self, *answers):
        left, self.urls = list(answers), []

        def get(url):
            self.urls.append(url)
            a = left.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
        with mock.patch.object(deezer, "_get", get), mock.patch.object(deezer, "_sleep", lambda s: None):
            return deezer.ask("search/track", q='artist:"A&B"', limit=3)

    def test_the_question_and_the_answer(self):
        self.assertEqual(self.ask({"data": [1]}), {"data": [1]})
        self.assertEqual(self.urls, ["https://api.deezer.com/search/track?q=artist%3A%22A%26B%22&limit=3"])

    def test_no_data_is_an_answer(self):
        self.assertEqual(self.ask({"error": {"type": "DataException", "message": "no data", "code": 800}}), {})

    def test_too_many_requests_or_a_bad_line_is_asked_again(self):
        quota = {"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}
        self.assertEqual(self.ask(quota, OSError("cut off"), {"data": []}), {"data": []})
        for bad in (quota, None, OSError("down")):
            with self.assertRaises(deezer.NoAnswer):
                self.ask(bad, bad, bad)


class LeavingTest(RadarTemp):
    LATER = 30 * DAY

    def setUp(self):
        super().setUp()
        self.run_radar()
        self.download_all()
        self.run_radar(now=self.now + 60)                                       # the night that sees it is here
        self.file = self.lib / "_store" / (vid("bright") + ".mp3")
        self.link = self.tmp / "listeners" / "u7" / "songs" / "_store" / self.file.name
        self.link.parent.mkdir(parents=True)
        self.link.write_bytes(b"x")

    def later(self, keep=(), days=30, **kw):
        with mock.patch.object(radar, "held", **(kw or {"return_value": set(keep)})) as h:
            with mock.patch.object(radar.settle, "__defaults__", (h,)):
                self.run_radar(now=self.now + days * DAY)

    def test_it_stays_its_weeks(self):
        self.later(days=20)
        self.assertEqual(self.playlist(), [vid("bright")])

    def test_a_song_nobody_wanted_leaves_and_its_file_too(self):
        self.later()
        self.assertEqual(self.playlist(), [])
        aside = self.tmp / "radar-removed" / self.file.name
        self.assertEqual((self.file.exists(), self.link.exists(), aside.exists(), aside.with_suffix(".lrc").exists()), (False, False, True, True))
        con = reqqueue.connect()
        try:
            self.assertEqual((radar.storage(con), reqqueue.storage_used(con), reqqueue.all_requests(con), reqqueue.status(con)["counts"]["denied"]),
                             (0, 0, [], 0))
        finally:
            con.close()
        os.utime(aside, (self.now, self.now))
        radar.purge(self.now + 29 * DAY, QUIET)
        self.assertTrue(aside.exists())
        radar.purge(self.now + 31 * DAY, QUIET)
        self.assertFalse(aside.exists())
        self.yt.release("UCnova", "MPRE_new2", "Bright", 1, [track(vid("bright"), "Bright")])
        self.run_radar(now=self.now + 31 * DAY)
        self.assertEqual(self.playlist(), [])                                   # never offered twice

    def test_asking_for_it_later_still_works(self):
        self.later()
        ok, res = reqqueue.submit(USER, {"source": "ytm", "ext_id": vid("bright"), "title": "Bright", "artist": "Nova", "duration": 200})
        self.assertEqual((ok, res["state"]), (True, "waiting"))
        self.assertEqual(len(reqqueue.all_requests()), 1)

    def test_a_kept_song_moves_to_new_for_you(self):
        self.later(keep=[vid("bright")])
        self.assertEqual((self.playlist(), self.playlist(name="New for you"), self.file.exists()), ([], [vid("bright")], True))
        self.assertEqual(self.rows()["yt:" + vid("bright")]["kind"], "grow")

    def test_a_song_they_asked_for_meanwhile_is_theirs(self):
        reqqueue.submit(USER, {"source": "ytm", "ext_id": vid("bright"), "title": "Bright", "artist": "Nova", "duration": 200})
        reqqueue.deliver_late(log=QUIET)
        self.later()
        self.assertEqual((self.playlist(), self.playlist(name="Requested"), self.file.exists()), ([], [vid("bright")], True))

    def test_a_file_somebody_else_needs_stays(self):
        for how in ("a source", "a list", "another person"):
            with self.subTest(how):
                self.tearDown(); self.setUp()
                if how == "a source":
                    self.refs = {vid("bright"): {("u8", "p2")}}
                elif how == "a list":
                    f = self.lib / "Road trip.m3u8"
                    f.write_text("#EXTM3U\n_store/%s\n" % self.file.name, encoding="utf-8")
                else:
                    reqqueue.submit({"id": "nd-user2", "username": "lis2", "is_admin": False, "uid": "u8"},
                                    {"source": "ytm", "ext_id": vid("bright"), "title": "Bright", "artist": "Nova", "duration": 200})
                self.later()
                self.assertEqual((self.playlist(), self.file.exists()), ([], True))

    def test_nothing_leaves_when_plays_cant_be_read(self):
        self.later(side_effect=sqlite3.OperationalError("locked"))
        self.assertEqual((self.playlist(), self.file.exists()), ([vid("bright")], True))

    def test_unsure_counts_as_needed(self):
        with mock.patch.object(sources, "refs", side_effect=OSError("away")):
            self.assertTrue(radar.in_use(vid("bright")))

    def test_switched_off_the_list_empties(self):
        mydash._save_radar("u7", {"radar": False})
        self.later(days=1)
        self.assertEqual((self.playlist(), self.file.exists()), ([], False))

    def test_switched_off_by_the_admin_too(self):
        self.set_cfg(requests={"radar_enabled": False})
        self.later(days=1, keep=[vid("bright")])
        self.assertEqual((self.playlist(), self.playlist(name="New for you")), ([], [vid("bright")]))

    def test_a_full_list_makes_room_after_a_week(self):
        mydash._save_radar("u7", {"radar_songs": 5})
        for i in range(3):
            self.yt.release("UCnova", "MPRE_a%d" % i, "A%d" % i, 1, [track(vid("a%d" % i), "A%d" % i)])
        with mock.patch.object(radar, "choices", return_value={"on": True, "songs": 2, "muted": []}):
            self.later(days=1)                                                  # room for one, two wait
            self.download_all()
            self.later(days=2)
            self.assertIn(vid("bright"), self.playlist())
            self.later(days=10)
            self.assertNotIn(vid("bright"), self.playlist())


class HeldTest(unittest.TestCase):
    def test_heart_plays_and_own_playlists(self):
        con = sqlite3.connect(":memory:")
        con.executescript("""
            create table media_file (id text, path text, library_id int);
            create table annotation (item_id text, item_type text, user_id text, play_count int, starred int, rating int);
            create table playlist (id text, name text, owner_id text, path text);
            create table playlist_tracks (playlist_id text, media_file_id text);""")
        names = ["heart", "twice", "once", "mine", "daily", "brain", "theirs"]
        for n in names:
            con.execute("insert into media_file values (?,?,1)", (n, "songs/_store/%s.mp3" % vid(n)))
        con.executemany("insert into annotation values (?,'media_file',?,?,?,0)",
                        [("heart", "me", 0, 1), ("twice", "me", 2, 0), ("once", "me", 1, 0), ("theirs", "you", 9, 1)])
        con.executemany("insert into playlist values (?,?,?,?)", [("p1", "Gym", "me", ""), ("p2", "Daily - Pop", "me", "/x/Daily - Pop.m3u8"),
                                                                 ("p3", "Late night", "me", ""), ("p4", "Yours", "you", "")])
        con.executemany("insert into playlist_tracks values (?,?)", [("p1", "mine"), ("p2", "daily"), ("p3", "brain"), ("p4", "theirs")])
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "brain-playlists.json").write_text(json.dumps({"owned": {"p3": {}}}), encoding="utf-8")
            with mock.patch.object(ndread, "connect", return_value=con), mock.patch.object(ndread, "user_id", return_value="me"), \
                    mock.patch.object(ndread, "lib_sql", return_value=(" m.library_id in (?) ", [1])), \
                    mock.patch.object(users, "state_dir", return_value=Path(td)):
                self.assertEqual(radar.held("u7", [vid(n) for n in names]), {vid("heart"), vid("twice"), vid("mine")})

    def test_plays_when_there_is_no_taste_profile(self):
        con = mock.Mock()
        with mock.patch.object(taste, "profile", return_value=None), mock.patch.object(ndread, "connect", return_value=con), \
                mock.patch.object(ndread, "plays", return_value=[(1, "nd-a"), (2, "nd-a"), (3, "gone")]):
            self.assertEqual(radar._weights("u7", [song("a", "X", "Y")]), {"a": 2.0})


class SettingsTest(RadarTemp):
    def test_choices_are_checked(self):
        for bad in (4, 101, True, "30", None):
            with self.assertRaises(ValueError):
                mydash._save_radar("u7", {"radar_songs": bad})
        mydash._save_radar("u7", {"radar_songs": 50})
        self.assertEqual(radar.choices("u7"), {"on": True, "songs": 50, "muted": []})

    def test_the_switch_is_on_mixes_and_discovery(self):
        with mock.patch.object(sonopaths, "CONFIG_FILE", self.cfg):
            self.cfg.write_text("{}", encoding="utf-8")
            v = mixes.SETTINGS.values()
            S.reset()
            for k, want in v.items():                                           # the page and the nightly run agree
                if k.startswith("requests."):
                    self.assertEqual(S.requests()[k.split(".")[1]], want, k)
            self.assertIs(v["requests.radar_enabled"], False)
            self.assertIs(admin_setup._radar_on(), False)
            self.cfg.write_text(json.dumps({"requests": {"radar_enabled": True}}), encoding="utf-8")
            self.assertIs(admin_setup._radar_on(), True)
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "mixsettings.js").read_text(encoding="utf-8")
        for k in v:
            self.assertIn("'%s'" % k, js)
        self.assertFalse(any(k.startswith("radar") for k in S.EDITABLE["requests"]))      # one place, not two

    def test_get_started_offers_it(self):
        s = lambda f, st=None: {x["id"]: x for x in admin_setup.evaluate(f, st or {})}["radar"]   # noqa: E731
        off = s({"radar": False})
        self.assertEqual((off["kind"], off["status"], off["where"]), ("recommended", "todo", "settings/mixes"))
        for said in ("Optional", "3 GB", "deleted"):
            self.assertIn(said, off["why"])
        self.assertEqual((s({"radar": True})["status"], s({"radar": False}, {"skipped": ["radar"]})["status"]), ("done", "skipped"))

    def test_the_nightly_runs_call_it(self):
        job = next(j for j in json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))["jobs"] if j["name"] == "nightly-digest")
        step = next(s for s in job["steps"] if s["name"] == "radar")
        self.assertGreaterEqual(step["timeout"], radar.BUDGET_S + 100)     # one slow MusicBrainz call may end after the budget
        self.assertIn("\\sonoweb\\radar.py", (ROOT / "run-digest.ps1").read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_card(self):
        view = {"allowed": True, "on": True, "weeks": 4, "ready": True, "artists": 2, "muted": ["<Old>"], "unknown": ["Echo"], "songs": [
            {"title": "Br<i>ght", "artist": "Nova", "by": "Nova", "album": "Bright EP", "date": "2026-12-18", "here": True},
            {"title": "Hidden", "artist": "<Old>", "by": "<old>", "album": "", "date": "2026-12-17", "here": False}]}
        js = """
const fs=require('fs');const w={};const el=new Proxy(function(){},{get:(t,k)=>k===Symbol.toPrimitive?()=>'':el,apply:()=>el});
new Function('window','document',fs.readFileSync(process.argv[1],'utf8'))(w,el);
const v=JSON.parse(process.argv[2]);const c=w.SonoRadar._card;
console.log(JSON.stringify([c(v),c({...v,on:false}),c({...v,allowed:false}),c({...v,ready:false,songs:[]}),c({error:'x'})]));"""
        r = subprocess.run(["node", "-e", js, str(ROOT / "sonoweb" / "static" / "home.js"), json.dumps(view)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        full, off, none, first, _bad = json.loads(r.stdout)
        self.assertIn("Br&lt;i&gt;ght", full)
        self.assertNotIn("Hidden", full)
        self.assertIn("Left out (1)", full)
        self.assertIn("Not followed (1)", full)
        self.assertIn("4 weeks", full)
        self.assertIn("is off", off)
        self.assertEqual(none, "")
        self.assertIn("arrive overnight", first)


if __name__ == "__main__":
    unittest.main()
