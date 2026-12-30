"""30 Dec 2026 (server check of 0.5.0): genre-tagger wrote the same 18 files every 8 minutes. Songs without a genre verdict whose
file says "Gym" before "Slowed" were found different by the Gym step and put back in the same order by the tempo step. A run that
has nothing new to say must write nothing. The tag reader and writer are stood in by a dict, so no mutagen is needed.
    python -m unittest tests.test_genre_settles -v
"""
import argparse
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from _fixtures import TempCase, load_script  # noqa: E402

try:
    import numpy  # noqa: F401
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False

TEMPO = {"slowed", "slowed (heavy)", "sped up", "nightcore"}


@unittest.skipUnless(HAVE_NUMPY, "genre_tagger needs numpy")
class Settles(TempCase):
    def setUp(self):
        super().setUp()
        self.gt = gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_settles_test")
        self.lib = Path(self.t("library")) / "FULL PLAYLIST V2"
        self.lib.mkdir(parents=True)
        gt.STATE, gt.LOG_FILE = Path(self.tmp), Path(self.t("log.txt"))
        self.files, self.writes = {}, []

        def write(path, genres):
            self.writes.append(Path(path).stem)
            self.files[Path(path).stem] = list(genres)
        for name, fn in (("write_genres", write), ("read_tags", lambda p: {"genre": list(self.files[Path(p).stem]), "title": "t"}),
                         ("tempo_external", lambda: set(TEMPO)), ("gym_external", lambda: False), ("activity_labels", set),
                         ("refresh_gym_sources", lambda: None), ("fetch_seed_ids", lambda *a, **k: (set(), None))):
            p = mock.patch.object(gt, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def song(self, vid, have, **verdict):
        (self.lib / (vid + ".mp3")).write_bytes(b"x")
        self.files[vid] = list(have)
        with open(self.t("genre-results.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(dict({"id": vid, "v": self.gt.VERDICT_VERSION, "genres": [], "styles": [], "gym": False}, **verdict)) + "\n")

    def run_once(self):
        """-> the songs this run wrote, and how many verdict lines it added."""
        self.writes.clear()
        size = lambda: len(Path(self.t("genre-results.jsonl")).read_text(encoding="utf-8").splitlines())   # noqa: E731
        before = size()
        args = argparse.Namespace(music_dir=str(self.lib.parent), apply=True, limit=0, force=False, upgrade=False, redo_genres="", vocab=None,
                                  overwrite=False, no_llm=True, no_youtube=True, threshold=self.gt.GYM_THRESHOLD, lm_url="", model="auto",
                                  nd_url="http://127.0.0.1:1", nd_user=None, nd_pass=None, seed_playlist="Gym Seed", seed_file="",
                                  ytdlp="yt-dlp", ffmpeg="ffmpeg", cookies_browser="")
        with mock.patch.object(self.gt, "log"):
            self.gt.run(args)
        return sorted(self.writes), size() - before

    def test_gym_before_the_tempo_value_is_left_alone(self):
        self.song("nogenre0001", ["Gym", "Slowed"], gym=True)
        self.song("nogenre0002", ["Phonk", "Gym", "Slowed", "Slowed (Heavy)"], gym=True)
        self.run_once()                                                  # may note the verdict once
        self.assertEqual(self.run_once(), ([], 0))
        self.assertEqual(self.files, {"nogenre0001": ["Gym", "Slowed"], "nogenre0002": ["Phonk", "Gym", "Slowed", "Slowed (Heavy)"]})

    def test_the_first_run_writes_none_of_them_either(self):
        self.song("nogenre0001", ["Gym", "Slowed"], gym=True)
        self.assertEqual(self.run_once()[0], [])

    def test_a_change_is_written_once(self):
        self.song("nogenre0003", ["Rock", "Slowed"], gym=True)            # Gym is missing
        self.song("nogenre0004", ["Gym", "Slowed"], gym=False)            # Gym has to go
        self.song("genre000005", ["Music", "Slowed", "Slowed (Heavy)"], genres=["Phonk"])
        self.assertEqual(self.run_once()[0], ["genre000005", "nogenre0003", "nogenre0004"])
        self.assertEqual(self.files["nogenre0003"], ["Rock", "Gym", "Slowed"])
        self.assertEqual(self.files["nogenre0004"], ["Slowed"])
        self.assertEqual(self.files["genre000005"], ["Phonk", "Slowed", "Slowed (Heavy)"])     # both tempo values stay
        self.assertEqual(self.run_once(), ([], 0))

    def test_a_file_that_already_says_it_is_only_noted(self):
        self.song("genre000006", ["Phonk", "Drift Phonk"], genres=["Phonk"], styles=["Drift Phonk"])
        self.assertEqual(self.run_once(), ([], 1))                       # the verdict is noted as done, the file isn't touched
        self.assertEqual(self.run_once(), ([], 0))


if __name__ == "__main__":
    unittest.main()
