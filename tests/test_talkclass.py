r"""talkclass tests (26 Nov 2026, docs/designs/talk-vs-music.md Section 3 verdict table, PL-03). Temporary files only: nothing
here reads the live database, vectors, users.json or music, and nothing is written outside a temp folder.
    python -m unittest tests.test_talkclass -v
"""
import sys, tempfile, unittest
from types import SimpleNamespace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.audio import talkclass as tc                          # noqa: E402

THR = {"talk": 0.80, "lean": 0.50, "strong": 0.95}


def verdict(score, minutes=4.0, **kw):
    return tc.decide(score, minutes, thr=THR, **kw)


class VerdictTable(unittest.TestCase):
    """One test per verdict row in the design."""

    def test_marked_and_sole_held_is_talk_whatever_the_rest_says(self):
        for score, guard in ((None, None), (0.0, "category Music"), (0.99, None)):
            with self.subTest(score=score):
                v, by, _ = verdict(score, marked_sole=True, guard=guard)
                self.assertEqual((v, by), ("talk", "name"))

    def test_marked_and_shared_needs_the_lean_score(self):
        self.assertEqual(verdict(0.50, marked_shared=True)[:2], ("talk", "name"))
        self.assertEqual(verdict(0.49, marked_shared=True)[0], "song")
        self.assertEqual(verdict(None, marked_shared=True)[:2], ("song", "provisional"))

    def test_unmarked_hint_needs_the_lean_score(self):
        self.assertEqual(verdict(0.60, hint=True)[:2], ("talk", "name"))
        self.assertEqual(verdict(0.30, hint=True)[0], "song")

    def test_clap_alone_is_at_most_unsure(self):
        # first dry run (26 Nov): spoken quotes over a beat score 1.0, so CLAP without support never decides talk
        self.assertEqual(verdict(1.0)[:2], ("unsure", "auto"))
        self.assertEqual(verdict(0.50)[0], "unsure")
        self.assertEqual(verdict(0.10)[0], "song")

    def test_supported_clap_at_lean_is_talk(self):
        self.assertEqual(verdict(0.60, minutes=16)[:2], ("talk", "auto"))         # the Cyberpunk settings guide shape
        self.assertEqual(verdict(0.60, cat_talk=True)[0], "talk")
        self.assertEqual(verdict(0.40, minutes=16)[0], "song")

    def test_music_guard_blocks_clap(self):
        self.assertEqual(verdict(0.60, minutes=12, title_talk=True)[0], "talk")
        for score in (0.60, 1.0):
            with self.subTest(score=score):
                self.assertEqual(verdict(score, minutes=12, title_talk=True, guard="category Music")[0], "song")
        # a marked, sole-held source still wins over a guard
        self.assertEqual(verdict(0.0, marked_sole=True, guard="category Music")[0], "talk")

    def test_neutral_mix_detect_classes_are_not_guards(self):
        for cls, reasons in (("likely_mix", ""), ("long_song", ""), ("mix", "3 silence gaps"), ("", "")):
            with self.subTest(cls=cls):
                self.assertIsNone(tc.music_guard("Some title", [], cls, reasons))
        self.assertEqual(tc.music_guard("t", [], "loop", ""), "mix-detect loop")
        self.assertEqual(tc.music_guard("t", [], "mix", "mix words: mix"), "mix-detect mix")
        self.assertEqual(tc.music_guard("t", ["Music"]), "category Music")
        self.assertIn("slowed", tc.music_guard("song (slowed + reverb)", []))
        self.assertEqual(verdict(0.80, minutes=30)[0], "talk")       # a neutral class lets the talk threshold decide

    def test_no_vector_or_no_prompts_file_is_provisional(self):
        self.assertEqual(verdict(None)[:2], ("song", "provisional"))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(tc.load_prompts(Path(d) / "talk-prompts.npz"), (None, None))
            self.assertEqual(tc.load_vectors(Path(d) / "nope.npz"), {})
        self.assertIsNone(tc.speech_score(np.ones(4), None, None))
        self.assertIsNone(tc.speech_score(None, np.ones((2, 4)), [True, False]))

    def test_override_wins_both_ways(self):
        self.assertEqual(verdict(0.0, override="talk")[:2], ("talk", "override"))
        self.assertEqual(verdict(1.0, marked_sole=True, override="song")[:2], ("song", "override"))

    def test_short_items_need_support_and_a_strong_score(self):
        self.assertEqual(verdict(1.0, minutes=2.0)[0], "unsure")                  # no support
        self.assertEqual(verdict(0.90, minutes=2.0, title_talk=True)[0], "unsure")
        self.assertEqual(verdict(0.95, minutes=2.0, title_talk=True)[0], "talk")


