"""Sonomill answers the Bridge plugin's similar-songs requests (roadmap 51 step 1)."""
import io
import json
import sys
import tempfile
import threading
import time
import unittest
from email.message import Message
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.listening import listen_receiver as lr  # noqa: E402
from sonomill.audio import similar_service as ss  # noqa: E402


def unit(*v):
    v = np.array(v, dtype=np.float32)
    return v / np.linalg.norm(v)


def snapshot():
    """Library 1 (the owner) has six songs, library 2 (another listener) has a copy of the closest one and one more."""
    vecs = {
        "a1": unit(1, 0, 0), "a2": unit(0.95, 0.2, 0), "a3": unit(0.9, 0, 0.3),      # album A, artist X
        "b1": unit(0.8, 0.5, 0), "b2": unit(0, 1, 0), "b3": unit(0, 0.2, 1),         # artist Y
        "c1": unit(0.99, 0.1, 0),                                                    # only in library 2
    }
    keys = sorted(vecs)
    mat = np.stack([vecs[k] for k in keys])
    songs = {
        "nd-a1": ("a1", 1, "alb-A", "art-X", "song a1", "x"),
        "nd-a2": ("a2", 1, "alb-A", "art-X", "song a2", "x"),
        "nd-a3": ("a3", 1, "alb-A", "art-X", "song a3", "x"),
        "nd-b1": ("b1", 1, "alb-B", "art-Y", "song b1", "y"),
        "nd-b2": ("b2", 1, "alb-B", "art-Y", "song b2", "y"),
        "nd-b3": ("b3", 1, "alb-B", "art-Y", "song b3", "y"),
        "nd2-a2": ("a2", 2, "alb2-A", "art2-X", "song a2", "x"),
        "nd2-c1": ("c1", 2, "alb2-C", "art2-Z", "song c1", "z"),
        "nd-novec": ("zz", 1, "alb-B", "art-Y", "no vector", "y"),
        "nd-alone": ("zy", 1, "alb-Z", "art-Z", "alone", "z"),
    }
    return ss.Snapshot(keys, mat, {}, songs)


def ids(out):
    return [s["id"] for s in out["songs"]]


