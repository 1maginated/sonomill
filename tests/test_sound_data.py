r"""sonomill/audio/sound_data.py (24 Dec 2026, roadmap 85): sound data on any computer. A small made-up model file, sounds made with
ffmpeg, temporary folders, nothing online.
    python -m unittest tests.test_sound_data -v
"""
import base64, hashlib, io, json, os, shutil, sqlite3, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

import _fixtures as F  # noqa: F401  (puts the repo on the import path)
import numpy as np

from sonomill.audio import embed_songs as es
from sonomill.audio import sound_data as D
from sonomill.core import sounddata
from sonomill.discovery import similar
from sonomill.ops import scheduler
from test_no_sound_data import Nightly

# An ONNX file with the real model's input and output names: each of the 64 bands, averaged over time.
TINY = base64.b64decode(
    "CAg6kwEKSgoOaW5wdXRfZmVhdHVyZXMSDGF1ZGlvX2VtYmVkcyIKUmVkdWNlTWVhbioNCgRheGVzQAFAAqABByoPCghrZWVwZGltcxgAoAECEgFnWiQKDmlucHV0X2Zl"
    "YXR1cmVzEhIKEAgBEgwKAAoCCAEKAAoCCEBiHAoMYXVkaW9fZW1iZWRzEgwKCggBEgYKAAoCCEBCBAoAEA0=")
try:
    import onnxruntime  # noqa: F401
    ORT = True
except Exception:
    ORT = False


class Picture(unittest.TestCase):
    def test_the_same_picture_as_the_models_own_program(self):
        """Numbers from transformers 5.27 ClapFeatureExtractor with laion/clap-htsat-unfused's settings."""
        t = np.arange(480000) / 48000
        y = (0.4 * np.sin(2 * np.pi * 440 * t) + 0.2 * np.sin(2 * np.pi * (200 + 300 * t) * t)).astype(np.float32)
        f = D.features(y)
        self.assertEqual((f.shape, f.dtype), ((1001, 64), np.float32))
        for i, j, want in ((0, 0, 15.639), (0, 20, -8.43), (100, 5, 14.501), (500, 8, 2.188), (500, 40, -52.744),
                           (1000, 63, -33.95), (777, 31, -85.575)):
            self.assertAlmostEqual(float(f[i, j]), want, delta=0.01, msg=(i, j))


class Folder(unittest.TestCase):
    """An AI folder and three songs of their own."""
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.t = Path(self._t.name)
        ai = self.t / "ai"
        ai.mkdir()
        for name, v in {"CACHE": ai / "embed-cache", "LOG": ai / "embed-songs.log", "LOCK": ai / "embed-songs.lock",
                        "STATUS": ai / "embed-status.json", "FAILS": ai / "embed-cache" / "full-failures.json"}.items():
            p = mock.patch.object(es, name, v)
            p.start(); self.addCleanup(p.stop)
        for p in (mock.patch.object(es._sp, "AI", ai), mock.patch.object(similar, "CACHE", ai / "embed-cache"),
                  mock.patch.object(es, "pipeline_busy", lambda: False), mock.patch.object(es, "mem_gib", lambda: (8.0, 8.0))):
            p.start(); self.addCleanup(p.stop)
        self.songs = {k: self.t / (k + ".mp3") for k in ("a", "b", "c")}
        p = mock.patch.object(D, "_songs", lambda: self.songs)
        p.start(); self.addCleanup(p.stop)
        self.asked = []

    def maker(self):
        def one(path):
            self.asked.append(Path(path).stem)
            if Path(path).stem == "b" and self.b_breaks:
                raise ValueError("clip too short")
            return np.full(4, ord(Path(path).stem[0]), dtype=np.float32)
        return one
    b_breaks = False

    def run_it(self, **kw):
        return D.run(maker=self.maker, log=lambda *a: None, **kw)


