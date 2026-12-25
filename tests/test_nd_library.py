"""Settings > Library and Missing files on File check (roadmap 78h, 24 Dec 2026), against a stand-in for Navidrome's interface.
    python -m unittest tests.test_nd_library -v
"""
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import sonopaths  # noqa: E402
from panels import nd_library as P  # noqa: E402
from sonomill.accounts import navidrome as nd_admin  # noqa: E402
from sonomill.core import ndread  # noqa: E402
from sonomill.settings import ndlibrary as S  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js" / "pages"


class Asked(Exception):
    pass


class Ctx:
    def __init__(self):
        self.lines = []

    def need_confirm(self, body, text):
        if not body.get("confirmed"):
            raise Asked(text)

    def log(self, text):
        self.lines.append(text)


class Fake:
    def __init__(self):
        self.libs = [{"id": 1, "name": "Music", "path": "/music", "defaultNewUsers": True, "totalSongs": 900, "remotePath": "keep me", "lastScanAt": "2026-12-24T10:00:00Z"},
                     {"id": 2, "name": "u2", "path": "/listeners/u2", "totalSongs": 40}, {"id": 3, "name": "Family", "path": "/listeners/_shared/family", "totalSongs": 12},
                     {"id": 4, "name": "Old CDs", "path": "/cds", "totalSongs": 100, "lastScanAt": "0001-01-01T00:00:00Z"}]
        self.calls, self.scanning = [], False

    def libraries(self):
        return [dict(x) for x in self.libs]

    def save_library(self, i, rec):
        self.calls.append(("save", i, rec))
        self.libs = [rec if x["id"] == i else x for x in self.libs]

    def add_library(self, rec):
        self.calls.append(("add", rec))
        if rec["path"] == "/nowhere":
            raise RuntimeError("POST /api/library -> HTTP 400")
        self.libs.append(dict(rec, id=9))

    def forget_missing(self, ids):
        self.calls.append(("forget", list(ids)))

    def subsonic(self, ep, **kw):
        self.calls.append((ep, kw))
        if ep == "startScan":
            self.scanning = True
        return {"scanStatus": {"scanning": self.scanning, "count": 7, "lastScan": "2026-12-24T10:00:00Z"}}


