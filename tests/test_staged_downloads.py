r"""Staged downloads (10 Dec 2026, borrowed from musikat): a song joins the library whole, in one step.

No yt-dlp, no network: subprocess.run is replaced by a fake that writes the mp3 where yt-dlp's -o template says. Covered: yt-dlp
writes into the hidden staging folder, never the library; the finished file is moved in and archive.txt gets its line only
then; a cut-off download leaves no file and no archive line; a half-written copy from a killed run is never published; a song
already in the library is not overwritten; the staging folder carries a .ndignore; old leftovers are cleared; the move works
across drives (copy to a hidden .part, then replace); SoundCloud/Bandcamp promote uses the same move.
"""
import errno, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from sonomill.core import durable
from sonomill.fetch import sources

VID = "abcdefghijk"


class Staged(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-stage-"))
        self.lib = self.tmp / "library" / "Main"
        self.lib.mkdir(parents=True)
        self.saved = sources.ARCHIVE
        sources.ARCHIVE = self.tmp / "archive.txt"
        self.seen_in_library_during_run = None

    def tearDown(self):
        sources.ARCHIVE = self.saved

    def _fake_run(self, exc=None, body=b"\xff\xfb" * 10):
        def run(cmd, **kw):
            out = cmd[cmd.index("-o") + 1].replace("%(id)s", VID).replace("%(ext)s", "mp3")
            Path(out).write_bytes(body)
            (Path(out).parent / (VID + ".webp")).write_bytes(b"thumb")   # a leftover yt-dlp would normally remove
            self.seen_in_library_during_run = (self.lib / (VID + ".mp3")).exists()
            if exc:
                raise exc
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return run

    def _download(self, **kw):
        with mock.patch.object(sources.subprocess, "run", self._fake_run(**kw)), \
                mock.patch("sonomill.covers.router.apply_new_cover"):
            return sources.YouTubePlaylist("", cookies=False).download(VID, self.lib)

    def test_downloads_into_staging_then_moves_in(self):
        self.assertEqual(self._download(), (True, ""))
        self.assertFalse(self.seen_in_library_during_run, "yt-dlp must not write into the library itself")
        self.assertTrue((self.lib / (VID + ".mp3")).exists())
        stage = self.lib / sources.STAGING
        self.assertEqual(sorted(p.name for p in stage.iterdir()), [".ndignore"], "nothing of the song is left in staging")
        self.assertIn("youtube " + VID, sources.ARCHIVE.read_text())

    def test_archive_is_written_by_sonomill_not_yt_dlp(self):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return self._fake_run()(cmd, **kw)
        with mock.patch.object(sources.subprocess, "run", run), mock.patch("sonomill.covers.router.apply_new_cover"):
            sources.YouTubePlaylist("", cookies=False).download(VID, self.lib)
        self.assertNotIn("--download-archive", calls[0])

    def test_cut_off_download_leaves_nothing(self):
        ok, err = self._download(exc=subprocess.TimeoutExpired("yt-dlp", 1))
        self.assertFalse(ok)
        self.assertEqual(err, "TimeoutExpired")
        self.assertFalse((self.lib / (VID + ".mp3")).exists())
        self.assertFalse((self.lib / sources.STAGING / (VID + ".mp3")).exists())
        self.assertFalse(sources.ARCHIVE.exists())

    def test_half_written_leftover_is_not_published(self):
        stage = sources.staging_dir(self.lib)
        (stage / (VID + ".mp3")).write_bytes(b"half")
        with mock.patch.object(sources.subprocess, "run", side_effect=OSError("no yt-dlp")):
            ok, _ = sources.YouTubePlaylist("", cookies=False).download(VID, self.lib)
        self.assertFalse(ok)
        self.assertFalse((self.lib / (VID + ".mp3")).exists())

    def test_existing_song_is_not_overwritten(self):
        (self.lib / (VID + ".mp3")).write_bytes(b"keep")
        self.assertEqual(self._download(), (True, ""))
        self.assertEqual((self.lib / (VID + ".mp3")).read_bytes(), b"keep")

    def test_staging_folder_is_hidden_from_navidrome(self):
        stage = sources.staging_dir(self.lib)
        self.assertTrue(stage.name.startswith("."))
        self.assertIn("*", (stage / ".ndignore").read_text().splitlines())

    def test_old_leftovers_are_cleared(self):
        stage = sources.staging_dir(self.lib)
        old, new = stage / "zzzzzzzzzzz.webm.part", stage / "yyyyyyyyyyy.webm.part"
        old.write_bytes(b"x")
        new.write_bytes(b"x")
        t = time.time() - sources.STAGING_KEEP_S - 60
        os.utime(old, (t, t))
        sources.staging_dir(self.lib)
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
        self.assertTrue((stage / ".ndignore").exists())

    def test_archive_line_written_once(self):
        sources.archive_add(VID)
        sources.archive_add(VID)
        self.assertEqual(sources.ARCHIVE.read_text().count(VID), 1)


class MoveIntoPlace(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-move-"))
        self.src, self.dst = self.tmp / "a.mp3", self.tmp / "lib" / "a.mp3"
        self.src.write_bytes(b"song")
        self.dst.parent.mkdir()

    def test_same_drive_is_one_replace(self):
        durable.move_into_place(self.src, self.dst)
        self.assertEqual(self.dst.read_bytes(), b"song")
        self.assertFalse(self.src.exists())

    def test_other_drive_copies_to_hidden_part_then_replaces(self):
        real = os.replace
        seen = []

        def replace(a, b):
            if a == os.fspath(self.src):
                raise OSError(errno.EXDEV, "Invalid cross-device link")
            seen.append(os.path.basename(a))
            return real(a, b)
        with mock.patch.object(durable.os, "replace", replace):
            durable.move_into_place(self.src, self.dst)
        self.assertEqual(seen, [".a.mp3.part"])
        self.assertEqual(self.dst.read_bytes(), b"song")
        self.assertFalse(self.src.exists())
        self.assertEqual(sorted(p.name for p in self.dst.parent.iterdir()), ["a.mp3"])

    def test_windows_other_drive_error_is_recognised(self):
        e = OSError("The system cannot move the file to a different disk drive")
        e.winerror = 17
        self.assertTrue(durable._other_drive(e))
        self.assertFalse(durable._other_drive(PermissionError("in use")))

    def test_other_errors_are_raised(self):
        with mock.patch.object(durable.os, "replace", side_effect=FileNotFoundError()):
            with self.assertRaises(FileNotFoundError):
                durable.move_into_place(self.src, self.dst)

    def test_promote_uses_the_safe_move(self):
        src = (REPO / "sonomill" / "fetch" / "extsources.py").read_text(encoding="utf-8")
        self.assertIn("durable.move_into_place(src, dest)", src)
        self.assertNotIn("src.replace(dest)", src)


if __name__ == "__main__":
    unittest.main()
