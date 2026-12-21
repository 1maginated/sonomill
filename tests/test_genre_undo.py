"""16 Dec 2026 (Milique: "Yes it should go ahead"): genre-tagger --apply saves each file's old Genre values to
genre-changes.jsonl before it writes, and --undo puts them back. The MP3 frame reader and writer are stood in by a dict, so
this runs without mutagen; tests/test_genre_writers.py covers the real TCON writer."""
import contextlib, io, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))
from _fixtures import load_script  # noqa: E402

try:
    import numpy  # noqa: F401
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False


@unittest.skipUnless(HAVE_NUMPY, "genre_tagger needs numpy")
class GenreUndoTest(unittest.TestCase):
    def setUp(self):
        self.gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_undo_test")
        self.tmp = Path(tempfile.mkdtemp())
        self.files = {}                                    # path -> genres, standing in for the TCON frame
        self.gt.read_tags = lambda p: {"genre": list(self.files[str(p)])}
        self.gt.write_genres = lambda p, g: self.files.__setitem__(str(p), list(g))
        self.gt.LOG_FILE = None
        self.out = io.StringIO()

    def song(self, vid, genres):
        p = str(self.tmp / (vid + ".mp3"))
        self.files[p] = list(genres)
        return p

    def write(self, vid, values, run="r1"):
        p = str(self.tmp / (vid + ".mp3"))
        self.gt.write_logged(p, vid, values, self.tmp / self.gt.CHANGES, run)

    def undo(self, which="all", run=""):
        with contextlib.redirect_stdout(self.out):
            return self.gt.undo(self.tmp, which, run)

    def rows(self, name=None):
        f = self.tmp / (name or self.gt.CHANGES)
        return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()] if f.exists() else []

    def test_old_values_are_saved_before_the_write(self):
        p = self.song("aaaaaaaaaaa", ["Rock", "Gym"])
        seen = []
        real = self.gt.write_genres
        self.gt.write_genres = lambda path, g: (seen.append(self.rows()), real(path, g))
        self.write("aaaaaaaaaaa", ["Dub Techno"])
        self.assertEqual(seen[0][0]["before"], ["Rock", "Gym"], "the old genres are on disk before the file changes")
        self.assertEqual(self.files[p], ["Dub Techno"])
        r = self.rows()[0]
        self.assertEqual((r["id"], r["run"], r["after"], r["file"]), ("aaaaaaaaaaa", "r1", ["Dub Techno"], p))

    def test_unchanged_file_is_not_logged(self):
        self.song("aaaaaaaaaaa", ["Rock"])
        self.write("aaaaaaaaaaa", ["Rock"])
        self.assertEqual(self.rows(), [])

    def test_undo_all_puts_back_the_original_after_two_runs(self):
        p = self.song("aaaaaaaaaaa", ["Rock"])
        self.write("aaaaaaaaaaa", ["Dub Techno"], "r1")
        self.write("aaaaaaaaaaa", ["Dub Techno", "Ambient"], "r2")
        self.assertEqual(self.undo(), 2)
        self.assertEqual(self.files[p], ["Rock"])
        self.assertEqual(self.rows(), [])
        self.assertEqual(len(self.rows("genre-changes-undone.jsonl")), 2)

    def test_undo_one_run_or_one_song(self):
        a = self.song("aaaaaaaaaaa", ["Rock"])
        b = self.song("bbbbbbbbbbb", [])
        self.write("aaaaaaaaaaa", ["Pop"], "r1")
        self.write("bbbbbbbbbbb", ["Jazz"], "r2")
        self.assertEqual(self.undo(run="r2"), 1)
        self.assertEqual((self.files[a], self.files[b]), (["Pop"], []))
        self.assertEqual(self.undo("aaaaaaaaaaa"), 1)
        self.assertEqual(self.files[a], ["Rock"])
        self.assertEqual(self.undo(), 0, "nothing is put back twice")

    def test_a_file_changed_since_is_left_alone(self):
        p = self.song("aaaaaaaaaaa", ["Rock"])
        self.write("aaaaaaaaaaa", ["Pop"])
        self.files[p] = ["Edited By Hand"]
        self.assertEqual(self.undo(), 0)
        self.assertEqual(self.files[p], ["Edited By Hand"])
        self.assertIn("changed since", self.out.getvalue())
        self.assertEqual(self.rows(), [], "it is not tried again next time")

    def test_nothing_to_undo(self):
        self.assertEqual(self.undo(), 0)
        self.assertIn("Nothing to undo", self.out.getvalue())

    def test_command_line_undo_takes_the_lock_and_writes_nothing_else(self):
        p = self.song("aaaaaaaaaaa", ["Rock"])
        self.write("aaaaaaaaaaa", ["Pop"])
        with mock.patch.object(sys, "argv", ["genre-tagger.py", "--state-dir", str(self.tmp), "--undo"]), \
                mock.patch.object(self.gt, "run", side_effect=AssertionError("--undo must not classify")), \
                contextlib.redirect_stdout(self.out):
            self.assertEqual(self.gt.main(), 0)
        self.assertEqual(self.files[p], ["Rock"])
        self.assertFalse((self.tmp / "genre-tagger.lock").exists())

    def test_the_apply_loop_logs_every_write(self):
        src = (REPO / "sonomill" / "tags" / "genre_tagger.py").read_text(encoding="utf-8")
        loop = src[src.index("def run(args):"):]
        self.assertNotIn("            write_genres(files[vid], values)", loop)
        self.assertIn("write_logged(files[vid], vid, values, changes_f, run_id)", loop)


if __name__ == "__main__":
    unittest.main()