class AnswerTest(unittest.TestCase):
    def setUp(self):
        self.snap = snapshot()

    def test_track_gets_nearest_songs_in_its_own_library_by_navidrome_id(self):
        out = ss.answer({"kind": "track", "count": 3, "seed": {"id": "nd-a1"}}, self.snap)
        self.assertEqual(ids(out), ["nd-a2", "nd-a3", "nd-b1"])
        self.assertNotIn("nd2-c1", ids(out))                  # closest by sound, but another listener's library
        for s in out["songs"]:
            self.assertTrue(0 < s["similarity"] <= 1)
        self.assertGreater(out["songs"][0]["similarity"], out["songs"][-1]["similarity"])

    def test_other_library_seed_answers_from_that_library_only(self):
        out = ss.answer({"kind": "track", "count": 5, "seed": {"id": "nd2-a2"}}, self.snap)
        self.assertEqual(ids(out), ["nd2-c1"])

    def test_tempo_filter_applies_when_enough_songs_pass(self):
        # a1 is 120 BPM: a2 (240, double tempo) and b2 (121) pass; a3 (90) and b1 (100) do not
        self.snap.bpm.update({"a1": 120, "a2": 240, "a3": 90, "b1": 100, "b2": 121})
        out = ss.answer({"kind": "track", "count": 2, "seed": {"id": "nd-a1"}}, self.snap)
        self.assertEqual(ids(out), ["nd-a2", "nd-b2"])
        # b3 has no tempo, so it passes too: three songs pass, enough for three
        out = ss.answer({"kind": "track", "count": 3, "seed": {"id": "nd-a1"}}, self.snap)
        self.assertEqual(ids(out), ["nd-a2", "nd-b2", "nd-b3"])
        # four asked, only three pass: the filter is dropped rather than giving a short mix
        out = ss.answer({"kind": "track", "count": 4, "seed": {"id": "nd-a1"}}, self.snap)
        self.assertEqual(ids(out), ["nd-a2", "nd-a3", "nd-b1", "nd-b2"])

    def test_album_mix_leaves_the_album_out(self):
        out = ss.answer({"kind": "album", "count": 3, "seed": {"id": "alb-A"}}, self.snap)
        self.assertEqual(ids(out)[0], "nd-b1")
        self.assertFalse({"nd-a1", "nd-a2", "nd-a3"} & set(ids(out)))

    def test_artist_mix_keeps_at_most_half_by_that_artist(self):
        out = ss.answer({"kind": "artist", "count": 4, "seed": {"id": "art-X"}}, self.snap)
        got = ids(out)
        self.assertEqual(len(got), 4)
        self.assertEqual(len([i for i in got if i.startswith("nd-a")]), 2)

    def test_song_path_walks_from_start_to_end(self):
        out = ss.answer({"kind": "sonic_path", "count": 2, "seed": {"id": "nd-a1"}, "end": {"id": "nd-b2"}}, self.snap)
        got = ids(out)
        self.assertEqual(len(got), 2)
        self.assertNotIn("nd-a1", got)
        self.assertNotIn("nd-b2", got)
        self.assertIn("nd-b1", got)                            # halfway between a1 and b2

    def test_path_across_libraries_has_no_answer(self):
        out = ss.answer({"kind": "sonic_path", "count": 2, "seed": {"id": "nd-a1"}, "end": {"id": "nd2-c1"}}, self.snap)
        self.assertEqual(out, {"songs": []})

    def test_seed_by_name_and_artist(self):
        out = ss.answer({"kind": "sonic_similar", "count": 1, "seed": {"name": "Song A1", "artist": "X"}}, self.snap)
        self.assertEqual(ids(out), ["nd-a2"])

    def test_a_song_without_sound_data_still_gets_a_full_mix(self):
        """A short answer sends Navidrome to Deezer and Last.fm: seconds of waiting, and the song in its own mix (25 Dec 2026)."""
        self.snap.songs.update({"nd-amv": ("zx", 1, "alb-Z", "art-Q", "can you feel it - amv", "q"), "nd-genre": ("zw", 1, "alb-Z", "art-W", "thing", "w"),
                                "nd2-genre": ("zv", 2, "alb2-Z", "art2-W", "thing", "w")})
        self.snap.songs["nd-b2"] = ("b2", 1, "alb-B", "art-Y", "can you feel it", "y")
        self.snap.genres = {"zw": ["Rock"], "zv": ["Rock"], "b3": ["Rock"], "a1": ["Rock", "Pop"], "c1": ["Jazz"], "zy": ["Polka"]}
        for seed, first in (("nd-novec", "nd-b2"),                      # like the other songs of its artist, b1, b2 and b3
                            ("nd-amv", "nd-b2"),                        # like the other version of the song
                            ("nd-genre", "nd-b3")):                     # like the song with the same genres
            with self.subTest(seed):
                got = ids(ss.answer({"kind": "track", "count": 6, "seed": {"id": seed}}, self.snap))
                self.assertEqual((got[0], len(got), len(set(got))), (first, 6, 6))
                self.assertNotIn(seed, got)
                self.assertFalse([i for i in got if i.startswith("nd2")])       # never another listener's library
        self.assertEqual(ids(ss.answer({"kind": "track", "count": 6, "seed": {"id": "nd2-genre"}}, self.snap)), [])

    def test_no_opinion_cases(self):
        for req in ({"kind": "track", "seed": {"id": "unknown"}},
                    {"kind": "track", "seed": {"id": "nd-alone"}},          # no vector yet, and nothing else is known about it
                    {"kind": "mood", "seed": {"id": "nd-a1"}},
                    {"kind": "album", "seed": {}},
                    "not a dict"):
            self.assertEqual(ss.answer(req, self.snap), {"songs": []})
        self.assertEqual(ss.answer({"kind": "track", "seed": {"id": "nd-a1"}}, None), {"songs": []})

    def test_count_is_capped(self):
        out = ss.answer({"kind": "track", "count": 10_000, "seed": {"id": "nd-a1"}}, self.snap)
        self.assertEqual(len(out["songs"]), 5)                 # every other song of library 1 that has a vector
        out = ss.answer({"kind": "track", "count": "x", "seed": {"id": "nd-a1"}}, self.snap)
        self.assertEqual(len(out["songs"]), 5)

    def test_blend_matches_similar_py_weighted_cosine(self):
        rng = np.random.default_rng(1)
        A = rng.normal(size=(5, 4)); A /= np.linalg.norm(A, axis=1, keepdims=True)
        B = rng.normal(size=(5, 3)); B /= np.linalg.norm(B, axis=1, keepdims=True)
        X = ss.blend(list("abcde"), {"m1": A, "m2": B}, {"m1": 0.5, "m2": 0.5})
        want = 0.5 * (A @ A[0]) + 0.5 * (B @ B[0])
        np.testing.assert_allclose(X @ X[0], want, atol=1e-5)


