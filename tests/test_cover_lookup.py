r"""Roadmap 48f step 3b part 3 (20 Dec 2026): "Find a cover" on Library > File check (sonomill/ops/cover_lookup.py).
A "No cover" song is looked up on MusicBrainz and the Cover Art Archive (both replaced here: no network), the picture
found is kept as a candidate, and "Use this cover" writes it into the file after asking, with an Undo.
    python -m unittest tests.test_cover_lookup -v
"""
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.ops import cover_lookup as CL  # noqa: E402
from sonomill.ops import library_health as LH  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_library_health_cover_test", ROOT / "dashboard" / "panels" / "library_health.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

try:
    import mutagen  # noqa: F401
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

REL = "Other Band/01 Song.mp3"
KEY = "f-0123456789abcdef"
RELEASE, GROUP = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"


def picture(side=600, colour=(200, 40, 40)):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (side, side), colour).save(out, "PNG")
    return out.getvalue()


class HTTP404(Exception):
    code = 404


class FakeExt:
    """extsources as cover_lookup uses it: the strict MusicBrainz match, the HTTP fetch and the square JPEG."""

    def __init__(self, match=None, pages=None):
        self.match = match if match is not None else {"status": "matched", "release": RELEASE, "release_group": GROUP,
                                                       "release_title": "First Album"}
        self.pages = pages or {}
        self.asked, self.fetched = [], []

    def settings(self):
        return {}

    def mb_match(self, title, artist, seconds, cfg):
        self.asked.append((title, artist, seconds))
        return self.match

    def _http_bytes(self, url, timeout=30):
        self.fetched.append(url)
        page = self.pages.get(url, HTTP404())
        if isinstance(page, Exception):
            raise page
        return page

    @staticmethod
    def square_jpeg(data):
        from sonomill.fetch import extsources
        return extsources.square_jpeg(data)


def tags(title="Song", artist="Other Band", seconds=200.0):
    return [mock.patch.object(CL._formats(), "read", lambda p: {"title": title, "artist": artist, "genre": []}),
            mock.patch.object(CL._formats(), "length", lambda p: seconds)]


