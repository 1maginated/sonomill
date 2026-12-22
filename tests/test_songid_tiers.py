"""songid.build_tiers: audio-measured speeds (speed-tiers.py) go into digest/song-tiers.json by file stem, so
tempo_tags.py can write the measured tier into the Genre field (owner, 11 Dec 2026)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonomill.tags import songid  # noqa: E402


class BuildTiers(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(songid, "TIERS_FILE", self.d / "song-tiers.json"),
                        mock.patch.object(songid, "TIER_LFM_CACHE", self.d / "cache.json"),
                        mock.patch.object(songid, "_external_length", lambda *a, **k: (0.0, ""))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_audio_measurement_wins_and_is_stored_by_stem(self):
        rows = [("id-orig", "Midnight Rain", "Some Artist", "orig000001", 3, 1, 200.0),
                ("id-edit", "Midnight Rain (ultra slowed)", "Some Artist", "edit000001", 1, 2, 250.0),
                ("id-lone", "Far Away Lights (slowed)", "Nobody", "lone000001", 0, 3, 180.0)]
        lib = songid.Library(rows)
        songid.build_tiers(lib, verbose=False, measured={"id-edit": 0.74, "id-lone": 0.88})
        songs = json.loads((self.d / "song-tiers.json").read_text(encoding="utf-8"))["songs"]
        # the library original's length says 0.80, the audio says 0.74: the audio wins
        self.assertEqual(songs["edit000001"]["speed"], 0.74)
        self.assertEqual(songs["edit000001"]["src"], "audio")
        self.assertEqual(songs["edit000001"]["family"], "slowed")
        self.assertEqual(songs["edit000001"]["tier"], "slowed, extreme")
        # no original anywhere, but an audio measurement: still measured
        self.assertEqual(songs["lone000001"]["speed"], 0.88)

    def test_length_estimate_when_no_audio_measurement(self):
        rows = [("id-orig", "Midnight Rain", "Some Artist", "orig000001", 3, 1, 200.0),
                ("id-edit", "Midnight Rain (slowed)", "Some Artist", "edit000001", 1, 2, 250.0)]
        songid.build_tiers(songid.Library(rows), verbose=False, measured={})
        songs = json.loads((self.d / "song-tiers.json").read_text(encoding="utf-8"))["songs"]
        self.assertEqual(songs["edit000001"]["speed"], 0.8)
        self.assertTrue(songs["edit000001"]["src"].startswith("library:"))

    def test_new_only_still_takes_a_later_audio_measurement(self):
        # the weekly job runs with --new-only; a song first estimated from lengths must switch to audio once measured
        rows = [("id-orig", "Midnight Rain", "Some Artist", "orig000001", 3, 1, 200.0),
                ("id-edit", "Midnight Rain (slowed)", "Some Artist", "edit000001", 1, 2, 250.0)]
        lib = songid.Library(rows)
        songid.build_tiers(lib, verbose=False, measured={})
        songid._tiers_cache.clear()
        songid.build_tiers(lib, new_only=True, verbose=False, measured={"id-edit": 0.74})
        songs = json.loads((self.d / "song-tiers.json").read_text(encoding="utf-8"))["songs"]
        self.assertEqual(songs["edit000001"]["src"], "audio")
        self.assertEqual(songs["edit000001"]["speed"], 0.74)


class LoadMeasured(unittest.TestCase):
    def test_only_confident_speed_changes_count(self):
        d = Path(tempfile.mkdtemp())
        f = d / "speed-tiers.jsonl"
        recs = [{"edit_id": "a", "match": True, "score": 0.6, "margin": 0.2, "factor": 0.8, "mode": "resample"},
                {"edit_id": "b", "match": True, "score": 0.6, "margin": 0.2, "factor": 0.85, "mode": "tempo"},
                {"edit_id": "c", "match": True, "score": 0.6, "margin": 0.2, "factor": 0.9, "mode": "pitch"},
                {"edit_id": "d", "match": False, "score": 0.3, "margin": 0.0, "factor": 0.8, "mode": "resample"}]
        f.write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
        songid._tiers_cache.clear()
        # pitch only means the speed did not change, so it is no speed measurement
        self.assertEqual(songid.load_measured(f), {"a": 0.8, "b": 0.85})


if __name__ == "__main__":
    unittest.main()