class IndexTest(unittest.TestCase):
    def test_get_never_waits_and_reloads_in_the_background(self):
        gate, calls = threading.Event(), []

        def load():
            calls.append(1)
            gate.wait(5)
            return snapshot()

        idx = ss.Index(load=load, reload_sec=3600)
        self.assertIsNone(idx.get())                            # first call starts the load and answers at once
        self.assertTrue(idx.status()["loading"])
        self.assertIsNone(idx.get())                            # a second call doesn't start another load
        gate.set()
        for _ in range(100):
            if idx.get() is not None:
                break
            time.sleep(0.02)
        self.assertIsNotNone(idx.get())
        self.assertEqual(len(calls), 1)
        self.assertTrue(idx.status()["ready"])

    def test_failed_load_keeps_the_old_snapshot(self):
        state = {"fail": False}

        def load():
            if state["fail"]:
                raise OSError("database is locked")
            return snapshot()

        idx = ss.Index(load=load, reload_sec=3600)
        idx.refresh(wait=True)
        first = idx.get()
        state["fail"] = True
        idx.refresh(wait=True)
        self.assertIs(idx._snap, first)
        self.assertIn("database is locked", idx.status()["error"])


class FakeConn:
    def gettimeout(self):
        return None

    def settimeout(self, t):
        pass


def handler(path, body, token):
    h = lr.H.__new__(lr.H)
    h.command, h.path, h.request_version, h.requestline = "POST", path, "HTTP/1.1", "POST %s HTTP/1.1" % path
    h.client_address = ("127.0.0.1", 0)
    msg = Message()
    msg["Authorization"] = "Token " + token
    msg["Content-Length"] = str(len(body))
    h.headers = msg
    h.rfile, h.wfile, h.connection = io.BytesIO(body), io.BytesIO(), FakeConn()
    return h


class ReceiverTest(unittest.TestCase):
    def setUp(self):
        self.saved = {k: (dict(v) if isinstance(v, dict) else v) for k, v in lr.STATE.items()}
        lr.STATE["plugin_token"] = "plug"
        idx = ss.Index(load=snapshot)
        idx.refresh(wait=True)
        lr.STATE["similar"] = idx
        lr.STATE["similar_stats"] = {"requests": 0, "answered": 0}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lr.STATE["instant_mix"] = self.mix = Path(tmp.name) / "digest" / "instant-mix.json"

    def tearDown(self):
        lr.STATE.clear()
        lr.STATE.update(self.saved)

    def reply(self, h):
        raw = h.wfile.getvalue()
        code = int(raw.split(b" ", 2)[1])
        return code, json.loads(raw.split(b"\r\n\r\n", 1)[1] or b"{}")

    def test_similar_answers_with_the_plugin_token(self):
        body = json.dumps({"kind": "track", "count": 2, "seed": {"id": "nd-a1"}, "user_hint": "admin",
                           "source": "sonomill-navidrome-plugin"}).encode()
        for path in ("/similar", "/plugin/similar", "/listen/similar"):
            h = handler(path, body, "plug")
            h.do_POST()
            code, out = self.reply(h)
            self.assertEqual(code, 200, path)
            self.assertEqual(ids(out), ["nd-a2", "nd-a3"])
        self.assertEqual(lr.STATE["similar_stats"], {"requests": 3, "answered": 3})
        d = json.loads(self.mix.read_text(encoding="utf-8"))
        self.assertEqual((d["asked"], d["songs"]), (d["answered"], 2))

    def test_what_shows_that_navidrome_asks(self):
        lr.note_instant_mix("sonic_path", 5, now=10)
        self.assertFalse(self.mix.exists(), "Song Path works without the agents, so it proves nothing")
        lr.note_instant_mix("artist", 9, now=20)
        lr.note_instant_mix("track", 0, now=30)
        self.assertEqual(json.loads(self.mix.read_text(encoding="utf-8")), {"asked": 30, "answered": 20, "songs": 9})

    def test_similar_refuses_other_tokens_and_reads_the_body(self):
        body = json.dumps({"kind": "track", "seed": {"id": "nd-a1"}}).encode()
        h = handler("/similar", body, "web-scrobbler-token")
        h.do_POST()
        self.assertEqual(self.reply(h)[0], 401)
        self.assertEqual(h.rfile.tell(), len(body))

    def test_bad_body_is_400_and_broken_index_is_no_opinion(self):
        h = handler("/similar", b"[1, 2]", "plug")
        h.do_POST()
        self.assertEqual(self.reply(h)[0], 400)

        class Broken:
            def get(self):
                raise RuntimeError("boom")

        lr.STATE["similar"] = Broken()
        h = handler("/similar", json.dumps({"kind": "track", "seed": {"id": "nd-a1"}}).encode(), "plug")
        h.do_POST()
        self.assertEqual(self.reply(h), (200, {"songs": []}))