class Look(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.lib, self.dig = Path(self.td.name) / "lib", Path(self.td.name) / "digest"
        (self.lib / "Other Band").mkdir(parents=True)
        (self.lib / REL).write_bytes(b"audio")

    def look(self, ext, **kw):
        ps = [mock.patch.object(CL, "_ext", lambda: ext)] + tags(**kw)
        for p in ps:
            p.start()
        try:
            return CL.look(KEY, REL, self.lib, self.dig, clock=lambda: 1000)
        finally:
            for p in ps:
                p.stop()

    def test_found_on_the_release(self):
        ext = FakeExt(pages={"%s/release/%s/front-500" % (CL.CAA, RELEASE): picture()})
        st = self.look(ext)
        self.assertEqual((st["status"], st["px"], st["release_title"]), ("found", 600, "First Album"))
        self.assertEqual(ext.asked, [("Song", "Other Band", 200.0)])
        saved, data = CL.candidate(self.dig, KEY)
        self.assertTrue(data.startswith(b"\xff\xd8"))                         # a JPEG
        self.assertEqual(CL.states(self.dig)[KEY]["status"], "found")
        self.assertTrue(CL.preview(self.dig, KEY).startswith("data:image/jpeg;base64,"))
        self.assertEqual((self.lib / REL).read_bytes(), b"audio")               # the song is only read
        name = CL.key_of(KEY)
        self.assertEqual(sorted(p.name for p in CL.folder(self.dig).iterdir()), [name + ".jpg", name + ".json"])

    def test_falls_back_to_the_release_group(self):
        url = "%s/release-group/%s/front-500" % (CL.CAA, GROUP)
        ext = FakeExt(pages={url: picture()})
        st = self.look(ext)
        self.assertEqual(st["status"], "found")
        self.assertEqual(ext.fetched[-1], url)

    def test_a_small_picture_is_not_worth_it(self):
        ext = FakeExt(pages={"%s/release/%s/front-500" % (CL.CAA, RELEASE): picture(120)})
        st = self.look(ext)
        self.assertEqual(st["status"], "none")
        self.assertIsNone(CL.candidate(self.dig, KEY)[1])

    def test_no_tags_no_match_and_no_picture(self):
        self.assertIn("no Title or Artist", self.look(FakeExt(), artist="")["why"])
        st = self.look(FakeExt(match={"status": "review", "candidates": []}))
        self.assertEqual(st["status"], "none")
        self.assertIn("closely enough", st["why"])
        st = self.look(FakeExt())                                              # every archive page is a 404
        self.assertEqual(st["status"], "none")
        self.assertIn("First Album", st["why"])

    def test_services_not_answering_are_errors(self):
        self.assertEqual(self.look(FakeExt(match={"status": "error", "why": "URLError"}))["status"], "error")
        pages = {u: OSError("timed out") for u in CL._caa_urls({"release": RELEASE, "release_group": GROUP})}
        st = self.look(FakeExt(pages=pages))
        self.assertEqual(st["status"], "error")
        self.assertIn("Cover Art Archive", st["why"])

    def test_a_path_outside_the_library_is_never_read(self):
        ext = FakeExt()
        with mock.patch.object(CL, "_ext", lambda: ext):
            st = CL.look(KEY, "../outside.mp3", self.lib, self.dig)
        self.assertEqual(st["status"], "none")
        self.assertEqual(ext.asked, [])


class UseAndUndo(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.lib, self.dig = Path(self.td.name) / "lib", Path(self.td.name) / "digest"
        (self.lib / "Other Band").mkdir(parents=True)
        (self.lib / REL).write_bytes(b"audio")
        self.jpeg = FakeExt.square_jpeg(picture())[0]
        CL._save(self.dig, KEY, REL, {"status": "found", "release_title": "First Album", "px": 600}, self.jpeg)
        self.pics = {}

    def write(self, path, data):
        self.pics[Path(path).name] = data

    def test_use_writes_the_candidate_and_undo_takes_it_out(self):
        rec = CL.use(KEY, REL, self.lib, self.dig, write=self.write, has_cover=lambda p: False, clock=lambda: 2000)
        self.assertEqual(self.pics, {"01 Song.mp3": self.jpeg})
        self.assertEqual(CL.state(self.dig, KEY)["status"], "used")
        self.assertEqual(CL.recent(self.dig)[0]["run"], rec["run"])
        removed = []
        res = CL.undo(rec["run"], self.lib, self.dig, read=lambda p: self.jpeg, remove=removed.append)
        self.assertTrue(res["ok"])
        self.assertEqual([p.name for p in removed], ["01 Song.mp3"])
        self.assertTrue(CL.recent(self.dig)[0]["undone"])
        self.assertEqual(CL.state(self.dig, KEY)["status"], "found")         # can be used again
        with self.assertRaises(ValueError):
            CL.undo(rec["run"], self.lib, self.dig, read=lambda p: self.jpeg, remove=removed.append)

    def test_undo_leaves_a_changed_picture_alone(self):
        rec = CL.use(KEY, REL, self.lib, self.dig, write=self.write, has_cover=lambda p: False)
        removed = []
        with self.assertRaises(ValueError) as e:
            CL.undo(rec["run"], self.lib, self.dig, read=lambda p: b"another picture", remove=removed.append)
        self.assertIn("changed", str(e.exception))
        self.assertEqual(removed, [])

    def test_use_refuses(self):
        with self.assertRaises(ValueError):                                    # it has a picture now
            CL.use(KEY, REL, self.lib, self.dig, write=self.write, has_cover=lambda p: True)
        with self.assertRaises(ValueError):                                    # Ogg: not written
            CL.use(KEY, "Other Band/01 Song.ogg", self.lib, self.dig, write=self.write, has_cover=lambda p: False)
        with self.assertRaises(ValueError):                                    # nothing found for this song
            CL.use("f-other", REL, self.lib, self.dig, write=self.write, has_cover=lambda p: False)
        (CL._files(self.dig, KEY)[1]).write_bytes(b"swapped")                  # the candidate file was changed
        with self.assertRaises(ValueError):
            CL.use(KEY, REL, self.lib, self.dig, write=self.write, has_cover=lambda p: False)
        self.assertEqual(self.pics, {})


@unittest.skipUnless(HAVE_MUTAGEN, "mutagen is not installed")
class RealFile(unittest.TestCase):
    def test_mp3_round_trip(self):
        from mutagen.id3 import ID3, TIT2
        with tempfile.TemporaryDirectory() as d:
            lib, dig = Path(d) / "lib", Path(d) / "digest"
            (lib / "Other Band").mkdir(parents=True)
            song = lib / REL
            song.write_bytes(b"")
            t = ID3()
            t.add(TIT2(encoding=3, text="Song"))
            t.save(str(song))
            jpeg = FakeExt.square_jpeg(picture())[0]
            CL._save(dig, KEY, REL, {"status": "found", "px": 600}, jpeg)
            rec = CL.use(KEY, REL, lib, dig)
            self.assertEqual(CL._picture(song), jpeg)
            CL.undo(rec["run"], lib, dig)
            self.assertIsNone(CL._picture(song))
            self.assertEqual(str(ID3(str(song))["TIT2"]), "Song")             # the other tags stay


class _Ask(Exception):
    pass


class Ctx:
    def __init__(self):
        self.logs, self.asked = [], []

    def need_confirm(self, body, sentence):
        self.asked.append(sentence)
        if body.get("confirmed") is not True:
            raise _Ask(sentence)

    def log(self, m):
        self.logs.append(m)


def no_cover(key, path, fix="find_cover"):
    return {"kind": "no_cover", "id": "no_cover:" + key, "keys": [key], "paths": [path], "detail": "no picture",
            "fix": fix, "fix_text": LH.FIX[fix]}


class Panel(unittest.TestCase):
    OWN = "FULL PLAYLIST V2/dQw4w9WgXcQ.mp3"

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.dir = Path(self.td.name)
        self.lib = self.dir / "lib"
        for rel in (REL, self.OWN):
            (self.lib / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.lib / rel).write_bytes(b"audio")
        self.ext = FakeExt(pages={"%s/release/%s/front-500" % (CL.CAA, RELEASE): picture()})
        self.written = []
        for p in [mock.patch.object(P.c, "DIGEST", self.dir), mock.patch.object(P.c, "NAV", self.dir),
                  mock.patch.object(P.c, "LIB", self.lib), mock.patch.object(CL, "_ext", lambda: self.ext),
                  mock.patch.object(CL._formats(), "has_cover", lambda p: False)] + tags():
            p.start()
            self.addCleanup(p.stop)
        self.ext.embed_cover = lambda path, data: self.written.append(Path(path).name)
        (self.dir / "library-health.json").write_text(json.dumps(
            {"at": 1, "files": 2, "items": [no_cover(KEY, REL), no_cover("dQw4w9WgXcQ", self.OWN, "make_cover")],
             "ignored_items": []}), encoding="utf-8")

    def find(self, key):
        code, r = P.act("find_cover", {"id": "no_cover:" + key}, Ctx())
        self.assertEqual(code, 200)
        for t in list(P._looks.values()):
            t.join(5)
        return r

    def test_find_then_use_after_asking(self):
        r = self.find(KEY)
        self.assertTrue(r["looking"])
        cov = P.get()["data"]["covers"][KEY]
        self.assertEqual(cov["status"], "found")
        self.assertTrue(cov["preview"].startswith("data:image/jpeg"))
        ctx = Ctx()
        with mock.patch("sonomill.tags.ownership.write_others", lambda: True):
            with self.assertRaises(_Ask):
                P.act("use_cover", {"id": "no_cover:" + KEY}, ctx)
            self.assertIn("First Album", ctx.asked[0])
            self.assertEqual(self.written, [])
            code, r = P.act("use_cover", {"id": "no_cover:" + KEY, "confirmed": True}, ctx)
        self.assertEqual(code, 200)
        self.assertEqual(self.written, ["01 Song.mp3"])
        data = P.get()["data"]
        self.assertNotIn("no_cover:" + KEY, [it["id"] for it in data["items"]])   # off the list until the next scan
        self.assertEqual(data["cover_fixes"][0]["run"], r["run"])
        with mock.patch.object(CL, "_picture", lambda p: CL._files(self.dir, KEY)[1].read_bytes()), \
                mock.patch.object(CL, "_remove_picture", lambda p: None):
            with self.assertRaises(_Ask):
                P.act("undo_cover", {"run": r["run"]}, Ctx())
            code, u = P.act("undo_cover", {"run": r["run"], "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(P.act("undo_cover", {"run": "cover-nope"}, Ctx())[0], 404)

    def test_songs_sonomill_didnt_add_need_the_switch(self):
        self.find(KEY)
        ctx = Ctx()
        with mock.patch("sonomill.tags.ownership.write_others", lambda: False):
            code, r = P.act("use_cover", {"id": "no_cover:" + KEY, "confirmed": True}, ctx)
        self.assertEqual(code, 400)
        self.assertIn("Write tags into songs", r["error"])
        self.assertEqual((ctx.asked, self.written), ([], []))

    def test_sonomills_own_song_needs_no_switch(self):
        self.find("dQw4w9WgXcQ")
        with mock.patch("sonomill.tags.ownership.write_others", lambda: False):
            code, _r = P.act("use_cover", {"id": "no_cover:dQw4w9WgXcQ", "confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(self.written, ["dQw4w9WgXcQ.mp3"])

    def test_use_before_find_and_bad_ids(self):
        ctx = Ctx()
        with mock.patch("sonomill.tags.ownership.write_others", lambda: True):
            self.assertEqual(P.act("use_cover", {"id": "no_cover:" + KEY, "confirmed": True}, ctx)[0], 400)
        self.assertEqual(P.act("find_cover", {"id": "broken:" + KEY}, ctx)[0], 400)
        self.assertEqual(P.act("find_cover", {"id": "no_cover:gone"}, ctx)[0], 404)
        self.assertEqual(P.act("find_cover", {}, ctx)[0], 400)
        self.assertEqual(self.written, [])

    def test_a_lost_look_reads_as_an_error(self):
        CL.mark_looking(KEY, REL, self.dir)                                   # the dashboard restarted mid-look
        self.assertEqual(P.get()["data"]["covers"][KEY]["status"], "error")

    def test_page_has_the_buttons_and_titles(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "libraryhealth.js").read_text(encoding="utf-8")
        for s in ("data-findcover", "data-usecover", "data-undocover", "use_cover: ['Use this cover?'",
                  "undo_cover: ['Take the cover out?'", "'find_cover'"):
            self.assertIn(s, js)


class Many(unittest.TestCase):
    """Roadmap 48h (22 Dec 2026): covers for a whole list at once."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.lib, self.dig = Path(self.td.name) / "lib", Path(self.td.name) / "digest"
        self.items = []
        for i, rel in enumerate(("Band/First/1.mp3", "Band/First/2.mp3", "Band/First/3.mp3", "Band/Other/1.mp3", "Band/Loose/1.mp3")):
            (self.lib / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.lib / rel).write_bytes(b"audio")
            self.items.append(("k%d" % i, rel))
        self.jpeg = FakeExt.square_jpeg(picture())[0]
        names = {"First": "First Album", "Other": "Other Album"}
        p = mock.patch.object(CL._formats(), "read_names", lambda path: {"album": names.get(Path(path).parent.name, "")})
        p.start()
        self.addCleanup(p.stop)
        self.asked = []

    def look_one(self, title="First Album", status="found"):
        def one(key, rel, lib, digest, cfg=None, clock=None):
            self.asked.append(key)
            doc = {"status": status, "release_title": title, "px": 600, "source": "Cover Art Archive"}
            return CL._save(digest, key, rel, doc, self.jpeg if status == "found" else None, clock=clock)
        return one

    def test_an_album_takes_one_look(self):
        seen = []
        r = CL.look_many(self.items, self.lib, self.dig, step=lambda n, f: seen.append((n, f)), look_one=self.look_one())
        self.assertEqual(self.asked, ["k0", "k3", "k4"], "songs 2 and 3 of First Album share song 1's cover")
        self.assertEqual((r["looked"], r["found"], r["shared"]), (3, 5, 2))
        self.assertEqual(seen[-1], (5, 5))
        self.assertEqual(CL.candidate(self.dig, "k2")[1], self.jpeg)
        CL.look_many(self.items, self.lib, self.dig, look_one=self.look_one())
        self.assertEqual(len(self.asked), 3, "what is found isn't looked up again")

    def test_a_cover_from_another_release_isnt_shared(self):
        CL.look_many(self.items[:3], self.lib, self.dig, look_one=self.look_one(title="Summer Hits 2012"))
        self.assertEqual(self.asked, ["k0", "k1", "k2"])

    def test_nothing_found_rests_a_month_and_errors_are_tried_again(self):
        now = [1000.0]
        one = self.look_one(status="none")
        CL.look_many(self.items[4:], self.lib, self.dig, look_one=one, clock=lambda: now[0])
        CL.look_many(self.items[4:], self.lib, self.dig, look_one=one, clock=lambda: now[0] + 60)
        self.assertEqual(len(self.asked), 1)
        CL.look_many(self.items[4:], self.lib, self.dig, look_one=self.look_one(status="error"), clock=lambda: now[0] + CL.LOOK_AGAIN_S)
        CL.look_many(self.items[4:], self.lib, self.dig, look_one=one, clock=lambda: now[0] + CL.LOOK_AGAIN_S + 1)
        self.assertEqual(len(self.asked), 3)

    def test_stop(self):
        CL.look_many(self.items, self.lib, self.dig, look_one=self.look_one(), stop=lambda: len(self.asked) >= 1)
        self.assertEqual(self.asked, ["k0"])

    def test_a_batch_is_written_and_undone_together(self):
        CL.look_many(self.items, self.lib, self.dig, look_one=self.look_one())
        files, bad = {}, "Band/Other/1.mp3"

        def one(key, rel, lib, digest, clock, batch):
            if rel == bad:
                raise ValueError("no")
            return CL.use(key, rel, lib, digest, write=lambda p, d: files.__setitem__(p, d), has_cover=lambda p: False, clock=clock,
                          batch=batch)
        r = CL.use_many(self.items, self.lib, self.dig, use_one=one)
        self.assertEqual((len(r["used"]), r["skipped"]), (4, [(bad, "no")]))
        row = CL.recent(self.dig)[0]
        self.assertEqual((row["run"], row["songs"], row["undone"]), (r["batch"], 4, False))
        # the path as it was written: resolved, so not always spelled like self.lib (Windows' short temp names)
        changed = next(p for p in files if Path(p).parts[-3:] == ("Band", "First", "2.mp3"))
        files[changed] = b"another picture"
        gone = []
        u = CL.undo(r["batch"], self.lib, self.dig, read=lambda p: files[str(p)], remove=lambda p: gone.append(str(p)))
        self.assertEqual((u["songs"], u["left"], len(gone)), (3, 1, 3))
        self.assertNotIn(changed, gone)

    def test_a_big_batch_keeps_its_whole_undo(self):
        CL._write_json(CL.folder(self.dig) / CL.APPLIED, {"runs": [{"run": "r%d" % i, "batch": "b", "key": "x", "at": 1} for i in range(200)]})
        CL._save(self.dig, "k0", self.items[0][1], {"status": "found"}, self.jpeg)
        CL.use("k0", self.items[0][1], self.lib, self.dig, write=lambda p, d: None, has_cover=lambda p: False)
        self.assertEqual(len(CL.applied(self.dig)), 201)


class PanelMany(Panel):
    def wait(self):
        P._batch["t"].join(10)
        return P.get()["data"]["cover_batch"]

    def test_find_look_through_use_and_undo(self):
        with mock.patch.object(CL._formats(), "read_names", lambda p: {"album": ""}):
            code, _r = P.act("find_covers", {}, Ctx())
            self.assertEqual(code, 200)
            b = self.wait()
        self.assertEqual((b["songs"], b["found"], b["todo"], b["running"]), (2, 2, 0, False))
        self.assertIn("a cover for 2", b["note"])
        cov = P.get()["data"]["covers"]
        self.assertEqual(sorted(k for v in cov.values() for k in v if k.startswith("preview")), ["preview", "preview_of"], "one picture, sent once")
        ctx = Ctx()
        with mock.patch("sonomill.tags.ownership.write_others", lambda: False):
            with self.assertRaises(_Ask):
                P.act("use_covers", {}, ctx)
            self.assertIn("1 song?", ctx.asked[0])
            self.assertIn("1 more stay as they are", ctx.asked[0])
            code, _r = P.act("use_covers", {"confirmed": True}, ctx)
            self.assertEqual(code, 200)
            self.wait()
        self.assertEqual(self.written, ["dQw4w9WgXcQ.mp3"], "a song Sonomill didn't add stays as it is while the switch is off")
        row = P.get()["data"]["cover_fixes"][0]
        self.assertEqual(row["songs"], 1)
        with self.assertRaises(_Ask):
            P.act("undo_cover", {"run": row["run"]}, Ctx())
        jpeg = CL._files(self.dir, "dQw4w9WgXcQ")[1].read_bytes()
        with mock.patch.object(CL, "_picture", lambda p: jpeg), mock.patch.object(CL, "_remove_picture", lambda p: None):
            self.assertEqual(P.act("undo_cover", {"run": row["run"], "confirmed": True}, Ctx())[0], 200)
            self.assertIn("taken out of 1", self.wait()["note"])

    def test_nothing_to_do(self):
        self.assertEqual(P.act("use_covers", {"confirmed": True}, Ctx())[0], 400)
        (self.dir / "library-health.json").write_text(json.dumps({"at": 1, "files": 0, "items": []}), encoding="utf-8")
        self.assertEqual(P.act("find_covers", {}, Ctx())[0], 400)
        self.assertEqual(P.act("stop_covers", {}, Ctx())[0], 200)


if __name__ == "__main__":
    unittest.main()
