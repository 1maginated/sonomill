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
from sonomill.audio import tempo_tags as tt  # noqa: E402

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
            ("Song ( s l o w e d + r e v e r b )", ""): "slowed",
            ("ᴠɪꜱɪᴏɴ (ꜱʟᴏᴡᴇᴅ)", ""): "slowed",
            ("Song (ꜱᴘᴇᴅ ᴜᴘ)", ""): "sped",
            ("ODETARI - YOU'RE TOO SLOW", ""): None,
            ("Song - slow version", ""): "slowed",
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

    def test_ai_value_dropped_when_title_is_silent(self):
        # 10 Dec 2026 preview: title-less AI guesses were often wrong (gospel songs tagged Slowed).
        self.assertTrue(ST["title_only"])
        self.assertEqual(tt.target_genres(["Phonk", "slowed + reverb"], None, ST), ["Phonk"])
        self.assertEqual(tt.target_genres(["Nightcore", "J-Pop"], None, ST), ["J-Pop"])

    def test_ai_value_kept_when_title_only_is_off(self):
        keep = tt.settings({"tempo_tags": {"title_only": False}})
        self.assertEqual(tt.target_genres(["Phonk", "slowed + reverb"], None, keep), ["Phonk", "Slowed"])
        self.assertEqual(tt.target_genres(["Nightcore", "J-Pop"], None, keep), ["J-Pop", "Nightcore"])
        self.assertEqual(tt.target_genres(["Pop"], None, ST), ["Pop"])
        self.assertEqual(tt.target_genres([], None, ST), [])

    def test_two_ai_values_title_silent_slowed_wins_over_nothing(self):
        # Both are AI guesses; the first one in the file is kept.
        keep = tt.settings({"tempo_tags": {"title_only": False}})
        self.assertEqual(tt.target_genres(["Slowed + Reverb", "Sped Up"], None, keep), ["Slowed"])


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
        self.assertEqual(rep["counts"]["Slowed"], 2)
        self.assertEqual(rep["counts"]["Sped Up"], 1)
        self.assertEqual(rep["renamed"], 1)
        self.assertEqual(rep["why"].get("not in the title"), 1)
        self.assertTrue((self.folder / "preview.json").exists())
        self.assertFalse((self.folder / "changes.jsonl").exists())

    def test_apply_then_undo(self):
        rep, _ = self.go(apply=True)
        self.assertTrue(rep["applied"])
        self.assertEqual(self.genres("aaaaaaaaaa1"), ["Phonk", "Slowed"])
        self.assertEqual(self.genres("aaaaaaaaaa2"), ["Phonk", "Slowed"])
        self.assertEqual(self.genres("aaaaaaaaaa3"), ["Pop"])
        self.assertEqual(self.genres("aaaaaaaaaa4"), ["Sped Up"])
        self.assertEqual(self.genres("aaaaaaaaaa5"), ["Gym"])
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