class LoadTest(unittest.TestCase):
    def test_load_reads_vectors_tempo_and_the_song_table(self):
        import sqlite3
        from unittest import mock
        from sonomill.core import ndread
        from sonomill.discovery import similar
        con = sqlite3.connect(":memory:")
        con.execute("create table media_file (id, path, library_id, album_id, artist_id, title, artist)")
        con.executemany("insert into media_file values (?,?,?,?,?,?,?)", [
            ("n1", "FULL PLAYLIST V2/dQw4w9WgXcQ.mp3", 1, "al", "ar", " Song One ", "Someone"),
            ("n2", "FULL PLAYLIST V2/abcdefghijk.mp3", 1, "al", "ar", "Song Two", "Someone"),
            ("n3", "Some Band/Album/01 Intro.flac", 1, "al2", "ar2", "Intro", "Some Band")])
        A = np.eye(3, dtype=np.float32)
        with mock.patch.object(similar, "pick_models", return_value=({"clap_general": 1.0}, "vectors: test")), \
                mock.patch.object(similar, "build", return_value=(["abcdefghijk", "dQw4w9WgXcQ", "zzz"], {"clap_general": A})), \
                mock.patch.object(similar, "read_jsonl", return_value={"dQw4w9WgXcQ": {"bpm": "128"}, "x": {"bpm": "?"}}), \
                mock.patch.object(ndread, "connect", return_value=con):
            snap = ss.load_snapshot()
        self.assertEqual(snap.songs["n1"][:2], ("dQw4w9WgXcQ", 1))
        self.assertEqual(snap.songs["n1"][4], "song one")
        self.assertTrue(snap.songs["n3"][0].startswith("f-"))
        self.assertEqual(snap.bpm, {"dQw4w9WgXcQ": 128.0})
        self.assertEqual(snap.by_key[(1, "abcdefghijk")], "n2")
        out = ss.answer({"kind": "track", "count": 5, "seed": {"id": "n1"}}, snap)
        self.assertEqual(ids(out), ["n2"])                    # n3 has no vector

    def test_a_song_whose_file_is_gone_is_not_offered(self):
        """Navidrome keeps its row, marked missing, and drops it from an answer. The answer is then too short, and it asks elsewhere."""
        import sqlite3
        from unittest import mock
        from sonomill.core import ndread
        from sonomill.discovery import similar
        con = sqlite3.connect(":memory:")
        con.execute("create table media_file (id, path, library_id, album_id, artist_id, title, artist, missing)")
        con.executemany("insert into media_file values (?,?,1,'al','ar',?,'Someone',?)", [
            ("old", "Old folder/dQw4w9WgXcQ.mp3", "One", 1), ("n1", "New folder/dQw4w9WgXcQ.mp3", "One", 0), ("n2", "New folder/abcdefghijk.mp3", "Two", 0),
            ("gone", "New folder/ABCDEFGHIJK.mp3", "Three", True)])
        with mock.patch.object(similar, "pick_models", return_value=({"m": 1.0}, "")), mock.patch.object(similar, "read_jsonl", return_value={}), \
                mock.patch.object(similar, "build", return_value=(["ABCDEFGHIJK", "abcdefghijk", "dQw4w9WgXcQ"], {"m": np.eye(3, dtype=np.float32)})), \
                mock.patch.object(ndread, "connect", return_value=con):
            snap = ss.load_snapshot()
        self.assertEqual(set(snap.songs), {"n1", "n2"})
        self.assertEqual(ids(ss.answer({"kind": "track", "count": 5, "seed": {"id": "n2"}}, snap)), ["n1"])       # not its old row


if __name__ == "__main__":
    unittest.main()