class Job(Folder):
    def test_every_song_once(self):
        r = self.run_it()
        self.assertEqual((r["state"], r["have"], r["made"], r["total"]), ("complete", 3, 3, 3))
        self.assertEqual(sorted(es.load_cache("clap_general")), ["a", "b", "c"])
        self.assertEqual(self.run_it()["made"], 0)
        self.assertEqual(self.asked, ["a", "b", "c"])
        self.assertFalse(es.LOCK.exists())

    def test_what_is_there_stays(self):
        es.CACHE.mkdir(parents=True)
        es.save_cache("clap_general", {"a": np.ones(4, np.float32), "gone": np.ones(4, np.float32)})
        self.run_it()
        self.assertEqual(self.asked, ["b", "c"])
        self.assertEqual(es.load_cache("clap_general")["a"].tolist(), [1, 1, 1, 1])

    def test_a_song_that_fails_is_noted_and_not_tried_each_hour(self):
        self.b_breaks = True
        r = self.run_it()
        self.assertEqual((r["state"], r["have"], r["failed"]), ("complete", 2, 1))
        self.run_it()
        self.assertEqual(self.asked.count("b"), 1)

    def test_a_round_ends_on_time_and_the_next_goes_on(self):
        r = self.run_it(limit=2)
        self.assertEqual((r["state"], r["have"]), ("more next time", 2))
        self.assertEqual(self.run_it(budget=-1)["have"], 3)

    def test_it_waits_for_others(self):
        with mock.patch.object(es, "pipeline_busy", lambda: True):
            self.assertIn("another heavy job", self.run_it()["state"])
        with mock.patch.object(es, "mem_gib", lambda: (0.5, 0.5)):
            self.assertIn("0.5 GB of memory", self.run_it()["state"])
        with mock.patch.object(es, "lock_is_live", lambda: True):
            self.assertIn("another program", self.run_it()["state"])
        self.assertEqual(self.asked, [])

    def test_what_is_missing_is_said(self):
        def maker():
            raise D.NotReady("the sound model could not be downloaded (offline)")
        r = D.run(maker=maker, log=lambda *a: None)
        self.assertTrue(r["problem"])
        self.assertIn("offline", D.status()["last"]["state"])
        self.assertFalse(es.LOCK.exists())

    def test_compare_writes_nothing(self):
        self.run_it()
        before = es.cache_file("clap_general").read_bytes()
        sims = D.compare(3, self.maker, lambda *a: None)
        self.assertEqual([round(s, 3) for s in sims], [1, 1, 1])
        self.assertEqual(es.cache_file("clap_general").read_bytes(), before)


class Download(Folder):
    def get(self, *bodies):
        got = iter(bodies)

        def urlopen(rq, timeout):
            b = next(got)
            if isinstance(b, Exception):
                raise b
            return io.BytesIO(b)
        with mock.patch.object(D.urllib.request, "urlopen", urlopen), mock.patch.object(D, "SIZE", 5), \
                mock.patch.object(D, "SHA256", hashlib.sha256(b"model").hexdigest()):
            return D.get_model(lambda *a: None)

    def test_only_the_expected_file_is_kept(self):
        with self.assertRaisesRegex(D.NotReady, "isn't the one expected"):
            self.get(b"wrong", b"also wrong and longer")
        self.assertEqual(list((self.t / "ai" / "models").iterdir()), [])
        self.assertEqual(self.get(OSError("404"), b"model").read_bytes(), b"model")
        self.assertEqual(self.get().read_bytes(), b"model")                    # there now: nothing is downloaded again

    def test_a_copy_of_your_own(self):
        with mock.patch.dict(os.environ, {D.ENV_MODEL: str(self.t / "nowhere.onnx")}), self.assertRaises(D.NotReady):
            D.get_model()


@unittest.skipUnless(shutil.which("ffmpeg") and ORT, "needs ffmpeg and onnxruntime")
class RealSound(Folder):
    def setUp(self):
        super().setUp()
        (self.t / "tiny.onnx").write_bytes(TINY)
        for (k, p), hz in zip(self.songs.items(), (200, 230, 6000)):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=%d:duration=12" % hz, "-b:a", "64k", str(p)], check=True)
        p = mock.patch.dict(os.environ, {D.ENV_MODEL: str(self.t / "tiny.onnx")})
        p.start(); self.addCleanup(p.stop)

    def test_from_song_to_vector(self):
        r = D.run(log=lambda *a: None)
        self.assertEqual((r["have"], r["failed"]), (3, 0))
        v = es.load_cache("clap_general")
        self.assertAlmostEqual(float(np.linalg.norm(v["a"])), 1, delta=0.05)     # each window has length 1 before the average
        self.assertGreater(float(v["a"] @ v["b"]), float(v["a"] @ v["c"]))      # 200 Hz is closer to 230 than to 6,000

    def test_previews_for_discovery(self):
        (self.t / "clips.json").write_text(json.dumps([str(self.songs["a"]), str(self.t / "missing.mp3")]), encoding="utf-8")
        with mock.patch("builtins.print"):
            D.clips(self.t / "clips.json", self.t / "out.npz")
        with np.load(self.t / "out.npz") as z:
            self.assertEqual(z["ids"].tolist(), ["a", "missing"])
            self.assertEqual([bool(np.isnan(x).any()) for x in z["clap_general"]], [False, True])