class GenreTaggerHandover(TempCase):
    """While tempo tags are on, genre-tagger.py writes no tempo value of its own and keeps the file's one."""
    def test_tag_values_and_write(self):
        import argparse
        from unittest import mock
        from _fixtures import load_script
        gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_tempo_handover")
        gt.TEMPO_VALUES = set(tt.tempo_values(ST))
        try:
            self.assertEqual(gt.tag_values({"genres": ["Phonk"], "styles": ["Slowed + Reverb", "Drift Phonk"]}),
                             ["Phonk", "Drift Phonk"])
        finally:
            gt.TEMPO_VALUES = set()
        self.assertEqual(gt.tag_values({"genres": ["Phonk"], "styles": ["Slowed + Reverb"]}), ["Phonk", "Slowed + Reverb"])
        lib = Path(self.t("library")); (lib / "FULL PLAYLIST V2").mkdir(parents=True)
        (lib / "FULL PLAYLIST V2" / "slow0000001.mp3").write_bytes(b"x")
        gt.STATE, gt.LOG_FILE = Path(self.tmp), Path(self.t("log.txt"))
        with open(self.t("genre-results.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"id": "slow0000001", "gym": False, "genres": ["Phonk"], "styles": ["Slowed + Reverb"],
                                "tagged": ["Trap"]}) + "\n")
        args = argparse.Namespace(music_dir=str(lib), apply=True, limit=0, force=False, upgrade=False, redo_genres="",
                                  vocab=None, overwrite=False, no_llm=True, no_youtube=True, threshold=gt.GYM_THRESHOLD,
                                  lm_url="", model="auto", nd_url="http://127.0.0.1:1", nd_user=None, nd_pass=None,
                                  seed_playlist="Gym Seed", seed_file="", ytdlp="yt-dlp", ffmpeg="ffmpeg", cookies_browser="")
        with mock.patch.object(gt, "tempo_external", return_value=set(tt.tempo_values(ST))), \
                mock.patch.object(gt, "gym_external", return_value=True), \
                mock.patch.object(gt, "fetch_seed_ids", return_value=(set(), None)), \
                mock.patch.object(gt, "refresh_gym_sources"), \
                mock.patch.object(gt, "read_tags", side_effect=lambda p: {"genre": ["Trap", "Slowed"], "title": "t"}), \
                mock.patch.object(gt, "write_genres") as wg:
            gt.run(args)
        self.assertEqual(wg.call_args_list[0].args[1], ["Phonk", "Slowed"])
        gt.TEMPO_VALUES = set()
        gt.GYM_EXTERNAL = False


class MeasuredTier(unittest.TestCase):
    """Owner, 11 Dec 2026: the measured tier goes in the Genre field next to the family value ("Slowed" and
    "Slowed (Heavy)"), so a filter on either finds the song. The tier comes from the measured speed, never from words
    like "ultra" in the title."""

    def test_default_on_and_switchable(self):
        self.assertTrue(ST["tiers"])
        self.assertFalse(tt.settings({"tempo_tags": {"tiers": False}})["tiers"])

    def test_tier_values_belong_to_the_family(self):
        vals = tt.tempo_values(ST)
        self.assertEqual(vals["slowed (heavy)"], "slowed")
        self.assertEqual(vals["sped up (light)"], "sped")
        self.assertEqual(vals["nightcore (heavy)"], "nightcore")
        self.assertTrue(tt.is_tagged(["Slowed (Extreme)"], ST))

    def test_tier_from_measured_speed(self):
        tiers = {"a": {"speed": 0.80, "family": "slowed"}, "b": {"speed": 0.70, "family": "slowed"},
                 "c": {"speed": 0.92, "family": "slowed"}, "d": {"speed": 0.99, "family": "slowed"},
                 "e": {"speed": 1.20, "family": "sped"}, "f": {"speed": 0.80, "family": "sped"}}
        self.assertEqual(tt.tier_for("a", "slowed", tiers), "Heavy")
        self.assertEqual(tt.tier_for("b", "slowed", tiers), "Extreme")
        self.assertEqual(tt.tier_for("c", "slowed", tiers), "Light")
        self.assertEqual(tt.tier_for("d", "slowed", tiers), "")          # measured at normal speed: no tier
        self.assertEqual(tt.tier_for("e", "sped", tiers), "Heavy")
        self.assertEqual(tt.tier_for("e", "slowed", tiers), "")          # measured as another family: no tier
        self.assertEqual(tt.tier_for("f", "sped", tiers), "")
        self.assertEqual(tt.tier_for("zzz", "slowed", tiers), "")        # not measured: no tier
        self.assertEqual(tt.tier_for("a", "slowed", {"a": {"speed": "x", "family": "slowed"}}), "")

    def test_target_adds_tier_after_the_family(self):
        self.assertEqual(tt.target_genres(["Phonk", "Slowed"], "slowed", ST, "Heavy"), ["Phonk", "Slowed", "Slowed (Heavy)"])
        # a new measurement replaces the old tier; the title deciding nothing removes both
        self.assertEqual(tt.target_genres(["Phonk", "Slowed", "Slowed (Light)"], "slowed", ST, "Extreme"),
                         ["Phonk", "Slowed", "Slowed (Extreme)"])
        self.assertEqual(tt.target_genres(["Phonk", "Slowed", "Slowed (Light)"], None, ST), ["Phonk"])
        # no measurement keeps no tier; the switch off drops tiers written earlier
        self.assertEqual(tt.target_genres(["Slowed", "Slowed (Light)"], "slowed", ST, ""), ["Slowed"])
        off = tt.settings({"tempo_tags": {"tiers": False}})
        self.assertEqual(tt.target_genres(["Slowed"], "slowed", off, "Heavy"), ["Slowed"])

    def test_renamed_family_renames_the_tier(self):
        st = tt.settings({"tempo_tags": {"names": {"slowed": "Slowed down"}}})
        self.assertEqual(tt.target_genres(["Slowed", "Slowed (Heavy)"], "slowed", st, "Heavy"),
                         ["Slowed down", "Slowed down (Heavy)"])


