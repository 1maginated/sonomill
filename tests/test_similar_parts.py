"""Roadmap 76 step 2: extra reasons for a similar song, and the score that says which ones help. Made-up songs, no server.
    python -m unittest tests.test_similar_parts -v
"""
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.audio import similar_parts as P, similar_score as S, similar_service as service  # noqa: E402

START = datetime(2026, 12, 1, 12).timestamp()
# key: (title, artist, album); by sound each one is a little further from s0 than the one before
SONGS = {
    "s0": ("night drive", "ann", "one"), "s1": ("night drive (slowed)", "ann", "two"), "s2": ("rain", "ann", "one"),
    "s3": ("sun", "ann", "one"), "s4": ("moon (sped up)", "bob", "three"), "s5": ("stars nightcore", "bob", "four"),
    "s6": ("sea (instrumental)", "cat", "five"), "s7": ("sand", "[unknown artist]", "six"), "s8": ("hours of rain", "dan", "seven"),
    "s9": ("wind (slowed)", "eve", "eight"),
}


def snapshot():
    angle = np.linspace(0, 1.4, len(SONGS))
    mat = np.stack([np.cos(angle), np.sin(angle)], axis=1)
    songs = {"nd-" + k: (k, 1, "al-" + al, "ar-" + ar, t, ar) for k, (t, ar, al) in SONGS.items()}
    return service.Snapshot(list(SONGS), mat, {}, songs)


def facts(snap, **kw):
    return P.Facts(snap, service._in_library(snap, 1), **kw)


def order(parts, seed="s0", n=20, habits=None, **kw):
    snap = snapshot()
    rows = service._in_library(snap, 1)
    use = P.Use(facts(snap, **kw), parts, [snap.pos[seed]], habits)
    return [snap.keys[r] for r in service.ranking(snap, "nd-" + seed, rows, n, use)]


class Lifts(unittest.TestCase):
    def test_genre(self):
        g = {"s0": ["Rock", "Pop"], "s8": ["Pop", "Rock"], "s1": ["Jazz"]}
        got = order((("genre", 9.0),), genres=g)
        self.assertEqual((got[0], got[-1]), ("s8", "s1"))                             # songs without a genre stay in between
        self.assertEqual(order((("genre", 5.0),), genres={"s1": ["Jazz"]}), order(()))  # nothing known about the song itself

    def test_kind(self):
        self.assertEqual(order((("kind", 9.0),), "s1")[0], "s9")
        self.assertEqual(order((("kind", 9.0),), "s4")[0], "s5")                      # sped up and nightcore are one kind
        self.assertEqual(set(order((("kind", 9.0),))[-4:]), {"s1", "s4", "s5", "s9"})

    def test_voice(self):
        got = order((("voice", 9.0),), voices={"s0": True, "s9": True, "s1": False})
        self.assertEqual((got[0], set(got[-2:])), ("s9", {"s1", "s6"}))               # s6 says so in its title
        self.assertEqual(order((("voice", 9.0),), voices={"s9": True}), order(()))

    def test_habits(self):
        self.assertEqual(order((("together", 9.0),), habits={"together": {"s0": {"s8": 2, "s1": -1, "gone": 5}}})[0], "s8")
        self.assertEqual(order((("together", 9.0),), habits={"together": {"s0": {"s1": -1}}})[-1], "s1")
        self.assertEqual(order((("skips", 9.0),), habits={"skips": {"s1": 1.0}})[-1], "s1")

    def test_a_weak_lift_moves_songs_less(self):
        g = {"s0": ["Rock"], "s4": ["Rock"], "s1": ["Pop"], "s2": ["Pop"], "s3": ["Pop"]}
        place = [order((("genre", x),), genres=g).index("s4") for x in (0.01, P.SOME, P.MORE)]
        self.assertEqual(place, sorted(place, reverse=True))
        self.assertGreater(place[0], place[-1])


