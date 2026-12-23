r"""Library > Recognise (19 Dec 2026, roadmap 48e step 2): write the tags AcoustID found, on the owner's word, with undo.
Runs in a temp folder; tags are read and written through stand-ins (and through mutagen where it is installed).
    python -m unittest tests.test_soundid_page -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.tags import formats, ownership, soundid as S  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_sound_id_test", ROOT / "dashboard" / "panels" / "sound_id.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

HAS_MUTAGEN = importlib.util.find_spec("mutagen") is not None


class Tags:
    """In-memory tags keyed by file name, standing in for formats.read_names / write_names."""
    def __init__(self):
        self.d = {}

    def read(self, p):
        return dict(dict.fromkeys(formats.NAME_FIELDS, ""), **self.d.get(Path(p).name, {}))

    def write(self, p, vals):
        self.d.setdefault(Path(p).name, {}).update(vals)


def found(title, artist, album="Album", score=0.97):
    return {"title": title, "artist": artist, "album": album, "recording": "rec-" + title, "score": score}


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.lib, self.dig = self.root / "lib", self.root / "digest"
        (self.lib / "Mine").mkdir(parents=True)
        self.dig.mkdir()
        self.tags = Tags()
        items, cache = [], {}
        for name, f in (("Mine/a.mp3", found("Real A", "Artist A")), ("Mine/b.flac", found("Real B", "Artist B", album="")),
                        ("Mine/c.mp3", found("Real C", "Artist C"))):
            p = self.lib / name
            p.write_bytes(b"x" * 10)
            self.tags.d[p.name] = {"title": "Track 01", "artist": "", "album": "Old"}
            items.append({"path": name, "now": {"title": "Track 01", "artist": ""}, "found": f})
            cache[name] = {"stamp": S._stamp(p), "at": 1, "found": f}
        (self.dig / "sound-id.json").write_text(json.dumps({"at": 1, "checked": 3, "suggested": 3, "skipped": {}, "problem": "",
                                                           "items": items}), encoding="utf-8")
        (self.dig / "sound-id-cache.json").write_text(json.dumps(cache), encoding="utf-8")

    def apply(self, paths, writable=lambda p: True):
        return S.apply(self.lib, self.dig, paths, writable=writable, read=self.tags.read, write=self.tags.write, now=1797552000)


class Apply(Base):
    def test_writes_logs_and_takes_off_the_list(self):
        r = self.apply(["Mine/a.mp3", "Mine/b.flac"])
        self.assertEqual(r["written"], ["Mine/a.mp3", "Mine/b.flac"])
        self.assertEqual(self.tags.d["a.mp3"], {"title": "Real A", "artist": "Artist A", "album": "Album"})
        self.assertEqual(self.tags.d["b.flac"]["album"], "Old")                 # nothing found for the album: left as it was
        rep = json.loads((self.dig / "sound-id.json").read_text(encoding="utf-8"))
        self.assertEqual([i["path"] for i in rep["items"]], ["Mine/c.mp3"])
        self.assertEqual(rep["suggested"], 1)
        rows = [json.loads(l) for l in (self.dig / "sound-id-undo.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[0]["old"], {"title": "Track 01", "artist": "", "album": "Old"})
        self.assertEqual(rows[1]["new"], {"title": "Real B", "artist": "Artist B"})

    def test_switch_changed_files_and_bad_paths(self):
        (self.lib / "Mine" / "c.mp3").write_bytes(b"changed since the scan")
        r = self.apply(["Mine/a.mp3", "Mine/c.mp3", "../outside.mp3", "Mine/none.mp3"], writable=lambda p: p.name != "a.mp3")
        self.assertEqual((r["written"], r["left_alone"], r["changed"]), ([], ["Mine/a.mp3"], ["Mine/c.mp3"]))
        self.assertEqual(sorted(r["missing"]), ["../outside.mp3", "Mine/none.mp3"])
        self.assertEqual(self.tags.d["a.mp3"]["title"], "Track 01")
        self.assertFalse((self.dig / "sound-id-undo.jsonl").exists())

    def test_undo_puts_back_what_wasnt_edited_since(self):
        run = self.apply(["Mine/a.mp3", "Mine/b.flac"])["run"]
        self.tags.d["b.flac"]["title"] = "Edited by hand"
        r = S.undo(self.lib, self.dig, run, read=self.tags.read, write=self.tags.write)
        self.assertEqual((r["restored"], r["changed"]), (["Mine/a.mp3"], ["Mine/b.flac"]))
        self.assertEqual(self.tags.d["a.mp3"], {"title": "Track 01", "artist": "", "album": "Old"})
        self.assertEqual(self.tags.d["b.flac"]["title"], "Edited by hand")
        with self.assertRaises(S.Refused):
            S.undo(self.lib, self.dig, run, read=self.tags.read, write=self.tags.write)
        self.assertEqual(S.recent(self.dig)[0]["undone"], True)
        with self.assertRaises(S.Refused):
            S.undo(self.lib, self.dig, "sid-nope", read=self.tags.read, write=self.tags.write)

    def test_dismiss_stays_dismissed_after_the_next_scan(self):
        self.assertTrue(S.dismiss(self.dig, "Mine/c.mp3"))
        self.assertFalse(S.dismiss(self.dig, "Mine/c.mp3"))
        lookups = []
        rep = S.scan(self.lib, self.dig, exe="fpcalc", key="k", files=[self.lib / "Mine" / "c.mp3"],
                     read=lambda p: {"title": "Track 01", "artist": "", "genre": []},
                     post=lambda *a, **k: lookups.append(a), log=lambda *a: None)
        self.assertEqual((rep["items"], rep["skipped"]["dismissed"], lookups), ([], 1, []))


@unittest.skipUnless(HAS_MUTAGEN, "mutagen is not installed")
class RealFiles(unittest.TestCase):
    def test_mp3_names_round_trip_and_keep_the_rest(self):
        from _fixtures import make_mp3
        with tempfile.TemporaryDirectory() as td:
            p = make_mp3(str(Path(td) / "s.mp3"), {"TIT2": "Track 01", "TCON": "Rock"}, picture=b"\xff\xd8jpeg")
            self.assertEqual(formats.read_names(p), {"title": "Track 01", "artist": "", "album": ""})
            formats.write_names(p, {"title": "Real", "artist": "Someone", "album": "Their Album"})
            self.assertEqual(formats.read_names(p), {"title": "Real", "artist": "Someone", "album": "Their Album"})
            self.assertEqual(formats.read(p)["genre"], ["Rock"])
            from mutagen.id3 import ID3
            self.assertIn("APIC:old cover", ID3(p))
            formats.write_names(p, {"album": ""})
            self.assertEqual(formats.read_names(p)["album"], "")


class _Confirm(Exception):
    pass


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, m):
        self.logs.append(m)


class FakeProc:
    def __init__(self, *a, **k):
        self.args = a[0]

    def poll(self):
        return None


class Panel(Base):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(P.c, "DIGEST", self.dig), mock.patch.object(P.c, "LIB", self.lib),
                  mock.patch.object(P.subprocess, "Popen", FakeProc),
                  mock.patch.object(formats, "read_names", self.tags.read), mock.patch.object(formats, "write_names", self.tags.write),
                  mock.patch.object(ownership, "writable_filter", return_value=lambda p: True),
                  mock.patch.object(P, "_switch_on", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        P._job.update(p=None, t=0.0)
        self.addCleanup(P._job.update, p=None, t=0.0)
        self.ctx = Ctx()

    def test_get(self):
        g = P.get()
        self.assertEqual(g["summary"], "3 songs recognised by their sound")
        self.assertFalse(g["data"]["write_others"])
        self.assertEqual(len(g["data"]["items"]), 3)

    def test_write_asks_first_then_writes_and_undo_asks_too(self):
        with self.assertRaises(_Confirm) as e:
            P.act("write", {"paths": ["Mine/a.mp3"]}, self.ctx)
        self.assertIn("1 song", str(e.exception))
        self.assertEqual(self.tags.d["a.mp3"]["title"], "Track 01")
        code, r = P.act("write", {"paths": ["Mine/a.mp3"], "confirmed": True}, self.ctx)
        self.assertEqual((code, r["message"]), (200, "Wrote tags into 1 song."))
        self.assertEqual(self.tags.d["a.mp3"]["title"], "Real A")
        run = P.get()["data"]["recent"][0]["run"]
        with self.assertRaises(_Confirm):
            P.act("undo", {"run": run}, self.ctx)
        code, r = P.act("undo", {"run": run, "confirmed": True}, self.ctx)
        self.assertEqual(code, 200)
        self.assertEqual(self.tags.d["a.mp3"]["title"], "Track 01")
        self.assertEqual(P.act("undo", {"run": "sid-x", "confirmed": True}, self.ctx)[0], 404)

    def test_bad_requests_scan_and_dismiss(self):
        self.assertEqual(P.act("write", {"paths": []}, self.ctx)[0], 400)
        self.assertEqual(P.act("write", {"paths": "Mine/a.mp3"}, self.ctx)[0], 400)
        self.assertEqual(P.act("scan", {}, self.ctx)[0], 200)
        self.assertEqual(P._job["p"].args[1:], ["-m", "sonomill.tags.soundid", "scan"])
        self.assertEqual(P.act("scan", {}, self.ctx)[0], 409)
        self.assertEqual(P.act("dismiss", {"path": "Mine/b.flac"}, self.ctx)[1]["message"], "Off the list.")
        self.assertEqual(P.act("nope", {}, self.ctx)[0], 404)

    def test_what_a_scan_needs(self):
        rep = json.loads(S.report_path(self.dig).read_text(encoding="utf-8"))
        S.report_path(self.dig).write_text(json.dumps(dict(rep, problem=S.NO_HELPER)), encoding="utf-8")
        with mock.patch.object(S, "fpcalc_path", return_value=None), mock.patch.object(S, "api_key", return_value=""):
            d = P.get()["data"]
            self.assertEqual((d["needs"]["helper"], d["needs"]["key"], d["problem"]), (False, False, S.NO_HELPER))
        with mock.patch.object(S, "fpcalc_path", return_value="/x/fpcalc"), mock.patch.object(S, "api_key", return_value="k"):
            d = P.get()["data"]
            self.assertEqual((d["needs"]["helper"], d["needs"]["key"], d["problem"]), (True, True, ""))

    def test_the_user_key_is_asked_for_and_sent(self):
        S.report_path(self.dig).write_text(json.dumps({"at": 1, "items": [], "problem": S.NO_USER_KEY}), encoding="utf-8")
        with mock.patch.object(S, "fpcalc_path", return_value="/x"), mock.patch.object(S, "api_key", return_value="k"):
            with mock.patch.object(S, "user_key", return_value=""):
                d = P.get()["data"]
                self.assertEqual((d["needs"]["user_key"], d["problem"]), (False, S.NO_USER_KEY))
            with mock.patch.object(S, "user_key", return_value="mine"):
                self.assertEqual(P.get()["data"]["problem"], "")
        sent = []
        post = lambda url, form: sent.append(form) or {"status": "ok", "results": []}   # noqa: E731
        S.lookup(200, "fp", "app", post=post, user="mine")
        S.lookup(200, "fp", "app", post=post, user="")
        self.assertEqual([f.get("user") for f in sent], ["mine", None])
        with self.assertRaises(S.KeyRefused) as e:
            S.lookup(200, "fp", "app", user="", post=lambda u, f: {"status": "error", "error": {"code": 21, "message": "user key required"}})
        self.assertEqual(str(e.exception), S.NO_USER_KEY)

    def test_acoustids_reason_is_read_from_an_error_answer(self):
        import io
        import urllib.error
        err = lambda body: urllib.error.HTTPError(S.API, 400, "Bad Request", {}, io.BytesIO(body))   # noqa: E731
        with mock.patch.object(S.urllib.request, "urlopen", side_effect=err(b'{"status": "error", "error": {"code": 4, "message": "invalid API key"}}')):
            with self.assertRaises(S.KeyRefused):
                S.lookup(200, "fp", "app", user="x")
        with mock.patch.object(S.urllib.request, "urlopen", side_effect=err(b"<html>")), self.assertRaises(urllib.error.HTTPError):
            S.lookup(200, "fp", "app", user="x")

    def test_get_it_asks_first(self):
        from sonomill.ops import fpcalc
        with mock.patch.object(S, "fpcalc_path", return_value=None), mock.patch.object(S, "api_key", return_value=""), \
                mock.patch.object(fpcalc, "install", return_value="/x/fpcalc") as inst:
            with self.assertRaises(_Confirm) as e:
                P.act("helper", {}, self.ctx)
            self.assertIn("Chromaprint project on GitHub", str(e.exception))
            inst.assert_not_called()
            code, r = P.act("helper", {"confirmed": True}, self.ctx)
            self.assertEqual((code, r["message"]), (200, "fpcalc is ready. Next, add your AcoustID key."))
            inst.side_effect = fpcalc.Failed("The download didn't work just now.")
            self.assertEqual(P.act("helper", {"confirmed": True}, self.ctx), (502, {"error": "The download didn't work just now."}))

    def test_wiring(self):
        self.assertEqual((P.PAGE, P.TAB), ("library", "recognise"))
        self.assertIn("{ id: 'recognise', title: 'Recognise' }", (ROOT / "dashboard/static/app/js/pages.js").read_text(encoding="utf-8"))
        self.assertIn("import('./recognise.js')", (ROOT / "dashboard/static/app/js/pages/library.js").read_text(encoding="utf-8"))
        self.assertIn('id="%s"' % P.ICON, (ROOT / "dashboard/static/app/icons.svg").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
