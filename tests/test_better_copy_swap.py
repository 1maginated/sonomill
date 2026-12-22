r"""Roadmap 55 step 2 (22 Dec 2026): Use the better copy on Library > Health. The better copy takes the other file's place
with its tags, cover and song key; the old file waits in the quarantine; Undo puts it back. Temp library, no Navidrome.
    python -m unittest tests.test_better_copy_swap -v
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.core import songkey  # noqa: E402
from _fixtures import TempCase, make_mp3  # noqa: E402
from sonomill.ops import better_copy as BC  # noqa: E402
from sonomill.ops import health_fix as HF  # noqa: E402
from sonomill.ops import library_health as LH  # noqa: E402
from sonomill.tags import copytags, formats  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_library_health_better_test", ROOT / "dashboard" / "panels" / "library_health.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

import sonopaths  # noqa: E402
MAIN = str(sonopaths.MAIN_NAME)
OWN = MAIN + "/abcdefghijk.mp3"
JPG = b"\xff\xd8\xff\xe0old cover"
FRAMES = {"TIT2": "Song", "TPE1": "Artist", "TALB": "Old Album", "TPE2": "Album Artist", "TRCK": "3/12", "TPOS": "1/2",
          "TDRC": "2019", "TCON": "Phonk"}


def make_flac(path, seconds=1.0, **tags):
    """A small valid FLAC: a STREAMINFO block (44.1 kHz, stereo, 16 bit) and filler; mutagen reads length and tags."""
    import struct
    from mutagen.flac import FLAC
    total = int(44100 * seconds)
    bits = (44100 << 44) | (1 << 41) | (15 << 36) | total
    info = struct.pack(">HH", 4096, 4096) + b"\0" * 6 + bits.to_bytes(8, "big") + b"\0" * 16
    Path(path).write_bytes(b"fLaC" + b"\x80" + len(info).to_bytes(3, "big") + info + b"\xff\xf8" + b"\x55" * 4000)
    f = FLAC(str(path))
    for k, v in tags.items():
        f[k] = v
    f.save()
    return path


def fake_convert(src, dst):
    seconds = formats.length(src) + 0.3
    make_mp3(str(dst), {}, seconds=seconds) if str(dst).endswith(".mp3") else make_flac(dst, seconds)


class Base(TempCase):
    def setUp(self):
        super().setUp()
        self.lib, self.music, self.dig = Path(self.t("music/library")), Path(self.t("music")), Path(self.t("nav/digest"))
        for d in (self.lib, self.dig):
            d.mkdir(parents=True, exist_ok=True)
        env = mock.patch.dict(os.environ, {"SONO_KEY_PINS": self.t("nav/song-key-pins.json")})
        env.start()
        self.addCleanup(env.stop)
        songkey.pins(force=True)
        self.addCleanup(lambda: songkey.pins(force=True))
        for p in (mock.patch.object(BC, "_forget_loudness", lambda keys: self.forgotten.extend(keys)),
                  mock.patch.object(LH, "quality", self.quality)):
            p.start()
            self.addCleanup(p.stop)
        self.forgotten = []
        self.better = self.lib / "Albums/Real/03 Song.flac"
        self.better.parent.mkdir(parents=True)
        make_flac(self.better, 2.0, title="Song", artist="Artist", album="Real Album", tracknumber="3")

    @staticmethod
    def quality(path, reader=None):
        ext = Path(path).suffix.lower()
        kbps = 320 if Path(path).stem == "best" else 128
        return {"fmt": ext[1:].upper(), "lossless": ext == ".flac", "kbps": None if ext == ".flac" else kbps,
                "label": "FLAC, lossless" if ext == ".flac" else "%s, %d kbps" % (ext[1:].upper(), kbps)}

    def mp3(self, rel, seconds=2.0, **over):
        f = self.lib / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        make_mp3(str(f), dict(FRAMES, **over), picture=JPG, seconds=seconds)
        return f

    def item(self, *others, better="Albums/Real/03 Song.flac"):
        return {"kind": "same_song", "id": "same_song:x", "keys": [], "paths": [better] + list(others), "better": better}

    def swap(self, item, **kw):
        return BC.swap(item, self.lib, self.music, self.dig, converter=kw.pop("converter", fake_convert),
                       busy=lambda: False, **kw)

    def files(self):
        return sorted(p.relative_to(self.lib).as_posix() for p in self.lib.rglob("*") if p.is_file())


class Swap(Base):
    def test_a_song_sonomill_added_stays_an_mp3_under_its_name(self):
        old = self.mp3(OWN).read_bytes()
        album = self.better.read_bytes()
        res = self.swap(self.item(OWN))
        self.assertEqual(self.files(), ["Albums/Real/03 Song.flac", OWN])
        self.assertEqual(self.better.read_bytes(), album)                      # the album copy is untouched
        from mutagen.id3 import ID3
        t = ID3(str(self.lib / OWN))
        self.assertEqual({k: str(t[k]) for k in FRAMES}, FRAMES)
        self.assertEqual(t.getall("APIC")[0].data, JPG)
        self.assertEqual(songkey.pins(force=True), {})
        q = self.music / HF.QUAR_NAME / res["run"]
        self.assertEqual((q / OWN).read_bytes(), old)
        self.assertFalse((q / ".new").exists())
        self.assertEqual(self.forgotten, ["abcdefghijk"])
        self.assertIn("MP3, 320 kbps", res["message"])

    def test_both_stores_of_one_song_change_together(self):
        self.mp3(OWN)
        self.mp3("_store/abcdefghijk.mp3")
        self.assertEqual(self.swap(self.item("_store/abcdefghijk.mp3"))["swapped"], 2)
        self.assertEqual((self.lib / OWN).read_bytes(), (self.lib / "_store/abcdefghijk.mp3").read_bytes())

    def test_a_song_of_your_own_takes_the_better_format_and_keeps_its_key(self):
        self.mp3("Mine/03 song.mp3")
        (self.lib / "Mine/03 song.lrc").write_text("[00:01.00]la", encoding="utf-8")
        key = songkey.of("Mine/03 song.mp3", str(self.lib))
        lst = self.lib / "Mine.m3u8"
        lst.write_bytes(b"Mine/03 song.mp3\n")
        res = self.swap(self.item("Mine/03 song.mp3"))
        self.assertEqual(self.files(), ["Albums/Real/03 Song.flac", "Mine.m3u8", "Mine/03 song.flac", "Mine/03 song.lrc"])
        self.assertEqual(lst.read_bytes(), b"Mine/03 song.flac\n")
        self.assertEqual(songkey.of("Mine/03 song.flac", str(self.lib)), key)
        from mutagen.flac import FLAC
        f = FLAC(str(self.lib / "Mine/03 song.flac"))
        self.assertEqual((f["title"], f["album"], f["albumartist"], f["tracknumber"], f["tracktotal"], f["discnumber"], f["date"]),
                         (["Song"], ["Old Album"], ["Album Artist"], ["3"], ["12"], ["1"], ["2019"]))
        self.assertEqual(f.pictures[0].data, JPG)
        # undo: the MP3 is back under its key, the FLAC waits in the quarantine
        r = HF.undo(res["run"], self.lib, self.dig)
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.files(), ["Albums/Real/03 Song.flac", "Mine.m3u8", "Mine/03 song.lrc", "Mine/03 song.mp3"])
        self.assertEqual(lst.read_bytes(), b"Mine/03 song.mp3\n")
        self.assertEqual(songkey.pins(force=True), {})
        self.assertEqual(songkey.of("Mine/03 song.mp3", str(self.lib)), key)
        self.assertTrue((self.music / HF.QUAR_NAME / res["run"] / "replaced/Mine/03 song.flac").is_file())
        self.assertFalse(HF.undo(res["run"], self.lib, self.dig)["ok"])

    def test_undo_in_place(self):
        old = self.mp3(OWN).read_bytes()
        os.utime(self.lib / OWN, (1000, 1000))
        run = self.swap(self.item(OWN))["run"]
        self.assertNotEqual((self.lib / OWN).read_bytes(), old)
        self.assertEqual(HF.recent(self.dig)[0]["kind"], "better")
        self.assertEqual(HF.recent(self.dig)[0]["paths"], [OWN])
        self.assertTrue(HF.undo(run, self.lib, self.dig)["ok"])
        self.assertEqual((self.lib / OWN).read_bytes(), old)
        self.assertGreater((self.lib / OWN).stat().st_mtime, time.time() - 600)     # so Navidrome reads it again
        self.assertEqual(HF.recent(self.dig)[0]["status"], "undone")

    def test_a_better_mp3_is_copied_not_converted(self):
        self.mp3(OWN)
        self.mp3("Albums/best.mp3", TIT2="Song", TALB="Another")
        self.swap(self.item(OWN, better="Albums/best.mp3"), converter=lambda *a: self.fail("no conversion needed"))
        self.assertEqual(formats.read_names(self.lib / OWN)["album"], "Old Album")


class NothingHalfDone(Base):
    def refuse(self, item, word, **kw):
        before = {f: (self.lib / f).read_bytes() for f in self.files()}
        with self.assertRaises(ValueError) as e:
            self.swap(item, **kw)
        self.assertIn(word, str(e.exception))
        self.assertEqual({f: (self.lib / f).read_bytes() for f in self.files()}, before)
        self.assertEqual(songkey.pins(force=True), {})
        self.assertEqual(HF.recent(self.dig), [])
        self.assertFalse((self.music / HF.QUAR_NAME).exists())

    def test_the_new_name_is_taken(self):
        self.mp3("Mine/a.mp3")
        make_flac(self.lib / "Mine/a.flac", 2.0)
        self.refuse(self.item("Mine/a.mp3"), "already there")

    def test_a_different_length_now(self):
        self.mp3(OWN, seconds=9.0)
        self.refuse(self.item(OWN), "same length")

    def test_no_better_copy(self):
        self.mp3(OWN)
        self.refuse(dict(self.item(OWN), better=None), "clearly better")

    def test_a_conversion_that_fails(self):
        self.mp3(OWN)

        def broken(src, dst):
            raise ValueError("The better copy couldn't be converted (boom).")
        self.refuse(self.item(OWN), "boom", converter=broken)

    def test_a_short_conversion(self):
        self.mp3(OWN)
        self.refuse(self.item(OWN), "didn't come out right", converter=lambda s, d: make_mp3(str(d), {}, seconds=0.2))

    def test_a_move_that_fails_half_way_puts_everything_back(self):
        self.mp3("Mine/a.mp3")
        self.mp3("Mine/b.mp3")
        real, n = os.replace, []

        def move(a, b):
            n.append(b)
            if b.endswith("b.flac"):
                raise PermissionError(13, "in use")
            Path(b).parent.mkdir(parents=True, exist_ok=True)
            real(a, b)
        self.refuse(self.item("Mine/a.mp3", "Mine/b.mp3"), "in use", move=move)
        self.assertGreater(len(n), 4)

    def test_a_nightly_job_is_writing(self):
        self.mp3(OWN)
        with self.assertRaises(ValueError) as e:
            BC.swap(self.item(OWN), self.lib, self.music, self.dig, converter=fake_convert, busy=lambda: True)
        self.assertIn("nightly job", str(e.exception))


class Tags(Base):
    WANT = {"title": ["Song"], "artist": ["A", "B"], "album": ["Alb"], "albumartist": ["AA"], "date": ["2019-02-03"],
            "releasedate": ["2020"], "genre": ["Pop", "Phonk"], "tracknumber": ["3"], "tracktotal": ["12"],
            "discnumber": ["1"], "disctotal": ["2"], "musicbrainz_trackid": ["11111111-2222-3333-4444-555555555555"],
            "musicbrainz_albumid": ["99999999-2222-3333-4444-555555555555"], "compilation": ["1"], "lyrics": ["la la"],
            "bpm": ["120"], "sonomill_genre": ["Phonk"]}

    def test_id3_to_flac_and_back(self):
        flac, mp3 = Path(self.t("a.flac")), Path(self.t("b.mp3"))
        make_flac(flac, 1.0, replaygain_track_gain="-3 dB", **self.WANT)
        make_mp3(str(mp3), {"TIT2": "Other", "TCOM": "Someone"})
        copytags.copy_all(flac, mp3)
        got, _ = copytags._read_id3(mp3)
        self.assertEqual(got, self.WANT)
        flac2 = make_flac(Path(self.t("c.flac")), 1.0, title="Wrong", composer="x")
        copytags.copy_all(mp3, flac2)
        self.assertEqual(copytags._read_vorbis(flac2)[0], self.WANT)

    def test_loudness_stays_behind_between_mp3s(self):
        from mutagen.id3 import ID3, TXXX
        a, b = make_mp3(self.t("a.mp3"), FRAMES, picture=JPG), make_mp3(self.t("b.mp3"), {"TCOM": "x"})
        t = ID3(a)
        t.add(TXXX(encoding=3, desc="REPLAYGAIN_TRACK_GAIN", text=["-3 dB"]))
        t.add(TXXX(encoding=3, desc="SONOMILL_TITLE", text=["raw"]))
        t.save(a)
        copytags.copy_all(a, b)
        got = ID3(b)
        self.assertNotIn("TXXX:REPLAYGAIN_TRACK_GAIN", got)
        self.assertEqual(str(got["TXXX:SONOMILL_TITLE"]), "raw")
        self.assertNotIn("TCOM", got)


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class RealAudio(Base):
    def sound(self, rel, *args, seconds=3):
        f = self.lib / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=%d" % seconds, *args, str(f)],
                       check=True)
        return f

    def test_every_pairing_keeps_the_tags(self):
        aac, opus = ["-c:a", "aac", "-b:a", "128k"], ["-c:a", "libopus", "-b:a", "64k"]
        for better, bargs, old, oargs in (("w.wav", [], "o.mp3", ["-b:a", "128k"]), ("a.m4a", ["-c:a", "alac"], "o.opus", opus),
                                          ("f.flac", [], "o.m4a", aac), ("best.m4a", aac, "o.mp3", ["-b:a", "64k"]),
                                          ("best.mp3", ["-b:a", "320k"], "o.m4a", aac), ("best.opus", opus, "o.m4a", aac)):
            with self.subTest(better=better, old=old):
                src, was = self.sound("B/" + better, *bargs), self.sound("O/" + old, *oargs)
                want = {k: v for k, v in Tags.WANT.items()}
                copytags._WRITE[formats.kind(was)](was, want, [("image/jpeg", 3, "", JPG)])
                lossless = not better.startswith("best")
                with mock.patch.object(LH, "quality", lambda p, reader=None: {"lossless": lossless and "/B/" in Path(p).as_posix(), "kbps": 320 if "/B/" in Path(p).as_posix() else 64, "label": "x", "fmt": "x"}):
                    res = self.swap(self.item("O/" + old, better="B/" + better), converter=BC.convert)
                new = next(p for p in (self.lib / "O").iterdir())
                self.assertEqual(new.suffix, ".flac" if lossless else Path(better).suffix)
                got, pics = copytags._READ[formats.kind(new)](new)
                self.assertEqual(got, want)
                self.assertEqual(pics[0][3], JPG)
                HF.undo(res["run"], self.lib, self.dig)
                self.assertEqual([p.name for p in (self.lib / "O").iterdir()], [old])
                was.unlink()

    def test_320_kbps(self):
        self.sound("B/x.flac", "-ar", "96000")
        dst = Path(self.t("x.mp3"))
        BC.convert(self.lib / "B/x.flac", dst)
        from mutagen.mp3 import MP3
        self.assertEqual(MP3(str(dst)).info.bitrate, 320000)


class OnThePage(Base):
    class Ctx:
        def __init__(self):
            self.asked, self.lines = [], []

        def need_confirm(self, body, text):
            if not body.get("confirmed"):
                self.asked.append(text)
                raise RuntimeError("asked")

        def log(self, line):
            self.lines.append(line)

    def setUp(self):
        super().setUp()
        P._swap.update(id=None, t=None, last={})
        for n, v in (("LIB", self.lib), ("MUSIC", self.music)):
            p = mock.patch.object(P.c, n, v)
            p.start()
            self.addCleanup(p.stop)
        for p in (mock.patch.object(P, "_digest", lambda: self.dig), mock.patch.object(BC, "_busy", lambda: False),
                  mock.patch.object(BC, "convert", fake_convert)):
            p.start()
            self.addCleanup(p.stop)
        self.mp3("Mine/a.mp3")
        self.it = self.item("Mine/a.mp3")
        (self.dig / "library-health.json").write_text(json.dumps({"items": [self.it], "counts": {}}), encoding="utf-8")

    def test_asks_first_then_swaps_in_the_background_and_leaves_the_list(self):
        ctx = self.Ctx()
        with self.assertRaises(RuntimeError):
            P.act("better", {"id": "same_song:x"}, ctx)
        self.assertIn("Mine/a.mp3", ctx.asked[0])
        self.assertEqual(self.files(), ["Albums/Real/03 Song.flac", "Mine/a.mp3"])
        code, res = P.act("better", {"id": "same_song:x", "confirmed": True}, ctx)
        self.assertEqual((code, res["started"]), (200, True))
        P._swap["t"].join(20)
        self.assertEqual(P._better_state(), {})
        self.assertEqual(self.files(), ["Albums/Real/03 Song.flac", "Mine/a.flac"])
        self.assertIsNone(P._find("same_song:x"))

    def test_says_why_it_did_not_work(self):
        with mock.patch.object(BC, "swap", side_effect=ValueError("There isn't enough free disk space for the new copy.")):
            P.act("better", {"id": "same_song:x", "confirmed": True}, self.Ctx())
            P._swap["t"].join(20)
        self.assertEqual(P._better_state()["same_song:x"]["why"], "There isn't enough free disk space for the new copy.")

    def test_bad_requests(self):
        self.assertEqual(P.act("better", {"id": "copies:x"}, self.Ctx())[0], 400)
        self.assertEqual(P.act("better", {"id": "same_song:gone"}, self.Ctx())[0], 404)


class LeavesTheList(Base):
    def test_a_swapped_pair_is_known_until_undone(self):
        self.mp3("Mine/a.mp3")
        run = self.swap(self.item("Mine/a.mp3"))["run"]
        self.assertEqual(BC.swapped_pairs(self.dig), {("mine/a.flac", "albums/real/03 song.flac")})
        HF.undo(run, self.lib, self.dig)
        self.assertEqual(BC.swapped_pairs(self.dig), set())


if __name__ == "__main__":
    unittest.main()
