"""Roadmap 54 step 1: handing albums and artists to Lidarr, with Lidarr faked."""
import io, os, sys, unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sonomill.ops import lidarr  # noqa: E402

ART = "f4abc0b5-3f7a-4eff-8f78-ac078dbce533"
RG = "b1392450-e666-3926-a536-22c65f834433"


class FakeLidarr:
    """Answers the handful of endpoints the client uses and records what was sent."""

    def __init__(self, artists=(), albums=(), roots=None, status=None):
        self.artists, self.albums = list(artists), list(albums)
        self.roots = roots if roots is not None else [
            {"path": "/music", "defaultQualityProfileId": 2, "defaultMetadataProfileId": 1},
            {"path": "/more", "defaultQualityProfileId": 3, "defaultMetadataProfileId": 4}]
        self.calls, self.status = [], status

    def __call__(self, method, url, key, body=None):
        self.calls.append((method, url, key, body))
        assert url.startswith("http://lidarr:8686/api/v1/"), url
        if self.status:
            return self.status, [{"errorMessage": "nope"}]
        path = url.split("/api/v1/", 1)[1]
        if path == "system/status":
            return 200, {"version": "2.9.6"}
        if path == "rootfolder":
            return 200, self.roots
        if path.startswith("artist?mbId="):
            return 200, [a for a in self.artists if a["foreignArtistId"] in path]
        if path.startswith("artist/lookup"):
            return 200, [{"foreignArtistId": ART, "artistName": "Hikaru Utada", "images": []}]
        if path.startswith("album?foreignAlbumId="):
            return 200, [a for a in self.albums if a["foreignAlbumId"] in path]
        if path.startswith("album/lookup"):
            return 200, [{"foreignAlbumId": RG, "title": "First Love",
                          "artist": {"foreignArtistId": ART, "artistName": "Hikaru Utada"}}]
        if method == "POST" and path in ("artist", "album"):
            return 201, dict(body, id=7)
        if method in ("POST", "PUT") and path in ("command", "album/monitor"):
            return 202, {"id": 1}
        return 404, None


def client(fake):
    return lidarr.Lidarr("http://lidarr:8686/", "k3y", http=fake)


class Setup(unittest.TestCase):
    def test_not_set_up(self):
        with self.assertRaisesRegex(lidarr.LidarrError, "isn't set up"):
            lidarr.Lidarr("", "")

    def test_bad_address(self):
        with self.assertRaisesRegex(lidarr.LidarrError, "should look like"):
            lidarr.Lidarr("lidarr:8686", "k")
        with self.assertRaises(lidarr.LidarrError):
            lidarr.Lidarr("http://user:pw@host:8686", "k")

    def test_reads_saved_keys(self):
        env = {"SONO_LIDARR_URL": "http://lidarr:8686", "SONO_LIDARR_API_KEY": "k3y"}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            fake = FakeLidarr()
            self.assertEqual(lidarr.Lidarr(http=fake).status()["version"], "2.9.6")
            self.assertEqual(fake.calls[0][2], "k3y")
        finally:
            for k, v in old.items():
                os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)

    def test_status(self):
        s = client(FakeLidarr()).status()
        self.assertEqual(s, {"version": "2.9.6", "root_folders": ["/music", "/more"]})

    def test_refused_key_and_errors(self):
        with self.assertRaisesRegex(lidarr.LidarrError, "refused the API key"):
            client(FakeLidarr(status=401)).status()
        with self.assertRaisesRegex(lidarr.LidarrError, "answered 400: nope"):
            client(FakeLidarr(status=400)).status()

    def test_unreachable(self):
        def down(*a, **k):
            raise ConnectionRefusedError()
        with self.assertRaisesRegex(lidarr.LidarrError, "didn't answer at http://lidarr:8686"):
            client(down).status()


class Artists(unittest.TestCase):
    def test_add_future_only_by_default(self):
        fake = FakeLidarr()
        art, added = client(fake).add_artist(ART)
        self.assertTrue(added)
        post = [c for c in fake.calls if c[0] == "POST"][0][3]
        self.assertEqual(post["foreignArtistId"], ART)
        self.assertEqual(post["rootFolderPath"], "/music")
        self.assertEqual((post["qualityProfileId"], post["metadataProfileId"]), (2, 1))
        self.assertEqual(post["addOptions"], {"monitor": "future", "searchForMissingAlbums": False})

    def test_all_albums_search_and_other_root(self):
        fake = FakeLidarr()
        client(fake).add_artist(ART, every_album=True, search=True, root="/more")
        post = [c for c in fake.calls if c[0] == "POST"][0][3]
        self.assertEqual(post["addOptions"], {"monitor": "all", "searchForMissingAlbums": True})
        self.assertEqual((post["rootFolderPath"], post["qualityProfileId"]), ("/more", 3))

    def test_unknown_root(self):
        with self.assertRaisesRegex(lidarr.LidarrError, "no root folder /nope"):
            client(FakeLidarr()).add_artist(ART, root="/nope")

    def test_no_root_folder(self):
        with self.assertRaisesRegex(lidarr.LidarrError, "no root folder yet"):
            client(FakeLidarr(roots=[])).add_artist(ART)

    def test_already_there_left_alone(self):
        fake = FakeLidarr(artists=[{"foreignArtistId": ART, "artistName": "Hikaru Utada", "id": 3}])
        art, added = client(fake).add_artist(ART)
        self.assertFalse(added)
        self.assertFalse([c for c in fake.calls if c[0] != "GET"])

    def test_not_an_mbid(self):
        fake = FakeLidarr()
        with self.assertRaisesRegex(lidarr.LidarrError, "isn't a MusicBrainz"):
            client(fake).add_artist("Hikaru Utada")
        self.assertEqual(fake.calls, [])


