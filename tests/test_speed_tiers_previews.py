"""speed-tiers.py --previews (11 Dec 2026): a slowed song whose original is not in the library is measured against
the original's 30-second preview clip from Deezer or iTunes, so more songs get a measured tier.
Nothing here calls the network, ffmpeg or a real library: the search, the download and the measurement are stubbed."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402

ST = load_script("sonomill/audio/speed_tiers.py", "speed_tiers_previews_under_test")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonomill.tags import songid  # noqa: E402

CLIP = "https://cdnt-preview.dzcdn.net/api/1/1/a/b/c/0/abc.mp3"
ROWS = [("id-orig", "Midnight Rain", "Some Artist", "orig000001", 3, 1, 200.0),
        ("id-edit", "Midnight Rain (slowed)", "Some Artist", "edit000001", 1, 2, 250.0),
        ("id-lone", "Far Away Lights (ultra slowed)", "Nobody", "lone000001", 0, 3, 230.0),
        ("id-plain", "Another Song", "Nobody", "plain00001", 0, 4, 180.0)]


class FakeMeasure:
    def __init__(self, result):
        self.result, self.calls = result, []

    def measure(self, edit, orig, **kw):
        self.calls.append((edit, orig, kw))
        assert os.path.exists(orig), "the clip is on disk while it is measured"
        return dict(self.result)


class Previews(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.jl = self.d / "speed-tiers.jsonl"
        self.files = {"edit000001": str(self.d / "edit.mp3"), "lone000001": str(self.d / "lone.mp3")}
        self.clips = []
        p = mock.patch.object(songid, "TIER_LFM_CACHE", self.d / "cache.json")
        p.start()
        self.addCleanup(p.stop)

    def fetch(self, url, dest):
        Path(dest).write_bytes(b"ID3 fake")
        self.clips.append(dest)
        return True

    def run_previews(self, found, result, done=None, budget=600, paired=("id-edit",)):
        sm = FakeMeasure(result)
        with mock.patch.object(songid, "external_original", side_effect=found) as ext:
            n = ST.measure_previews(ROWS, set(paired), done or {}, self.files, sm, songid, budget, 240, self.jl, fetch=self.fetch)
        recs = [json.loads(x) for x in self.jl.read_text(encoding="utf-8").splitlines()] if self.jl.exists() else []
        return n, recs, sm, ext

    def test_lone_edit_is_measured_against_the_preview_and_the_clip_is_deleted(self):
        found = lambda lib, p, cache, clock, preview=False: {
            "dur": 200.0, "src": "deezer", "preview": CLIP, "ref": "123", "title": "Far Away Lights", "artist": "Nobody"}
        n, recs, sm, ext = self.run_previews(found, {"factor": 0.81, "mode": "resample", "score": 0.62, "margin": 0.2})
        self.assertEqual(n, 1)
        # only the edit with no library original is looked up, and only previews count
        self.assertEqual([c.args[1]["id"] for c in ext.call_args_list], ["id-lone"])
        self.assertTrue(ext.call_args.kwargs["preview"])
        r = recs[0]
        self.assertEqual((r["edit_id"], r["orig_id"], r["src"]), ("id-lone", "preview:deezer:123", "preview"))
        self.assertEqual(r["factor"], 0.81)
        self.assertTrue(r["match"])
        self.assertEqual(sm.calls[0][0], self.files["lone000001"])
        self.assertEqual(sm.calls[0][2]["max_seconds"], 240)
        self.assertLess(sm.calls[0][2]["min_overlap"], 20)          # a clip is 30 s, so the overlap must fit inside it
        self.assertFalse(any(os.path.exists(c) for c in self.clips))
        # songid then reads it like any other audio measurement
        songid._tiers_cache.clear()
        self.assertEqual(songid.load_measured(self.jl), {"id-lone": 0.81})

    def test_unsure_result_is_kept_but_not_used(self):
        found = lambda *a, **k: {"dur": 200.0, "src": "itunes", "preview": CLIP, "ref": "9", "title": "x", "artist": "y"}
        _, recs, _, _ = self.run_previews(found, {"factor": 0.9, "mode": "resample", "score": 0.3, "margin": 0.02})
        self.assertFalse(recs[0]["match"])
        songid._tiers_cache.clear()
        self.assertEqual(songid.load_measured(self.jl), {})

    def test_no_preview_is_recorded_and_not_retried_for_a_month(self):
        _, recs, _, _ = self.run_previews(lambda *a, **k: None, {})
        self.assertEqual(recs[0]["orig_id"], "preview:none")
        done = {(r["edit_id"], r["orig_id"]): r for r in recs}
        n, _, _, ext = self.run_previews(lambda *a, **k: None, {}, done=done)
        self.assertEqual((n, ext.call_count), (0, 0))
        old = {k: dict(v, ts=int(time.time()) - 40 * 86400) for k, v in done.items()}
        _, _, _, ext = self.run_previews(lambda *a, **k: None, {}, done=old)
        self.assertEqual(ext.call_count, 1)

    def test_already_measured_against_a_preview_is_skipped(self):
        done = {("id-lone", "preview:deezer:1"): {"edit_id": "id-lone", "orig_id": "preview:deezer:1", "ts": int(time.time())}}
        n, _, _, ext = self.run_previews(lambda *a, **k: None, {}, done=done)
        self.assertEqual((n, ext.call_count), (0, 0))

    def test_budget_stops_before_the_next_song(self):
        n, recs, _, ext = self.run_previews(lambda *a, **k: None, {}, budget=0)
        self.assertEqual((n, ext.call_count, recs), (0, 0, []))

    def test_missing_edit_file(self):
        del self.files["lone000001"]
        found = lambda *a, **k: {"dur": 200.0, "src": "deezer", "preview": CLIP, "ref": "1", "title": "x", "artist": "y"}
        _, recs, sm, _ = self.run_previews(found, {})
        self.assertEqual(recs[0]["error"], "file not found")
        self.assertEqual(sm.calls, [])


class PreviewHosts(unittest.TestCase):
    def test_only_deezer_and_apple_media_hosts_over_https(self):
        self.assertTrue(songid.preview_ok(CLIP))
        self.assertTrue(songid.preview_ok("https://audio-ssl.itunes.apple.com/itunes-assets/AudioPreview/a.m4a"))
        for bad in ("http://cdnt-preview.dzcdn.net/a.mp3", "https://dzcdn.net.evil.example/a.mp3",
                    "https://user@cdnt-preview.dzcdn.net/a.mp3", "https://cdnt-preview.dzcdn.net:8443/a.mp3", "", None,
                    "file:///etc/passwd"):
            self.assertFalse(songid.preview_ok(bad), bad)

    def test_fetch_refuses_other_hosts_without_touching_the_network(self):
        with mock.patch("urllib.request.urlopen") as uo:
            self.assertFalse(ST.fetch_preview("https://example.com/a.mp3", str(Path(tempfile.mkdtemp()) / "c.mp3")))
            uo.assert_not_called()


class ExternalOriginal(unittest.TestCase):
    def test_preview_search_keeps_the_clip_and_skips_results_without_one(self):
        lib = songid.Library(ROWS)
        p = next(x for x in lib.items if x["id"] == "id-lone")
        q = "far away lights nobody"
        cache = {"deezer|preview|" + q: [["Far Away Lights (Slowed)", "Nobody", 260, CLIP, "7"],
                                         ["Far Away Lights", "Nobody", 200, "", "8"],
                                         ["Far Away Lights", "Nobody", 201, CLIP, "9"]]}
        with mock.patch("urllib.request.urlopen") as uo:
            got = songid.external_original(lib, p, cache, {"last": 0.0}, preview=True)
            uo.assert_not_called()
        self.assertEqual((got["ref"], got["dur"], got["preview"], got["src"]), ("9", 201.0, CLIP, "deezer"))

    def test_old_three_field_cache_rows_still_give_a_length(self):
        lib = songid.Library(ROWS)
        p = next(x for x in lib.items if x["id"] == "id-lone")
        cache = {"deezer|far away lights nobody": [["Far Away Lights", "Nobody", 200]]}
        with mock.patch("urllib.request.urlopen") as uo:
            self.assertEqual(songid._external_length(lib, p, cache, {"last": 0.0}), (200.0, "deezer"))
            uo.assert_not_called()


def _have(*mods):
    import importlib.util as u, shutil
    return shutil.which("ffmpeg") and all(u.find_spec(m) for m in mods)


@unittest.skipUnless(_have("numpy", "scipy"), "needs ffmpeg, numpy and scipy")
class RealClip(unittest.TestCase):
    def test_a_30_second_clip_from_mid_song_gives_the_speed(self):
        import subprocess
        SM = load_script("sonomill/audio/speed_match.py", "speed_match_previews_under_test")
        tmp = Path(tempfile.mkdtemp())
        o, e, clip = str(tmp / "o.wav"), str(tmp / "e.wav"), str(tmp / "clip.wav")
        tone = "aevalsrc=0.4*sin(2*PI*(180+40*mod(floor(t/1.5)\\,7))*t)*(0.5+0.5*sin(2*PI*0.9*t)):s=44100:d=120"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", tone, o], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", o, "-af", "asetrate=35280,aresample=44100", e], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "45", "-t", "30", "-i", o, clip], check=True)
        m = SM.measure(e, clip, modes=("resample",), min_overlap=12.0, max_seconds=240)
        self.assertAlmostEqual(m["factor"], 0.80, delta=0.015)


if __name__ == "__main__":
    unittest.main()
