r"""Playlists from other music services (roadmap item 52 step 1, sonomill/ops/playlist_sync.py).

No network: Deezer's API and the YouTube Music search are replaced by fakes. Covered: link parsing for Deezer, Spotify,
Tidal and Apple Music; reading a paged Deezer playlist and its errors; the matcher (song name, artist, length, versions
the playlist didn't ask for); the shared match cache, the per-read lookup limit and the retry of misses; the sources.py
platform class and the listener page's Deezer link check.
"""
import json, os, shutil, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sonomill.ops import playlist_sync as ps  # noqa: E402

T0 = 1797552000
DZ = "https://www.deezer.com/en/playlist/908622995"


def dz_track(i, artist, title, dur):
    return {"id": i, "type": "track", "title": title, "title_short": title, "duration": dur,
            "artist": {"name": artist}, "album": {"title": "Album"}}


class FakeDeezer:
    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def __call__(self, url):
        self.urls.append(url)
        return self.pages[len(self.urls) - 1]


class FakeSearch:
    def __init__(self, table):
        self.table, self.queries = table, []

    def __call__(self, q, n):
        self.queries.append(q)
        if q not in self.table:
            raise RuntimeError("unexpected query %r" % q)
        return self.table[q]


def ytm(vid, artist, title, dur):
    return {"source": "ytm", "ext_id": vid, "artist": artist, "title": title, "duration": dur}


class LinkTest(unittest.TestCase):
    def test_services(self):
        self.assertEqual(ps.parse_link(DZ), ("deezer", "908622995"))
        self.assertEqual(ps.parse_link("https://deezer.com/playlist/12?utm_source=x"), ("deezer", "12"))
        self.assertEqual(ps.parse_link("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=abc"),
                         ("spotify", "37i9dQZF1DXcBWIGoYBM5M"))
        self.assertEqual(ps.parse_link("https://tidal.com/browse/playlist/0b5df380-47d3-48fe-ae66-8f0d4b5a8fc8")[0], "tidal")
        self.assertEqual(ps.parse_link("https://music.apple.com/us/playlist/todays-hits/pl.f4d106fed2bd41149aaacabb233eb5eb"),
                         ("apple", "pl.f4d106fed2bd41149aaacabb233eb5eb"))
        for bad in ("http://www.deezer.com/playlist/1", "https://evil.example/deezer.com/playlist/1",
                    "https://www.deezer.com/album/302127", "https://deezer.page.link/abc", ""):
            self.assertEqual(ps.parse_link(bad), (None, None), bad)

    def test_not_yet_services_explain(self):
        ids, note = ps.read_playlist("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M", "/nonexistent/x.json")
        self.assertEqual(ids, [])
        self.assertIn("Copy the playlist to YouTube Music for free", note)


class DeezerTest(unittest.TestCase):
    def test_pages_followed_in_order(self):
        nxt = "https://api.deezer.com/playlist/9/tracks?limit=100&index=100"
        fake = FakeDeezer([{"data": [dz_track(1, "A", "One", 200)], "next": nxt},
                           {"data": [dz_track(2, "B", "Two", 180), {"type": "episode", "title": "Talk"}]}])
        rows = ps.read_deezer("9", get=fake, sleep=lambda s: None)
        self.assertEqual([r["id"] for r in rows], ["deezer:1", "deezer:2"])
        self.assertEqual(rows[1], {"id": "deezer:2", "artist": "B", "title": "Two", "album": "Album", "duration": 180})
        self.assertTrue(fake.urls[0].startswith("https://api.deezer.com/playlist/9/tracks?"))
        self.assertEqual(fake.urls[1], nxt)

    def test_foreign_next_link_not_followed(self):
        fake = FakeDeezer([{"data": [dz_track(1, "A", "One", 200)], "next": "https://evil.example/x"}])
        self.assertEqual(len(ps.read_deezer("9", get=fake, sleep=lambda s: None)), 1)
        self.assertEqual(len(fake.urls), 1)

    def test_errors(self):
        with self.assertRaisesRegex(ValueError, "public"):
            ps.read_deezer("9", get=FakeDeezer([{"error": {"type": "DataException", "message": "no data", "code": 800}}]))
        with self.assertRaisesRegex(ValueError, "Quota"):
            ps.read_deezer("9", get=FakeDeezer([{"error": {"message": "Quota limit exceeded", "code": 4}}]))