class RunWithTiers(TempCase):
    def setUp(self):
        super().setUp()
        self.lib = Path(self.t("library", "FULL PLAYLIST V2"))
        self.lib.mkdir(parents=True)
        self.folder = Path(self.t("tempo"))
        self.files = {}
        for sid, title, genres in (("bbbbbbbbbb1", "Song One (ultra slowed)", ["Phonk", "Slowed"]),
                                   ("bbbbbbbbbb2", "Song Two (slowed)", ["Phonk", "Slowed"]),
                                   ("bbbbbbbbbb3", "Song Three (slowed)", ["Pop"])):
            p = make_mp3(str(self.lib / (sid + ".mp3")), {"TIT2": title, "TPE1": "Artist"})
            tt.write_genres(p, genres)
            self.files[sid] = p
        # "ultra slowed" measured light, plain "slowed" measured extreme: the measurement decides, not the words
        self.tiers = {"bbbbbbbbbb1": {"speed": 0.90, "family": "slowed"}, "bbbbbbbbbb2": {"speed": 0.72, "family": "slowed"}}

    def genres(self, sid):
        return tt.read_tags(self.files[sid])["genre"]

    def test_apply_writes_measured_tiers_and_undo_removes_them(self):
        rep = tt._run({}, Path(self.t("library")), self.folder, True, False, lambda m: None, tiers=self.tiers)
        self.assertEqual(self.genres("bbbbbbbbbb1"), ["Phonk", "Slowed", "Slowed (Light)"])
        self.assertEqual(self.genres("bbbbbbbbbb2"), ["Phonk", "Slowed", "Slowed (Extreme)"])
        self.assertEqual(self.genres("bbbbbbbbbb3"), ["Pop", "Slowed"])
        self.assertEqual(rep["why"].get("measured tier"), 2)
        self.assertEqual(rep["tiers"], {"Slowed (Light)": 1, "Slowed (Extreme)": 1})
        self.assertEqual(rep["counts"]["Slowed"], 3)
        tt._run({}, Path(self.t("library")), self.folder, False, True, lambda m: None)
        self.assertEqual(self.genres("bbbbbbbbbb1"), ["Phonk", "Slowed"])


class Nightly(unittest.TestCase):
    """15 Dec 2026: run-digest.ps1 calls tempo_tags.py --nightly; it writes only after one --apply by hand."""
    def test_cli_passes_nightly(self):
        from unittest import mock
        with mock.patch.object(tt, "run", return_value=0) as run:
            tt.main(["--nightly"])
        self.assertEqual(run.call_args.kwargs.get("nightly"), True)
        self.assertEqual(run.call_args.args[:2], (False, False))
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            tt.main(["--nightly", "--undo"])

    def test_nightly_uses_the_tempo_folder_gate(self):
        from unittest import mock
        from sonomill.tags import activity_tags
        with mock.patch.object(activity_tags, "nightly_apply", return_value=False) as gate, \
                mock.patch.object(tt, "_run", return_value={}) as inner:
            tt.run(nightly=True, log=lambda m: None)
        self.assertEqual(Path(gate.call_args.args[0]).name, "tempo")
        self.assertFalse(inner.call_args.args[3])           # apply stays off: a dry run