class Switch(Folder):
    def setUp(self):
        super().setUp()
        self.cfg = self.t / "config.json"
        self.cfg.write_text(json.dumps({"port": 1, "extras": {"tagger": True}}), encoding="utf-8")
        for p in (mock.patch("sonopaths.CONFIG_FILE", self.cfg), mock.patch.object(scheduler, "REQUEST_FILE", self.t / "job-request.json")):
            p.start(); self.addCleanup(p.stop)

    def test_on_and_off(self):
        self.assertFalse(D.status()["on"])
        self.assertEqual(sounddata.why(), sounddata.WHY)
        D.switch(True)
        self.assertEqual(json.loads(self.cfg.read_text()), {"port": 1, "extras": {"tagger": True, "sound_data": True}})
        self.assertTrue(D.status()["on"])
        self.assertEqual(scheduler.take_requests(self.t / "job-request.json"), ["sound-data"])     # it starts within a minute
        self.assertEqual(sounddata.why(), sounddata.SOON)
        D.switch(False)
        self.assertFalse(D.status()["on"])
        self.assertFalse((self.t / "job-request.json").exists())

    def test_the_panel(self):
        from dashboard.panels import sound_data as P
        ctx = mock.Mock(is_local=True)
        self.assertEqual(P.act("switch", {"on": True}, ctx)[0], 200)
        self.assertTrue(P.get()["data"]["on"])
        self.assertEqual(P.act("switch", {"on": "yes"}, ctx)[0], 400)
        self.assertEqual(P.act("switch", {"on": False}, mock.Mock(is_local=False, is_tailnet=False, proxied=False))[0], 403)
        self.assertTrue(P.get()["data"]["on"])

    def test_the_job_is_in_the_schedule_and_off(self):
        job = next(j for j in json.loads(Path(F.REPO, "schedule.default.json").read_text(encoding="utf-8"))["jobs"] if j["name"] == "sound-data")
        self.assertEqual((job["when"], job["steps"][0]["run"]), ("extras.sound_data", "sonomill.audio.sound_data"))
        self.assertIn("sound-data", scheduler.RUN_NOW)


class NewInstall(Nightly):
    """The nightly lists and Radio with sound data from this job alone (no MERT), on the real scripts."""
    def setUp(self):
        super().setUp()
        rng, main = np.random.default_rng(3), self.t / "music" / "library" / "Main Playlist"
        con = sqlite3.connect(self.t / "nd" / "navidrome.db")
        for i in range(30, 130):
            con.execute("insert into media_file(id, path, title, artist, duration, lyrics) values(?,?,?,?,200,'[]')",
                        ("nd%d" % i, "Main Playlist/vid%08d.mp3" % i, "Song %d" % i, "Artist %d" % (i % 7)))
        con.commit(); con.close()
        for i in range(130):
            (main / ("vid%08d.mp3" % i)).write_bytes(b"x")
        cache = self.t / "ai" / "embed-cache"
        cache.mkdir(parents=True)
        np.savez(cache / "full-clap_general.npz", ids=np.array(["vid%08d" % i for i in range(130)]),
                 vecs=rng.normal(size=(130, 512)).astype(np.float32))

    def test_no_step_of_the_nightly_job_fails(self):
        for module, args in (("sonomill.listening.digest", ()), ("sonomill.mixes.brain", ("--build",))):
            r = self.run_step(module, *args)
            self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-1500:])
        d = json.loads((self.t / "digest" / "digest.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(c["songs"] for c in d["clusters"]["clusters"]), 130)

    def test_radio(self):
        r = self.run_step("sonomill.mixes.radio", "--count", "20")
        self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-1500:])
        self.assertEqual(r.stdout.count("<- like: vid"), 20, r.stdout[-800:])

    def test_half_made_sound_data_is_not_ready_yet(self):
        f = self.t / "ai" / "embed-cache" / "full-clap_general.npz"
        with np.load(f) as z:
            ids, vecs = z["ids"][:60], z["vecs"][:60]
        np.savez(f, ids=ids, vecs=vecs)
        r = self.run_step("sonomill.mixes.brain", "--build")
        self.assertEqual(r.returncode, 3, r.stdout[-500:] + r.stderr[-1500:])
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
