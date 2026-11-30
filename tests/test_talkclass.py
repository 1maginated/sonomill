r"""talkclass tests (26 Nov 2026, docs/designs/talk-vs-music.md Section 3 verdict table, PL-03). Temporary files only: nothing
here reads the live database, vectors, users.json or music, and nothing is written outside a temp folder.
    python -m unittest tests.test_talkclass -v
"""
import sys, tempfile, unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import talkclass as tc                          # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