class Scoring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _prompts(self):
        p = self.dir / "talk-prompts.npz"
        np.savez(p, texts=np.array(["talk", "music"]), is_talk=np.array([True, False]),
                 vecs=np.array([[1, 0, 0, 0], [0, 1, 0, 0]], dtype=np.float32))
        return tc.load_prompts(p)

    def test_score_follows_the_nearer_prompt(self):
        pv, pt = self._prompts()
        self.assertGreater(tc.speech_score([3, 0.1, 0, 0], pv, pt), 0.99)
        self.assertLess(tc.speech_score([0.1, 3, 0, 0], pv, pt), 0.01)
        self.assertAlmostEqual(tc.speech_score([1, 1, 0, 0], pv, pt), 0.5)
        self.assertGreater(tc.speech_margin([3, 0.1, 0, 0], pv, pt), 0)

    def test_classify_and_preview_write_only_the_preview(self):
        pv, pt = self._prompts()
        np.savez(self.dir / "v.npz", ids=np.array(["aaaaaaaaaaa", "bbbbbbbbbbb"]),
                 vecs=np.array([[3, 0.1, 0, 0], [0.1, 3, 0, 0]], dtype=np.float32))
        vecs = tc.load_vectors(self.dir / "v.npz")
        files = {s: {"id": None, "title": t, "artist": "", "album": "", "minutes": m, "uids": {"u1"}}
                 for s, t, m in (("aaaaaaaaaaa", "Some podcast episode", 12.0), ("bbbbbbbbbbb", "A song", 3.5),
                                 ("ccccccccccc", "No vector yet", 4.0))}
        rows = tc.classify_all(THR, files=files, vecs=vecs, prompts=(pv, pt), meta={}, mix={}, over={},
                               signals=({}, {}, {}, {}))
        by = {r["stem"]: r for r in rows}
        self.assertEqual(by["aaaaaaaaaaa"]["verdict"], "talk")
        self.assertEqual(by["bbbbbbbbbbb"]["verdict"], "song")
        self.assertEqual(by["ccccccccccc"]["by"], "provisional")
        out = self.dir / "talk-preview.md"
        tc.write_preview(tc.render(rows, THR, True, True, now="t"), out)
        text = out.read_text(encoding="utf-8")
        self.assertIn("PROVISIONAL", text)
        self.assertIn("Items without a vector (1)", text)
        self.assertNotIn(b"\r\n", out.read_bytes())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir() if p.name.startswith("talk")),
                         ["talk-preview.md", "talk-prompts.npz"])      # no talk.json, no temp file left behind

    def test_overrides_reader(self):
        p = self.dir / "o.json"
        p.write_text('{"abc": {"verdict": "talk"}, "def": {"verdict": null}}', encoding="utf-8")
        self.assertEqual(tc.load_overrides(p), {"abc": "talk"})
        p.write_text("{not json", encoding="utf-8")
        self.assertEqual(tc.load_overrides(p), {})


def row(stem, verdict, score=0.9, by="auto"):
    return {"stem": stem, "title": stem.upper(), "channel": "ch", "minutes": 12.0, "score": score, "verdict": verdict,
            "by": by, "reasons": ["clap %.3f" % score] if score is not None else ["no CLAP score"], "holders": ["u1"]}


