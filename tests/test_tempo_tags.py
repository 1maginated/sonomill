"""tempo_tags.py (roadmap item 15, TODO-02, 9 Dec 2026): Slowed / Sped Up / Nightcore in the Genre field, decided by the
song title. Temporary MP3s only.
    python -m unittest tests.test_tempo_tags -v
"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _fixtures import TempCase, make_mp3, audio_digest  # noqa: E402
import tempo_tags as tt  # noqa: E402

ST = tt.settings({})


class Settings(unittest.TestCase):
    def test_defaults(self):
        self.assertTrue(ST["enabled"])
        self.assertEqual(ST["names"], {"slowed": "Slowed", "sped": "Sped Up", "nightcore": "Nightcore"})
        self.assertEqual(ST["mixes"], "mixed")
        self.assertEqual(ST["fewer_share"], 0.25)
        self.assertFalse(ST["own_mix"])

    def test_bad_values_fall_back(self):
        st = tt.settings({"tempo_tags": {"enabled": False, "mixes": "lots", "fewer_share": 7,
                                         "names": {"slowed": "Slowed down", "sped": "x/y", "nightcore": ""}, "own_mix": 1}})
        self.assertFalse(st["enabled"])
        self.assertEqual(st["mixes"], "mixed")
        self.assertEqual(st["fewer_share"], 0.9)
        self.assertEqual(st["names"], {"slowed": "Slowed down", "sped": "Sped Up", "nightcore": "Nightcore"})
        self.assertTrue(st["own_mix"])
        self.assertEqual(tt.settings({"tempo_tags": "on"})["enabled"], True)

    def test_values_known(self):
        vals = tt.tempo_values(ST)
        for v in ("slowed", "sped up", "nightcore", "slowed + reverb", "slowed & reverb", "slowed and reverb"):
            self.assertIn(v, vals)


class Family(unittest.TestCase):
    def test_title_words(self):
        cases = {
            ("Blackhole Sun (Slowed + Reverb)", "Nova"): "slowed",
            ("MONTAGEM FEARLESS (Ultra Slowed)", ""): "slowed",
            ("Song (slow + reverb)", ""): "slowed",
            ("Song - Slower & Harder", ""): "slowed",
            ("Song | slowed down", ""): "slowed",
            ("Song (sped up)", ""): "sped",
            ("Song (speed up)", ""): "sped",
            ("Song nightcore", ""): "nightcore",
            ("nightcore x slowed", ""): "nightcore",
            ("𝐒𝐥𝐨𝐰𝐞𝐝 𝐒𝐨𝐧𝐠", ""): "slowed",
            ("Slow Dancing in the Dark", "Joji"): None,
            ("Slow Motion", "Artist"): None,
            ("Speed of Light", ""): None,
            ("Plain Song", ""): None,
        }
        for (title, artist), want in cases.items():
            self.assertEqual(tt.family(title, artist), want, title)


class Target(unittest.TestCase):
    def test_title_decides_and_one_value_stays(self):
        self.assertEqual(tt.target_genres(["Phonk", "Slowed + Reverb", "Gym"], "slowed", ST), ["Phonk", "Gym", "Slowed"])
        self.assertEqual(tt.target_genres(["Phonk", "Nightcore"], "slowed", ST), ["Phonk", "Slowed"])
        self.assertEqual(tt.target_genres(["Phonk"], "sped", ST), ["Phonk", "Sped Up"])
        self.assertEqual(tt.target_genres(["Phonk", "Slowed"], "slowed", ST), ["Phonk", "Slowed"])

    def test_ai_value_kept_when_title_is_silent(self):
        self.assertEqual(tt.target_genres(["Phonk", "slowed + reverb"], None, ST), ["Phonk", "Slowed"])
        self.assertEqual(tt.target_genres(["Nightcore", "J-Pop"], None, ST), ["J-Pop", "Nightcore"])
        self.assertEqual(tt.target_genres(["Pop"], None, ST), ["Pop"])
        self.assertEqual(tt.target_genres([], None, ST), [])

    def test_two_ai_values_title_silent_slowed_wins_over_nothing(self):
        # Both are AI guesses; the first one in the file is kept.
        self.assertEqual(tt.target_genres(["Slowed + Reverb", "Sped Up"], None, ST), ["Slowed"])


class Run(TempCase):
    def setUp(self):
        super().setUp()
        self.lib = Path(self.t("library", "FULL PLAYLIST V2"))
        self.lib.mkdir(parents=True)
        self.folder = Path(self.t("tempo"))
        self.files = {}
        for sid, title, genres in (("aaaaaaaaaa1", "Song One (Slowed + Reverb)", ["Phonk", "Slowed + Reverb"]),
                                   ("aaaaaaaaaa2", "Song Two (super slowed)", ["Phonk"]),
                                   ("aaaaaaaaaa3", "Song Three", ["Pop"]),
                                   ("aaaaaaaaaa4", "Song Four [sped up]", ["Nightcore"]),
                                   ("aaaaaaaaaa5", "Song Five", ["Slowed + Reverb", "Gym"])):
            p = make_mp3(str(self.lib / (sid + ".mp3")), {"TIT2": title, "TPE1": "Artist"})
            tt.write_genres(p, genres)
            self.files[sid] = p
        self.audio = {k: audio_digest(p) for k, p in self.files.items()}

    def genres(self, sid):
        return tt.read_tags(self.files[sid])["genre"]

    def go(self, apply=False, undo=False, cfg=None):
        msgs = []
        rep = tt._run(cfg or {}, Path(self.t("library")), self.folder, apply, undo, msgs.append)
        return rep, msgs

    def test_dry_run_writes_nothing_and_reports(self):
        before = {k: self.genres(k) for k in self.files}
        rep, _ = self.go()
        self.assertEqual(before, {k: self.genres(k) for k in self.files})
        self.assertFalse(rep["applied"])
        self.assertEqual(rep["changes"], 4)
        self.assertEqual(rep["counts"]["Slowed"], 3)
        self.assertEqual(rep["counts"]["Sped Up"], 1)
        self.assertEqual(rep["renamed"], 2)
        self.assertTrue((self.folder / "preview.json").exists())
        self.assertFalse((self.folder / "changes.jsonl").exists())

    def test_apply_then_undo(self):
        rep, _ = self.go(apply=True)
        self.assertTrue(rep["applied"])
        self.assertEqual(self.genres("aaaaaaaaaa1"), ["Phonk", "Slowed"])
        self.assertEqual(self.genres("aaaaaaaaaa2"), ["Phonk", "Slowed"])
        self.assertEqual(self.genres("aaaaaaaaaa3"), ["Pop"])
        self.assertEqual(self.genres("aaaaaaaaaa4"), ["Sped Up"])
        self.assertEqual(self.genres("aaaaaaaaaa5"), ["Gym", "Slowed"])
        self.assertEqual(self.audio, {k: audio_digest(p) for k, p in self.files.items()})
        lines = (self.folder / "changes.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 4)
        self.assertEqual(json.loads(lines[0])["before"], ["Phonk", "Slowed + Reverb"])
        rep2, _ = self.go(apply=True)                      # second run: nothing left to do
        self.assertEqual(rep2["changes"], 0)
        self.go(undo=True)
        self.assertEqual(self.genres("aaaaaaaaaa1"), ["Phonk", "Slowed + Reverb"])
        self.assertEqual(self.genres("aaaaaaaaaa4"), ["Nightcore"])
        self.assertEqual(self.genres("aaaaaaaaaa5"), ["Slowed + Reverb", "Gym"])

    def test_undo_skips_a_file_changed_since(self):
        self.go(apply=True)
        tt.write_genres(self.files["aaaaaaaaaa1"], ["Rock", "Slowed"])
        _, msgs = self.go(undo=True)
        self.assertEqual(self.genres("aaaaaaaaaa1"), ["Rock", "Slowed"])
        self.assertTrue(any("changed since" in m for m in msgs))

    def test_switch_off_changes_nothing(self):
        rep, msgs = self.go(apply=True, cfg={"tempo_tags": {"enabled": False}})
        self.assertEqual(self.genres("aaaaaaaaaa1"), ["Phonk", "Slowed + Reverb"])
        self.assertEqual(rep["changes"], 0)
        self.assertTrue(any("off" in m for m in msgs))


class Tagged(unittest.TestCase):
    def test_is_tagged(self):
        self.assertTrue(tt.is_tagged(["Phonk", "Slowed"], ST))
        self.assertTrue(tt.is_tagged(["slowed + reverb"], ST))
        self.assertFalse(tt.is_tagged(["Phonk"], ST))


if __name__ == "__main__":
    unittest.main()
