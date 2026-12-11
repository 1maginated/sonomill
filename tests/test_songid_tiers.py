"""songid.build_tiers: audio-measured speeds (speed-tiers.py) go into digest/song-tiers.json by file stem, so
tempo_tags.py can write the measured tier into the Genre field (owner, 11 Dec 2026)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import songid  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
