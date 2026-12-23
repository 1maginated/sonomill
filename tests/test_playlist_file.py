r"""Playlists from a file (roadmap item 52, 23 Dec 2026): sonoweb/playlistfile.py, static/playlistfile.js and the reader in
sonomill/ops/playlist_sync.py. No network: the YouTube Music search is a fake. The files here are made up.
    python -m unittest tests.test_playlist_file -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sonomill.fetch import sources  # noqa: E402
from sonomill.ops import playlist_sync as ps  # noqa: E402
from sonoweb import mydash, playlistfile as pf  # noqa: E402
import test_mydash  # noqa: E402

CFG = {"self_sources": True, "playlist_files": True, "max_sources": 3}
ROAD = {"name": "Road: trip", "from": "spotify", "tracks": [["Tide", "Blue Hour", "Sea", 0], ["Moth", "Lamp", "", 0]]}
VIDS = {"Tide Blue Hour": "aaaaaaaaaa1", "Moth Lamp": "aaaaaaaaaa2"}


def search(q, n):
    return [{"ext_id": VIDS[q], "artist": q.split()[0], "title": q.split(" ", 1)[1], "duration": 200}] if q in VIDS else []


class Files(test_mydash.HomeTemp):
    def setUp(self):
        super().setUp()
        ps._file_budget.update(t=0.0, n=0)
        for p in (mock.patch.object(sources, "SOURCES_DIR", self.tmp / "sources"),
                  mock.patch.object(mydash, "_srcmod", lambda: sources), mock.patch.object(sources, "_on_disk", lambda v: False)):
            p.start(); self.addCleanup(p.stop)

    def read(self, sid):
        return sources.FilePlaylist("file:u7/" + sid).read()

    def test_add_read_and_the_card(self):
        self.assertTrue(pf.save("u7", [ROAD], CFG).startswith("Added 1 playlist."))
        src = self.rec("u7")["sources"][-1]
        self.assertEqual((src["platform"], src["id"], src["name"]), ("file", "p2", "Road trip"))
        self.assertEqual(json.loads(self.usec.read_text(encoding="utf-8"))["u7"]["sources"]["p2"], "file:u7/p2")
        card = mydash.sources("u7")[-1]
        self.assertEqual((card["platform_name"], card["state"]), ("Spotify's file", "waiting"))
        with mock.patch.object(ps, "_ytm_search", search):
            ids, playable, note = self.read("p2")
        self.assertEqual(ids, ["aaaaaaaaaa1", "aaaaaaaaaa2"])
        card = mydash.sources("u7")[-1]
        self.assertEqual(card["state"], "ok")
        self.assertIn("2 songs, added", card["text"]); self.assertIn("2 found on YouTube Music.", card["text"])

    def test_a_newer_file_updates_the_same_playlist(self):
        pf.save("u7", [ROAD], CFG)
        msg = pf.save("u7", [dict(ROAD, tracks=ROAD["tracks"][:1])], CFG)
        self.assertTrue(msg.startswith("Updated 1."))
        self.assertEqual(len(self.rec("u7")["sources"]), 2)
        with mock.patch.object(ps, "_ytm_search", search):
            self.assertEqual(self.read("p2")[0], ["aaaaaaaaaa1"])

    def test_refusals_write_nothing(self):
        before = self.ucfg.read_text(encoding="utf-8")
        for lists, cfg in (([ROAD], dict(CFG, playlist_files=False)), ([ROAD], dict(CFG, self_sources=False)), ([], CFG), ("x", CFG),
                           ([dict(ROAD, tracks=[["", "x"], [1, 2], "z"])], CFG), ([dict(ROAD, name="Lis main")], CFG),
                           ([dict(ROAD, name="n%d" % i) for i in range(3)], CFG)):
            with self.assertRaises(ValueError):
                pf.save("u7", lists, cfg)
        self.assertEqual(self.ucfg.read_text(encoding="utf-8"), before)
        self.assertFalse((self.tmp / "sources").exists())

    def test_removing_deletes_the_names(self):
        pf.save("u7", [ROAD], CFG)
        f = sources.tracks_file("u7", "p2")
        self.assertTrue(f.exists())
        mydash.remove_source("u7", "p2")
        self.assertFalse(f.exists())

    def test_one_run_shares_its_lookups_over_all_files(self):
        pf.save("u7", [ROAD, dict(ROAD, name="Other", tracks=[["Far", "Wave", "", 0]])], CFG)
        asked = []
        with mock.patch.object(ps, "_ytm_search", lambda q, n: asked.append(q) or []), mock.patch.object(ps, "NEW_LOOKUPS_PER_READ", 2):
            self.read("p2"); self.read("p3")
        self.assertEqual(len(asked), 2)
        self.assertIn("1 still to look up", mydash.sources("u7")[-1]["text"])

    def test_a_made_up_link_reads_nothing(self):
        for bad in ("file:../x", "file:u7", "https://x", None):
            self.assertEqual(sources.FilePlaylist(bad).read()[0], [])


class Upload(test_mydash.HomeServerTest):
    def runTest(self):
        pass

    def test_needs_a_login(self):
        st, _d, _h = self.call("POST", "/api/home/playlist-file", {"lists": [ROAD]})
        self.assertEqual(st, 401)


for _n in [n for n in dir(test_mydash.HomeServerTest) if n.startswith("test_")]:
    setattr(Upload, _n, None)                     # only the fixture is wanted here, not its tests again


class Page(unittest.TestCase):
    def read(self, name, text):
        js = (ROOT / "sonoweb" / "static" / "playlistfile.js").read_text(encoding="utf-8")
        script = "const window = {};\n%s\ntry { console.log(JSON.stringify(window.SonoPlaylistFile._read(%s, %s))); } catch (e) { console.log(JSON.stringify(e.message)); }" % (
            js, json.dumps(name), json.dumps(text))
        r = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_spotify_files(self):
        d = {"playlists": [{"name": "Road", "collaborators": ["someone"], "items": [
            {"track": {"trackName": "Blue Hour", "artistName": "Tide", "albumName": "Sea", "trackUri": "x"}, "episode": None, "localTrack": None},
            {"track": None, "episode": {"episodeName": "Talk"}}]}, {"name": "Empty", "items": []}]}
        self.assertEqual(self.read("Playlist1.json", json.dumps(d)),
                         [{"name": "Road", "from": "spotify", "tracks": [["Tide", "Blue Hour", "Sea", 0]]}])
        lib = {"tracks": [{"artist": "Tide", "album": "Sea", "track": "Low", "uri": "x"}], "bannedTracks": []}
        self.assertEqual(self.read("YourLibrary.json", json.dumps(lib))[0]["name"], "Liked Songs")

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_csv_files(self):
        a = 'Track name,Artist name,Album,Playlist name,Type\r\n"Hello, ""you""",Tide,Sea,Road,Playlist\r\nLamp,Moth,,Night,Playlist\r\n'
        got = self.read("My library.csv", a)
        self.assertEqual([(g["name"], g["tracks"]) for g in got],
                         [("Road", [["Tide", 'Hello, "you"', "Sea", 0]]), ("Night", [["Moth", "Lamp", "", 0]])])
        b = '\ufeff"Track URI","Track Name","Artist URI(s)","Artist Name(s)","Album Name","Track Duration (ms)"\n"u","Low","v","Tide;Moth","Sea","201000"'
        self.assertEqual(self.read("road_trip.csv", b), [{"name": "road trip", "from": "csv", "tracks": [["Tide, Moth", "Low", "Sea", 201]]}])
        self.assertEqual(self.read("x.csv", "a,b\n1,2\n"), [])
        self.assertIn("unzip", self.read("my_spotify_data.zip", ""))


if __name__ == "__main__":
    unittest.main()
