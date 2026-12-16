"""skew-report.py pure parts (roadmap item 12): genre/family shares and lifts. No server data is read.
    python -m unittest tests.test_skew_report -v
"""
import importlib.util
import json
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("skew_report", ROOT / "skew-report.py")
sr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sr)

GENRES = {"a": ["Phonk", "Gym"], "b": ["Drift Phonk"], "c": ["Brazilian Funk"], "d": ["Pop"], "e": ["Rock"]}


class SkewReport(unittest.TestCase):
    def test_families_match_spellings(self):
        self.assertEqual(sr.families_of(["Drift Phonk"]), {"phonk"})
        self.assertEqual(sr.families_of(["Funk Automotivo", "Gym"]), {"funk", "gym"})
        self.assertEqual(sr.families_of(["Pop"]), set())

    def test_flat_shares(self):
        s = sr.shares(list(GENRES), GENRES)
        self.assertAlmostEqual(s["families"]["phonk"], 0.4)
        self.assertAlmostEqual(s["families"]["funk"], 0.2)
        self.assertAlmostEqual(s["genres"]["Pop"], 0.2)

    def test_weighted_shares_and_lift(self):
        lib = sr.shares(list(GENRES), GENRES)
        w = {"a": 3.0, "b": 1.0, "c": 1.0, "d": 1.0, "e": 1.0}
        s = sr.shares(list(GENRES), GENRES, w)
        self.assertAlmostEqual(s["families"]["phonk"], 4 / 7)
        self.assertEqual(sr.lift(s, lib, "families", "phonk"), round((4 / 7) / 0.4, 2))

    def test_unknown_ids_ignored_and_empty(self):
        self.assertEqual(sr.shares(["zz"], GENRES)["n"], 0)
        self.assertEqual(sr.shares([], GENRES)["families"], {})

    def test_cache_and_state_readers(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "c.json"
            cache.write_text(json.dumps({"FULL PLAYLIST V2/abc.mp3": [1, 2, ["Phonk"]], "x.mp3": [1, 2]}))
            self.assertEqual(sr.library_genres(cache), {"abc": ["Phonk"], "x": []})
            state = Path(d) / "s.json"
            state.write_text(json.dumps({"mixes": {"Daily - Hype": {"tracks": ["FULL PLAYLIST V2/abc.mp3"]}}}))
            self.assertEqual(sr.mix_lists(state), {"Daily - Hype": ["abc"]})
            from datetime import date
            state.write_text(json.dumps({"history": {"Daily - Radio": {"2026-12-08": ["a.mp3"], "2026-11-20": ["old.mp3"]},
                                                     "Daily - Pop": {"2026-12-02": ["b.mp3"], "bad": ["x"]}}}))
            self.assertEqual(sr.mix_lists(state, days=7, today=date(2026, 12, 8)),
                             {"Daily - Radio": ["a"], "Daily - Pop": ["b"]})

    def test_box_prompts_name_no_genre(self):
        self.assertEqual(len(sr.BOX_PROMPTS), 20)
        for p in sr.BOX_PROMPTS:
            self.assertFalse(sr.families_of([p]), p)

    def test_render_has_table(self):
        lib = sr.shares(list(GENRES), GENRES)
        part = dict(sr.shares(["a", "b"], GENRES), note="x", lift={"phonk": 2.5, "funk": 0.0, "gym": 2.5})
        md = sr.render({"uid": "u1", "library": lib, "surfaces": {"plays 30d": part}})
        self.assertIn("| plays 30d | 2 |", md)


class BoxSongs(unittest.TestCase):
    """16 Dec 2026: the playlist box returns Navidrome song ids, not file names. The report treated them as file names,
    found no genres for them, and the "box songs" row always said 0 songs. Now the ids are looked up in Navidrome."""
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.execute("create table media_file (id text, path text)")
        self.con.executemany("insert into media_file values (?, ?)",
                             [("nd1", "FULL PLAYLIST V2/a.mp3"), ("nd2", "b.mp3"), ("nd3", "Music/d.mp3")])
        self.old = sys.modules.get("playlistbox")
        box = types.ModuleType("playlistbox")
        box.plan = lambda p, uid, scope, n, log=None: {"intent": {"genres": [], "source": "words"},
                                                       "songs": [{"id": "nd1"}, {"id": "nd2"}, {"id": "gone"}]}
        sys.modules["playlistbox"] = box
        self.addCleanup(self.con.close)

    def tearDown(self):
        if self.old is None:
            sys.modules.pop("playlistbox", None)
        else:
            sys.modules["playlistbox"] = self.old

    def test_song_ids_become_file_names(self):
        self.assertEqual(sr.nd_stems(["nd1", "nd3", "gone"], self.con), {"nd1": "a", "nd3": "d"})

    def test_box_rows_carry_file_names_the_genres_know(self):
        rows = sr.run_box("u1", lambda s: None, con=self.con)
        self.assertEqual(len(rows), len(sr.BOX_PROMPTS))
        self.assertEqual(rows[0]["songs"], ["a", "b"])
        part = sr.shares([x for r in rows for x in r["songs"]], GENRES)
        self.assertGreater(part["n"], 0)
        self.assertAlmostEqual(part["families"]["phonk"], 1.0)


if __name__ == "__main__":
    unittest.main()