class Lists(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(order((("versions", 1),))[-1], "s1")                         # a slowed copy of the song itself
        got = order((("versions", 1),), "s9")
        self.assertEqual(got[-1], "s1" if got.index("s0") < got.index("s1") else "s0")
        self.assertEqual(sorted(got), sorted(set(SONGS) - {"s9"}))                    # nothing is lost

    def test_no_mixes(self):
        self.assertEqual(order((("no-mixes", 1),), mixes={"s1"})[-1], "s1")
        self.assertEqual(order((("no-mixes", 1),), mixes={"s0", "s1"})[0], "s1")      # started from a mix: mixes are fine

    def test_most_by_one_artist_and_from_one_album(self):
        self.assertEqual(order((("artist", 1),), n=7)[:3], ["s1", "s2", "s4"])        # 2 of 7
        self.assertEqual(order((("album", 1),), n=5)[:3], ["s1", "s2", "s4"])         # s2 and s3 are on one album
        self.assertEqual(order((("artist", 1),), n=9)[-1], "s3")                      # not enough others: still a full list
        f = facts(snapshot())
        self.assertEqual((f.artists[7], f.artists[0] == f.artists[1]), (-1, True))    # an unknown artist isn't one artist

    def test_a_playlist_name_is_not_an_album(self):
        n = P.NOT_AN_ALBUM + 1
        snap = service.Snapshot(["k%d" % i for i in range(n)], np.eye(n), {},
                                {"n%d" % i: ("k%d" % i, 1, "same", "a%d" % i, "song %d" % i, "x%d" % i) for i in range(n)})
        self.assertTrue((facts(snap).albums == -1).all())

    def test_an_artist_mix_keeps_its_artist(self):
        snap = snapshot()
        f, seeds = facts(snap), [0, 1, 2, 3]
        rows = list(range(10))
        self.assertEqual(f.arrange(rows, seeds, 5, (("artist", 1), ("versions", 1)), own=True)[:4], [0, 2, 3, 4])


class InstantMix(unittest.TestCase):
    def ask(self, snap, **kw):
        return service.answer(dict({"kind": "track", "count": 9, "seed": {"id": "nd-s0"}}, **kw), snap)["songs"]

    def test_only_what_the_score_was_sure_of_is_on(self):
        self.assertEqual(P.ON, (("genre", P.MORE),))                                  # the server's score of 24 Dec 2026
        self.assertFalse({p for p, _s in P.ON} & set(P.LISTENER))                     # Instant Mix can't tell who is asking

    def test_shared_genres_come_first_and_unknown_ones_change_nothing(self):
        snap = snapshot()
        before = self.ask(snap)
        with mock.patch.object(P, "known_genres", return_value={}):
            snap.facts = P.load(snap, P.ON)
            self.assertEqual(self.ask(snap), before)                                  # a library without genres stays as it was
        with mock.patch.object(P, "known_genres", return_value={"s0": ["Rock"], "s4": ["Rock"], "s1": ["Pop"], "s2": ["Pop"], "s3": ["Pop"]}):
            snap.facts = P.load(snap, P.ON)
            self.assertEqual(self.ask(snap)[0]["id"], "nd-s4")

    def test_loading_reads_only_what_is_used(self):
        with mock.patch.object(P, "known_genres", return_value={"s0": ["Rock"]}), mock.patch.object(P, "known_voices") as voices, \
                mock.patch("sonomill.tags.songid.families") as versions:
            snap = snapshot()
            snap.facts = P.load(snap, P.ON)
            self.assertTrue(self.ask(snap))
        voices.assert_not_called()
        versions.assert_not_called()                                                  # slow on a big library, and a request would wait for it

    def test_genres_that_cannot_be_read_leave_the_sound(self):
        from sonomill.core import ndread
        from sonomill.discovery import similar
        con = mock.Mock()
        con.execute.return_value.fetchall.return_value = [("n%d" % i, "FULL PLAYLIST V2/aaaaaaaaaa%d.mp3" % i, 1, "al", "ar", "t%d" % i, "x") for i in range(3)]
        with mock.patch.object(similar, "pick_models", return_value=({"clap_general": 1.0}, "vectors")), \
                mock.patch.object(similar, "build", return_value=(["aaaaaaaaaa%d" % i for i in range(3)], {"clap_general": np.eye(3, dtype=np.float32)})), \
                mock.patch.object(similar, "read_jsonl", return_value={}), mock.patch.object(ndread, "connect", return_value=con), \
                mock.patch.object(P, "known_genres", side_effect=OSError("locked")):
            snap = service.load_snapshot()
        self.assertIsNone(snap.facts)
        self.assertIn("without genres", snap.note)
        self.assertEqual(len(service.answer({"kind": "track", "count": 5, "seed": {"id": "n0"}}, snap)["songs"]), 2)

    def test_a_part_that_is_on(self):
        snap = snapshot()
        with mock.patch.object(P, "ON", (("genre", 5.0), ("versions", 1.0))), \
                mock.patch.object(P, "known_genres", return_value={"s0": ["Rock"], "s8": ["Rock"], "s2": ["Pop"]}):
            snap.facts = P.load(snap)
            got = self.ask(snap)
            self.assertEqual((got[0]["id"], got[-1]["id"]), ("nd-s8", "nd-s1"))
            near = [s["similarity"] for s in got]
            self.assertEqual(near, sorted(near, reverse=True))                        # a player that sorts by it keeps the order
            for kind, seed in (("artist", "ar-ann"), ("album", "al-one"), ("sonic_similar", "nd-s0")):
                self.assertTrue(self.ask(snap, kind=kind, seed={"id": seed}), kind)


class WhatTheServerKnows(unittest.TestCase):
    def test_sung_and_instrumental(self):
        from sonomill.discovery import similar
        from sonomill.lyrics import transcribe
        with tempfile.TemporaryDirectory() as d:
            lib, state, second = Path(d) / "lib" / "main", Path(d) / "state.tsv", Path(d) / "second.tsv"
            lib.mkdir(parents=True)
            for name in ("aaaaaaaaaaa.mp3", "aaaaaaaaaaa.lrc", "bbbbbbbbbbb.mp3", "ccccccccccc.mp3", "ddddddddddd.mp3", "ddddddddddd.txt"):
                (lib / name).write_text("x", encoding="utf-8")
            row = "2026-12-01T10:00:00\t%s\trejected\t%s\n"
            state.write_text("h\n" + row % ("bbbbbbbbbbb.mp3", transcribe.NO_SINGING) + row % ("ccccccccccc.mp3", transcribe.NO_SINGING)
                             + row % ("ccccccccccc.mp3", "too few words"), encoding="utf-8")
            second.write_text("h\nddddddddddd\tinstrumental\n", encoding="utf-8")
            with mock.patch.object(transcribe, "STATE_FILE", state), mock.patch.object(transcribe, "SECOND_STATE", second), \
                    mock.patch.object(similar, "LIBDIR", lib), mock.patch("sonomill.core.songkey._library_root", return_value=str(lib.parent)):
                self.assertEqual(P.known_voices(), {"aaaaaaaaaaa": True, "bbbbbbbbbbb": False, "ddddddddddd": True})


# ---- the score: a library where the sound says nothing, and listening that follows the genre (or nothing at all)
def library(n=60):
    rng = np.random.default_rng(1)
    mat = rng.normal(size=(n, 8))
    mat /= np.linalg.norm(mat, axis=1, keepdims=True)
    keys = ["k%d" % i for i in range(n)]
    snap = service.Snapshot(keys, mat, {}, {"nd-" + k: (k, 1, "al" + k, "ar" + k, "song " + k, "by " + k) for k in keys})
    genres = {k: ["g%d" % (i % 3)] for i, k in enumerate(keys)}
    return snap, lambda _lib, rows: P.Facts(snap, rows, genres)


def listening(by_genre, days=24):
    rng, ev = np.random.default_rng(3), []
    for d in range(days):
        for sit in range(4):
            g, t = int(rng.integers(3)), START + d * S.DAY + sit * 7200
            for i in range(5):
                k = int(rng.integers(20)) * 3 + (g if by_genre else int(rng.integers(3)))
                ev.append({"t": t + i * 200, "id": "k%d" % k, "outcome": "completed", "bin": 0})
    return ev


class WhichPartsHelp(unittest.TestCase):
    def tried(self, by_genre, on=()):
        snap, facts_of = library()
        with mock.patch.object(P, "ON", on):
            self.tries = S.tries()
            return S.measure(listening(by_genre), snap, days=60, now=START + 25 * S.DAY, facts_of=facts_of)

    def test_a_part_that_helps_is_found(self):
        r = self.tried(True)["parts"]
        self.assertIn("genre", [p for p, _s in r["chosen"]])
        self.assertTrue(r["worth_it"])
        self.assertGreater(r["check"]["next"][0], 3)
        self.assertEqual(len(r["tries"]), len(self.tries))
        self.assertEqual(r["known"], {"songs": 60, "genre": 60, "voice": 0, "slowed or sped up": 0})
        said = "\n".join(S.words_of_parts(r))
        self.assertIn("Worth changing: genre", said)

    def test_a_part_that_is_on_is_scored_against_leaving_it_out(self):
        r = self.tried(True, (("genre", P.MORE),))["parts"]
        off = next(x for x in r["tries"] if (x["part"], x["strength"]) == ("genre", 0))
        self.assertLess(off["next"][0], -3)
        self.assertNotIn(("genre", P.MORE), self.tries)                               # that is today's order
        self.assertNotIn("genre", dict(r["chosen"]))
        self.assertIn("genre, off", "\n".join(S.words_of_parts(r)))
        with mock.patch.object(P, "ON", (("genre", P.MORE),)):
            self.assertEqual(S.beside((("genre", 0),)), ())
            self.assertEqual(S.beside((("kind", P.SOME),)), (("genre", P.MORE), ("kind", P.SOME)))

    def test_listening_that_follows_nothing_switches_nothing_on(self):
        r = self.tried(False)["parts"]
        self.assertFalse(r["worth_it"])
        self.assertIn("Nothing to change yet.", "\n".join(S.words_of_parts(r)))

    def test_habits_come_from_the_days_before(self):
        day = date.fromtimestamp(START).toordinal()
        play = lambda d, at, k, how="completed": {"t": START + d * S.DAY + at, "id": k, "outcome": how, "bin": 0}  # noqa: E731
        h = S.Habits([play(0, 0, "a"), play(0, 200, "b"), play(0, 300, "c", "skipped"), play(1, 0, "a"), play(1, 200, "b")])
        both = (("together", 1), ("skips", 1))
        self.assertEqual(h.before("a", day, both), {"together": {"a": {}}, "skips": {}})
        self.assertEqual(h.before("a", day + 1, both)["together"], {"a": {"b": 1, "c": -1}})
        self.assertEqual(h.before("b", day + 1, both)["together"], {"b": {"a": 1, "c": -1}})
        self.assertEqual(list(h.before("a", day + 1, both)["skips"]), ["c"])
        self.assertEqual(h.before("a", day + 2, both)["together"]["a"]["b"], 2)

    def test_when_a_gain_counts(self):
        gain = lambda *g: dict(zip(("next", "top", "skips"), g))  # noqa: E731
        self.assertTrue(S.helps(gain((1.0, 99), (0.0, 50), None)))
        self.assertFalse(S.helps(gain((1.0, 98), (0.0, 50), None)))
        self.assertFalse(S.helps(gain((1.0, 99), (-2.0, 4), None)))                   # one score up, another down


if __name__ == "__main__":
    unittest.main()