class Albums(unittest.TestCase):
    def test_new_album_new_artist(self):
        fake = FakeLidarr()
        msg = client(fake).request_album(RG)
        self.assertEqual(msg, "Lidarr is getting First Love by Hikaru Utada.")
        post = [c for c in fake.calls if c[0] == "POST"][0]
        self.assertTrue(post[1].endswith("/api/v1/album"))
        body = post[3]
        self.assertEqual(body["addOptions"], {"searchForNewAlbum": True})
        self.assertTrue(body["monitored"])
        self.assertEqual(body["artist"]["addOptions"], {"monitor": "none", "searchForMissingAlbums": False})
        self.assertEqual(body["artist"]["monitorNewItems"], "none")
        self.assertEqual(body["artist"]["rootFolderPath"], "/music")

    def test_new_album_known_artist(self):
        known = {"foreignArtistId": ART, "artistName": "Hikaru Utada", "id": 3, "monitorNewItems": "all"}
        fake = FakeLidarr(artists=[known])
        client(fake).request_album(RG)
        body = [c for c in fake.calls if c[0] == "POST"][0][3]
        self.assertEqual(body["artist"], known)

    def test_album_lidarr_has_unwanted(self):
        fake = FakeLidarr(albums=[{"foreignAlbumId": RG, "id": 9, "title": "First Love", "monitored": False}])
        msg = client(fake).request_album(RG)
        self.assertIn("already had First Love", msg)
        writes = [(c[0], c[1].split("/api/v1/")[1], c[3]) for c in fake.calls if c[0] != "GET"]
        self.assertEqual(writes, [("PUT", "album/monitor", {"albumIds": [9], "monitored": True}),
                                  ("POST", "command", {"name": "AlbumSearch", "albumIds": [9]})])

    def test_album_already_wanted_only_searches(self):
        fake = FakeLidarr(albums=[{"foreignAlbumId": RG, "id": 9, "title": "First Love", "monitored": True}])
        client(fake).request_album(RG)
        self.assertEqual([c[1].split("/api/v1/")[1] for c in fake.calls if c[0] != "GET"], ["command"])

    def test_cli(self):
        fake = FakeLidarr()
        real = lidarr.Lidarr.__init__

        def init(self, url=None, key=None, http=None):
            real(self, "http://lidarr:8686", "k3y", fake)
        lidarr.Lidarr.__init__ = init
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(lidarr.main(["status"]), 0)
                self.assertEqual(lidarr.main(["add-artist", ART]), 0)
                self.assertEqual(lidarr.main(["request-album", "nope"]), 1)
            self.assertIn("Lidarr 2.9.6, root folders: /music, /more", out.getvalue())
            self.assertIn("Added Hikaru Utada to Lidarr.", out.getvalue())
            self.assertIn("isn't a MusicBrainz release group id", out.getvalue())
        finally:
            lidarr.Lidarr.__init__ = real


if __name__ == "__main__":
    unittest.main()


class AlbumState(unittest.TestCase):
    """Step 2 (19 Dec 2026): what Lidarr is doing with an album sent to it."""

    def state(self, albums=(), queue=()):
        fake = FakeLidarr(albums=albums)
        inner = fake.__call__

        def http(method, url, key, body=None):
            if "/queue/details" in url:
                fake.calls.append((method, url, key, body))
                return 200, list(queue)
            return inner(method, url, key, body)
        return client(http).album_state(RG)

    def alb(self, files=0, total=10, monitored=True):
        return {"id": 5, "foreignAlbumId": RG, "monitored": monitored,
                "statistics": {"trackFileCount": files, "trackCount": total}}

    def test_states(self):
        self.assertEqual(self.state(), "none")
        self.assertEqual(self.state([self.alb(monitored=False)]), "unwanted")
        self.assertEqual(self.state([self.alb()]), "wanted")
        self.assertEqual(self.state([self.alb()], queue=[{"albumId": 5}]), "downloading")
        self.assertEqual(self.state([self.alb()], queue=[{"albumId": 6}]), "wanted")
        self.assertEqual(self.state([self.alb(files=3)]), "partial")
        self.assertEqual(self.state([self.alb(files=10)]), "done")
        for k in ("none", "unwanted", "wanted", "downloading", "partial", "done"):
            self.assertIn(k, lidarr.STATES)

    def test_bad_id(self):
        with self.assertRaises(lidarr.LidarrError):
            client(FakeLidarr()).album_state("nope")


class Switch(unittest.TestCase):
    def setUp(self):
        import tempfile
        from unittest import mock
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.cfg = Path(self.td.name) / "config.json"
        self.cfg.write_text('{"other": 1}', encoding="utf-8")
        p = mock.patch.object(lidarr, "_config_file", lambda: self.cfg)
        p.start()
        self.addCleanup(p.stop)

    def test_off_by_default_and_only_when_set_up(self):
        keys = ("http://lidarr:8686", "k")
        self.assertFalse(lidarr.switch_on(keys))
        self.assertTrue(lidarr.set_switch(True))
        self.assertFalse(lidarr.set_switch(True))
        self.assertTrue(lidarr.switch_on(keys))
        self.assertFalse(lidarr.switch_on(("", "")))          # no address or key: off whatever config.json says
        import json
        self.assertEqual(json.loads(self.cfg.read_text(encoding="utf-8")), {"other": 1, "lidarr_albums": True})
        self.assertTrue(lidarr.set_switch(False))
        self.assertFalse(lidarr.switch_on(keys))