class MatchTest(unittest.TestCase):
    T = {"id": "deezer:1", "artist": "Daft Punk", "title": "Get Lucky (feat. Pharrell Williams) - Radio Edit", "duration": 248}

    def test_clean_title(self):
        self.assertEqual(ps.clean_title("Get Lucky (feat. Pharrell Williams) - Radio Edit"), "Get Lucky")
        self.assertEqual(ps.clean_title("Heroes - 2017 Remaster"), "Heroes")

    def test_picks_the_studio_song(self):
        search = FakeSearch({"Daft Punk Get Lucky": [
            ytm("live0000001", "Daft Punk", "Get Lucky (Live)", 250),
            ytm("wrongartist", "Somebody", "Get Lucky", 248),
            ytm("toolong0001", "Daft Punk", "Get Lucky", 369),
            ytm("rightsong01", "Daft Punk, Pharrell Williams", "Get Lucky (feat. Pharrell Williams)", 249),
        ]})
        self.assertEqual(ps.best_match(self.T, search), "rightsong01")

    def test_version_counts_when_asked(self):
        t = {"id": "deezer:2", "artist": "Artist", "title": "Song (Acoustic)", "duration": 200}
        search = FakeSearch({"Artist Song (Acoustic)": [ytm("acoustic001", "Artist", "Song (Acoustic)", 201)]})
        self.assertEqual(ps.best_match(t, search), "acoustic001")

    def test_other_scripts_and_accents(self):
        t = {"id": "deezer:3", "artist": "Beyoncé", "title": "夜に駆ける", "duration": 261}
        search = FakeSearch({"Beyoncé 夜に駆ける": [ytm("yoru0000001", "Beyonce", "夜に駆ける", 261)]})
        self.assertEqual(ps.best_match(t, search), "yoru0000001")

    def test_no_fit_is_none(self):
        search = FakeSearch({"Daft Punk Get Lucky": [ytm("other000001", "Daft Punk", "One More Time", 320)]})
        self.assertIsNone(ps.best_match(self.T, search))


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tracks = [{"id": "deezer:%d" % i, "artist": "Band", "title": "Song %d" % i, "duration": 200} for i in range(5)]
        self.table = {"Band Song %d" % i: [ytm("vid%08d" % i, "Band", "Song %d" % i, 200)] for i in range(5)}
        self.table["Band Song 3"] = []                        # nothing on YouTube Music for this one

    def test_lookup_limit_then_cache(self):
        cache, search = {}, FakeSearch(self.table)
        ids, n = ps.match_all(self.tracks, cache, search=search, now=T0, lookups=2)
        self.assertEqual(ids, ["vid00000000", "vid00000001"])
        self.assertEqual(n, {"matched": 2, "missed": 0, "waiting": 3, "searched": 2})
        ids, n = ps.match_all(self.tracks, cache, search=search, now=T0 + 60, lookups=10)
        self.assertEqual(ids, ["vid00000000", "vid00000001", "vid00000002", "vid00000004"])
        self.assertEqual(n["missed"], 1)
        self.assertEqual(len(search.queries), 5)              # the first two were not searched again
        ps.match_all(self.tracks, cache, search=search, now=T0 + 3 * ps.DAY)
        self.assertEqual(len(search.queries), 5)              # a miss waits MISS_RETRY_DAYS
        ps.match_all(self.tracks, cache, search=search, now=T0 + 8 * ps.DAY)
        self.assertEqual(search.queries[-1], "Band Song 3")

    def test_failed_search_waits(self):
        def broken(q, n):
            raise OSError("offline")
        cache = {}
        ids, n = ps.match_all(self.tracks[:2], cache, search=broken, now=T0)
        self.assertEqual((ids, n["waiting"], cache), ([], 2, {}))

    def test_same_song_twice_listed_once(self):
        tracks = self.tracks[:1] + [dict(self.tracks[0], id="deezer:99")]
        table = {"Band Song 0": [ytm("vid00000000", "Band", "Song 0", 200)]}
        ids, n = ps.match_all(tracks, {}, search=FakeSearch(table), now=T0)
        self.assertEqual((ids, n["matched"]), (["vid00000000"], 2))

    def test_read_playlist_saves_cache(self):
        tmp = Path(tempfile.mkdtemp(prefix="sono-pls-"))
        try:
            cp = tmp / "sources" / "service-matches.json"
            pages = [{"data": [dz_track(i, "Band", "Song %d" % i, 200) for i in range(5)]}]
            ids, note = ps.read_playlist(DZ, cp, get=FakeDeezer(pages), search=FakeSearch(self.table), now=T0)
            self.assertEqual(len(ids), 4)
            self.assertEqual(note, "Deezer playlist, 5 songs, 4 found on YouTube Music, 1 not found")
            self.assertEqual(json.loads(cp.read_text(encoding="utf-8"))["deezer:0"]["v"], "vid00000000")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class SourcesPlatformTest(unittest.TestCase):
    def test_service_playlist_reads_and_downloads_like_youtube(self):
        from _fixtures import load_script
        s = load_script("sonomill/fetch/sources.py", "sources_pls_test")
        self.assertIs(s.PLATFORMS["deezer"], s.ServicePlaylist)
        calls = []
        orig = ps.read_playlist
        ps.read_playlist = lambda url, cache: (calls.append((url, Path(cache).name)) or (["vid00000001"], "ok"))
        try:
            obj = s.ServicePlaylist(DZ)
            self.assertEqual(obj.read(), (["vid00000001"], ["vid00000001"], "ok"))
            self.assertEqual(calls, [(DZ, "service-matches.json")])
        finally:
            ps.read_playlist = orig
        got = []
        s.YouTubePlaylist.download = lambda self, vid, dest, timeout=300: (got.append((vid, self.url)) or (True, ""))
        self.assertEqual(obj.download("vid00000001", "/tmp/x"), (True, ""))
        self.assertEqual(got, [("vid00000001", "")])


class ListenerPageTest(unittest.TestCase):
    def test_deezer_link_pattern(self):
        from sonoweb import mydash
        label, rx, hint = mydash.PLATFORMS["deezer"]
        self.assertEqual(label, "Deezer")
        for ok in (DZ, "https://deezer.com/playlist/12", "https://www.deezer.com/fr/playlist/12?utm_source=deezer"):
            self.assertTrue(rx.match(ok), ok)
        for bad in ("https://www.deezer.com/album/12", "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"):
            self.assertFalse(rx.match(bad), bad)


if __name__ == "__main__":
    unittest.main()