class Build(unittest.TestCase):
    """talkclass.py --build: the talk.json record (1 Dec 2026). Temp folder only."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.out = self.dir / "talk.json"
        self.off = self.dir / "talk-off.flag"
        self.args = SimpleNamespace(out=None, **THR)

    def tearDown(self):
        self._tmp.cleanup()

    def run_build(self, rows, prompts=True, vectors=True):
        return tc.build(self.args, path=self.out, off_flag=self.off, classify=lambda t: (rows, prompts, vectors))

    def test_lists_only_talk_and_unsure_and_counts_songs(self):
        self.assertEqual(self.run_build([row("a", "talk"), row("b", "unsure", 0.6), row("c", "song", 0.0), row("d", "song", None)]), 0)
        rec = tc.read_record(self.out)
        self.assertEqual(sorted(rec["items"]), ["a", "b"])
        self.assertEqual(rec["counts"], {"talk": 1, "unsure": 1, "song": 2, "no_score": 1})
        self.assertTrue(rec["enabled"])
        self.assertEqual(rec["items"]["a"]["holders"], ["u1"])
        self.assertEqual(rec["changes"], {"to_talk": 0, "to_song": 0, "unsure": 0})      # first run reports no changes
        self.assertFalse(Path(str(self.out) + ".lock").exists())

    def test_changes_and_added_follow_the_previous_record(self):
        prev = tc.build_record([row("a", "talk"), row("b", "talk")], THR, None, now=100)
        rec = tc.build_record([row("a", "talk"), row("c", "talk"), row("d", "unsure", 0.6)], THR, prev, now=200)
        self.assertEqual(rec["changes"], {"to_talk": 1, "to_song": 1, "unsure": 1})
        self.assertEqual(rec["items"]["a"]["added"], 100)        # kept: same verdict as before
        self.assertEqual(rec["items"]["c"]["added"], 200)

    def test_off_flag_writes_disabled_and_no_items(self):
        self.run_build([row("a", "talk")])
        self.off.write_text("", encoding="utf-8")
        self.assertEqual(self.run_build([row("a", "talk")]), 0)
        rec = tc.read_record(self.out)
        self.assertFalse(rec["enabled"])
        self.assertEqual(rec["items"], {})

    def test_missing_inputs_keep_the_last_good_record(self):
        self.run_build([row("a", "talk")])
        good = self.out.read_bytes()
        for kw in ({"prompts": False}, {"vectors": False}):
            with self.subTest(**kw):
                self.assertEqual(self.run_build([row("b", "talk")], **kw), 1)
                self.assertEqual(self.out.read_bytes(), good)
        self.assertEqual(self.run_build([]), 1)
        self.assertEqual(self.out.read_bytes(), good)

    def test_a_read_error_keeps_the_last_good_record(self):
        self.run_build([row("a", "talk")])
        good = self.out.read_bytes()

        def boom(t):
            raise OSError("database copy locked")
        self.assertEqual(tc.build(self.args, path=self.out, off_flag=self.off, classify=boom), 1)
        self.assertEqual(self.out.read_bytes(), good)

    def test_a_live_lock_skips_and_a_stale_one_is_taken_over(self):
        lock = Path(str(self.out) + ".lock")
        lock.write_text("1", encoding="utf-8")
        self.assertEqual(self.run_build([row("a", "talk")]), 1)
        self.assertFalse(self.out.exists())
        old = tc.time.time() - tc.LOCK_STALE_S - 5
        tc.os.utime(lock, (old, old))
        self.assertEqual(self.run_build([row("a", "talk")]), 0)
        self.assertTrue(self.out.exists())

    def test_readers_agree_with_the_record(self):
        """mixlist and the dashboard panel read talk verdicts the same way this record writes them."""
        rec = tc.build_record([row("a", "talk"), row("b", "unsure", 0.6)], THR)
        talk = {s for s, it in rec["items"].items() if it.get("verdict") == "talk"}
        self.assertEqual(talk, {"a"})
        self.assertIsInstance(rec["built"], float)


if __name__ == "__main__":
    unittest.main()