class Case(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.lib = Path(d.name) / "library"
        self.lib.mkdir()
        (self.lib / "a.mp3").write_bytes(b"x")
        self.db = Path(d.name) / "nd.db"
        self.nd = Fake()
        self.songs([("m1", "Main/gone 1.mp3", 1, 1), ("m2", "Main/gone <2>.mp3", 1, 1), ("m3", "PRIVATE song.mp3", 2, 1)] + [("h%d" % i, "Main/%d.mp3" % i, 1, 0) for i in range(10)])
        for m in (mock.patch.object(S, "_api", lambda: self.nd), mock.patch.object(sonopaths, "LIB", self.lib), mock.patch.object(ndread, "roots", lambda *a, **k: ("/music", "/listeners")),
                  mock.patch.object(ndread, "connect", lambda *a, **k: sqlite3.connect(self.db))):
            m.start()
            self.addCleanup(m.stop)

    def songs(self, rows):
        self.db.unlink(missing_ok=True)
        con = sqlite3.connect(self.db)
        con.executescript("create table media_file (id text, path text, library_id int, missing int); create table library (id int, path text);")
        con.executemany("insert into media_file values (?, ?, ?, ?)", rows)
        con.executemany("insert into library values (?, ?)", [(x["id"], x["path"]) for x in self.nd.libs])
        con.commit()
        con.close()

    def act(self, action, **body):
        return P.act(action, dict(body, confirmed=True), Ctx())

    def did(self, what):
        return [c[1:] for c in self.nd.calls if c[0] == what]


class Counts(Case):
    def test_settings_says_when_the_songs_are_in_more_than_one_library(self):
        """25 Dec 2026: 2,914 in Settings and 2,745 in Library, and nothing said that Settings counts the listeners' songs too."""
        from sonomill.settings import menu
        self.songs([("a%d" % i, "a/%d.mp3" % i, 1, 0) for i in range(5)] + [("b", "b.mp3", 2, 0), ("gone", "c.mp3", 3, 1)])
        self.assertEqual((ndread.song_count(), menu._library({})), ((6, 2), "6 songs in 2 libraries"))
        self.songs([("a", "a.mp3", 1, 0), ("gone", "c.mp3", 2, 1)])
        self.assertEqual((ndread.song_count(), menu._library({})), ((1, 1), "1 song"))


class Libraries(Case):
    def test_the_list_puts_the_main_one_first_and_knows_which_are_sonomills(self):
        d = P.get()["data"]
        self.assertEqual([(x["name"], x["kind"], x["own"]) for x in d["libraries"]],
                         [("Music", "main", True), ("Old CDs", "other", True), ("Family", "shared", False), ("u2", "listener", False)])
        self.assertEqual((d["libraries"][0]["songs"], d["libraries"][1]["scanned"], d["error"]), (900, "", ""))

    def test_a_change_asks_first_and_keeps_the_rest_of_the_record(self):
        with self.assertRaises(Asked) as a:
            P.act("library", {"id": 1, "default": False}, Ctx())
        self.assertIn("Music", str(a.exception))
        self.assertEqual(self.did("save"), [])
        self.assertEqual(self.act("library", id=1, name=" My music ", default=False)[0], 200)
        i, rec = self.did("save")[0]
        self.assertEqual((i, rec["name"], rec["defaultNewUsers"], rec["path"], rec["remotePath"]), (1, "My music", False, "/music", "keep me"))
        self.assertEqual(self.act("library", id=1, name="My music")[1]["message"], "Nothing changed.")

    def test_what_sonomill_made_is_locked(self):
        for i in (2, 3):
            code, r = self.act("library", id=i, name="Mine", default=True)
            self.assertEqual(code, 400)
            self.assertIn("Sonomill made this library", r["error"])
        self.assertEqual(self.act("library", id=77, name="x")[0], 400)
        self.assertEqual(self.act("library", id=1, name="<b>")[0], 400)
        self.assertEqual(self.did("save"), [])

    def test_adding_one(self):
        self.assertEqual(self.act("add", name="Jazz", path="/jazz")[0], 200)
        self.assertEqual(self.did("add"), [({"name": "Jazz", "path": "/jazz", "defaultNewUsers": False},)])
        for name, path in (("X", "/music/sub"), ("X", "/"), ("X", "/listeners/u2"), ("X", "jazz"), ("X", ""), ("", "/x"), ("music", "/x")):
            self.assertEqual(self.act("add", name=name, path=path)[0], 400, (name, path))
        self.assertEqual(len(self.did("add")), 1)
        code, r = self.act("add", name="Y", path="/nowhere")
        self.assertEqual(code, 400)
        self.assertIn("mount it", r["error"])


class Scan(Case):
    def test_a_quick_one_starts_at_once_and_only_one_runs(self):
        code, r = P.act("scan", {}, Ctx())
        self.assertEqual((code, r["data"]["scan"]["running"], self.did("startScan")), (200, True, [({"fullScan": "false"},)]))
        self.assertEqual(P.act("scan", {}, Ctx())[0], 400)

    def test_reading_every_file_asks_first(self):
        with self.assertRaises(Asked):
            P.act("scan", {"full": True}, Ctx())
        self.assertEqual(self.act("scan", full=True)[0], 200)
        self.assertEqual(self.did("startScan"), [({"fullScan": "true"},)])

    def test_navidrome_down_is_said_not_raised(self):
        with mock.patch.object(S, "_api", side_effect=S.Refused("no login")):
            r = P.get()
            self.assertEqual((r["status"], r["data"]["error"], r["data"]["scan"]), ("info", "no login", None))
            self.assertEqual(self.act("scan"), (400, {"error": "no login"}))
        with mock.patch.object(self.nd, "subsonic", side_effect=OSError("down")):
            self.assertIn("didn't answer", P.get()["data"]["error"])
            self.assertEqual(self.act("scan")[0], 502)


class Missing(Case):
    def test_names_of_a_listeners_songs_stay_private(self):
        m = P.get()["data"]["missing"]
        self.assertEqual((m["count"], [f["id"] for f in m["files"]], m["listeners"], m["blocked"]), (3, ["m1", "m2"], 1, ""))
        self.assertNotIn("PRIVATE", json.dumps(m))

    def test_one_and_all(self):
        with self.assertRaises(Asked) as a:
            P.act("missing", {"all": True}, Ctx())
        self.assertIn("3 songs", str(a.exception))
        self.assertIn("can't be undone", str(a.exception))
        self.assertEqual(self.act("missing", id="m1")[0], 200)
        self.assertEqual(self.act("missing", all=True)[0], 200)
        self.assertEqual([sorted(x[0]) for x in self.did("forget")], [["m1"], ["m1", "m2", "m3"]])

    def test_never_without_naming_what(self):
        for body in ({}, {"id": ""}, {"id": None}, {"all": "yes"}, {"id": "h1"}, {"id": "nope"}):
            self.assertEqual(self.act("missing", **body)[0], 400, body)
        self.assertEqual(self.did("forget"), [])
        api = nd_admin.NativeAPI.__new__(nd_admin.NativeAPI)
        with self.assertRaises(ValueError):                             # an empty list would make Navidrome forget all of them
            api.forget_missing([])

    def test_a_drive_that_is_unplugged_forgets_nothing(self):
        (self.lib / "a.mp3").unlink()
        self.assertIn("music folder", P.get()["data"]["missing"]["blocked"])
        self.assertEqual(self.act("missing", all=True)[0], 400)
        (self.lib / "a.mp3").write_bytes(b"x")
        self.songs([("m%d" % i, "%d.mp3" % i, 1, 1) for i in range(6)] + [("h", "h.mp3", 1, 0)])
        self.assertIn("More songs are missing", P.get()["data"]["missing"]["blocked"])
        self.assertEqual(self.act("missing", id="m1")[0], 400)
        self.assertEqual(self.did("forget"), [])

    def test_many_go_in_parts(self):
        S.forget([str(i) for i in range(120)], self.nd)
        self.assertEqual([len(x[0]) for x in self.did("forget")], [50, 50, 20])

    def test_the_request_names_each_id(self):
        api = nd_admin.NativeAPI.__new__(nd_admin.NativeAPI)
        with mock.patch.object(nd_admin.NativeAPI, "_raw", return_value={}) as raw:
            api.forget_missing(["a", "b&c"])
        raw.assert_called_once_with("DELETE", "/api/missing?id=a&id=b%26c")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(Case):
    def js(self, name, code, **data):
        pre = "globalThis.document = {addEventListener(){}, documentElement: {dataset: {}}, querySelector(){return null}}; globalThis.localStorage = {getItem(){return null}, setItem(){}}; globalThis.location = {hash: ''}; globalThis.matchMedia = () => ({matches: false, addEventListener(){}}); globalThis.addEventListener = () => {};\n"
        src = pre + "const D = %s; const P = await import(%s);\nconsole.log(JSON.stringify(%s)); process.exit(0);" % (json.dumps(data), json.dumps((JS / name).as_uri()), code)
        r = subprocess.run(["node", "--input-type=module", "-e", src], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_libraries_and_scan(self):
        d = P.get()["data"]
        libs, scan, run, down = self.js("librarysettings.js", "[P.libsHtml(D.d), P.scanHtml(D.d), P.scanHtml({...D.d, scan: {...D.d.scan, running: true}}), P.scanHtml({scan: null, error: '<x>'})]", d=d)
        self.assertEqual(libs.count("data-rename"), 2)                  # only the two that aren't Sonomill's
        self.assertIn("/cds", libs)
        self.assertNotIn("/listeners/u2", libs)
        self.assertIn("3 songs are missing", scan)
        self.assertEqual((scan.count("disabled"), run.count("disabled")), (0, 2))
        self.assertIn("&lt;x&gt;", down)

    def test_missing_files(self):
        m = P.get()["data"]["missing"]
        some, blocked, none = self.js("missingfiles.js", "[P.missingHtml(D.m), P.missingHtml({...D.m, blocked: 'No.'}), P.missingHtml({count: 0})]", m=m)
        self.assertIn("gone &lt;2&gt;", some)
        self.assertEqual((some.count("data-forget="), some.count("data-forget-all"), blocked.count("data-forget")), (2, 1, 0))
        self.assertIn("Nothing is missing", none)


if __name__ == "__main__":
    unittest.main()
