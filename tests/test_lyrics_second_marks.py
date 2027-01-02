r"""lyrics-second.py and our own transcriptions (roadmap 16, 9 Dec 2026): a transcription never spreads to other versions of
the song as if it were real lyrics, and a song that only has our transcription is still looked up so real words can replace it."""
import contextlib, io, os, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script  # noqa: E402
from sonomill.lyrics import marks as M  # noqa: E402

S = load_script("sonomill/lyrics/second.py", "lyrics_second_under_test")


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.lib = Path(tempfile.mkdtemp())
        self.led = M.Ledger(self.lib / "ledger.tsv")
        for stem in ("real", "ours", "edited", "none"):
            (self.lib / (stem + ".mp3")).write_bytes(b"x")
        (self.lib / "real.txt").write_text("real words " * 20, encoding="utf-8")
        M.write_new(self.lib / "ours.mp3", ".txt", M.render([(None, "made up words")]), self.led)
        M.write_new(self.lib / "edited.mp3", ".txt", "x\n", self.led).write_text("fixed by a person " * 10, encoding="utf-8")

    def test_only_songs_without_real_lyrics_are_todo(self):
        todo, sidecars = S.scan(str(self.lib), self.led)
        self.assertEqual(sorted(stem for stem, _p in todo), ["none", "ours"])

    def test_our_transcription_is_never_a_family_source(self):
        todo, sidecars = S.scan(str(self.lib), self.led)
        self.assertEqual(sorted(sidecars), ["edited", "real"])

    def test_saving_real_lyrics_sets_ours_aside(self):
        keep = self.lib / "replaced"
        S.save_plain(str(self.lib / "ours.mp3"), "real words now", self.led, keep)
        self.assertEqual((self.lib / "ours.txt").read_text(encoding="utf-8"), "real words now\n")
        self.assertTrue((keep / "ours.txt").exists())


class NotInNavidromeYet(unittest.TestCase):
    def test_a_song_navidrome_has_not_read_yet_waits_for_the_next_night_and_not_a_month(self):
        """2 Jan 2027, from the install check: new songs had no title yet, and were put away as "skip" for 30 days."""
        d = Path(tempfile.mkdtemp())
        lib = d / "library"
        lib.mkdir()
        for stem in ("read", "new"):
            (lib / (stem + ".mp3")).write_bytes(b"x")
        con = sqlite3.connect(d / "nd.db")
        con.execute("create table media_file (path, title, artist, missing)")
        con.execute("insert into media_file values ('read.mp3', 'Glass Harbour', 'Nova Quay', 0)")
        con.commit()
        con.close()
        asked, state = [], d / "state.tsv"
        with mock.patch("sonomill.core.ndread.connect", lambda **k: sqlite3.connect(d / "nd.db")), \
                mock.patch.object(S, "LIB", str(lib)), mock.patch.object(S, "STATE", state), \
                mock.patch.object(S, "TRANSCRIBED_LEDGER", d / "ledger.tsv"), \
                mock.patch.object(S, "lrclib_search", lambda ar, ti, clock: asked.append((ar, ti))), \
                mock.patch.object(S, "lookup", lambda ar, ti, clock: None), \
                mock.patch.object(sys, "argv", ["second.py"]), contextlib.redirect_stdout(io.StringIO()):
            S.main()
        self.assertEqual(asked, [("Nova Quay", "Glass Harbour")])
        self.assertEqual([x.split("\t")[:2] for x in state.read_text(encoding="utf-8").splitlines()[1:]], [["read", "miss2"]])


if __name__ == "__main__":
    unittest.main()
