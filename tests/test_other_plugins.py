"""Navidrome's other plugins in Settings (roadmap 78l, 25 Dec 2026), against a stand-in for Navidrome's interface.
    python -m unittest tests.test_other_plugins -v
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from panels import nd_plugins as P  # noqa: E402
from sonomill.settings import ndplugins as S, ndserver  # noqa: E402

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


def manifest(name, perms, **more):
    return json.dumps(dict({"name": name, "author": "Somebody", "version": "1.2", "permissions": perms}, **more))


class Fake:
    def __init__(self):
        self.calls, self.fail = [], ""
        self.rows = [
            {"id": "sonomill", "manifest": manifest("Sonomill Bridge", {}), "enabled": True},
            {"id": "wide", "manifest": manifest("Wide <b>", {"http": {"requiredHosts": ["*"], "reason": "to  fetch\nthings"}, "users": {}, "library": {"filesystem": True}, "newthing": {}}, website="javascript:alert(1)", config={"schema": {}}),
             "config": '{"token": "SECRET-1"}', "enabled": False},
            {"id": "art", "manifest": manifest("Art", {"http": {"requiredHosts": ["a.example", "b.example", "c.example", "d.example", "e.example"]}, "users": {"reason": "why"}}, website="https://art.example"),
             "users": '["nd2"]', "enabled": True, "lastError": ""},
            {"id": "broken", "manifest": "not json", "enabled": False, "lastError": "compiling wasm: <bad>"}]

    def plugins(self):
        if self.rows is None:
            raise RuntimeError("GET /api/plugin -> HTTP 404")
        return [dict(r) for r in self.rows]

    def users(self):
        return [{"id": "nd1", "userName": "sam", "name": "Sam"}, {"id": "nd2", "userName": "kim", "name": ""}]

    def libraries(self):
        return [{"id": 1, "name": "Music"}, {"id": 2, "name": "Old"}]

    def rescan_plugins(self):
        self.calls.append("look")

    def update_plugin(self, pid, body):
        self.calls.append((pid, body))
        rec = next(r for r in self.rows if r["id"] == pid)
        if self.fail:
            rec["lastError"] = self.fail
            raise RuntimeError("PUT /api/plugin/%s -> HTTP 422" % pid)
        rec.update(body)


class Case(unittest.TestCase):
    def setUp(self):
        self.nd = Fake()
        for m in (mock.patch.object(S, "_api", lambda: self.nd), mock.patch.object(S, "folder", lambda: "/data/plugins"),
                  mock.patch.object(ndserver, "place", lambda: {"own": "https://nd.example", "guess": "", "port": 4533, "path": "", "locked": ""})):
            m.start()
            self.addCleanup(m.stop)

    def act(self, action, **body):
        return P.act(action, body, Ctx())

    def one(self, pid):
        return next(p for p in P.get()["data"]["plugins"] if p["id"] == pid)


class List(Case):
    def test_all_but_sonomills_own_and_never_what_is_saved_in_them(self):
        r = P.get()
        self.assertEqual([p["id"] for p in r["data"]["plugins"]], ["art", "broken", "wide"])
        self.assertNotIn("SECRET-1", json.dumps(r))
        self.assertEqual((r["status"], r["summary"]), ("warn", "broken: Navidrome reports an error"))

    def test_what_it_may_do_in_plain_words(self):
        w = self.one("wide")
        self.assertEqual([m["what"] for m in w["may"]], ["Talk to any address", "See names and plays of the people it is for", "See the libraries it is for, and read their files", "newthing"])
        self.assertEqual((w["may"][0]["why"], w["site"], w["form"], w["libs"]["write"]), ("to fetch things", "", True, False))
        self.assertEqual(self.one("art")["may"][0]["what"], "Talk to a.example, b.example, c.example, d.example and 1 more")
        b = self.one("broken")
        self.assertEqual((b["name"], b["may"], b["people"], b["error"]), ("broken", [], None, "compiling wasm: <bad>"))

    def test_every_right_navidrome_knows_has_words(self):
        self.assertEqual(set(S.MAY), {"http", "subsonicapi", "scheduler", "websocket", "artwork", "cache", "library", "kvstore", "users", "taskqueue", "matcher", "storage", "scrobbleRetriever"})

    def test_plugins_off_is_a_calm_state(self):
        self.nd.rows = None
        r = P.get()
        self.assertEqual((r["status"], r["data"]["on"], r["data"]["error"]), ("ok", False, ""))
        self.assertEqual(self.act("switch", id="art", on=False)[0], 400)

    def test_navidrome_away_is_said_not_raised(self):
        with mock.patch.object(self.nd, "plugins", side_effect=OSError("down")):
            self.assertIn("didn't answer", P.get()["data"]["error"])
            self.assertEqual(self.act("switch", id="art", on=False)[0], 502)


class Switching(Case):
    def test_off_at_once_and_on_only_after_saying_what_it_may_do(self):
        self.assertEqual(self.act("switch", id="art", on=False)[1]["message"], "Art is off.")
        self.nd.calls.clear()
        with self.assertRaises(Asked) as a:
            self.act("switch", id="art", on=True)
        self.assertIn("talk to a.example", str(a.exception))
        self.assertEqual(self.nd.calls, [])
        self.assertEqual(self.act("switch", id="art", on=True, confirmed=True)[1]["message"], "Art is on.")
        self.assertEqual(self.nd.calls, [("art", {"enabled": True})])
        self.assertEqual(self.act("switch", id="art", on=True)[1]["message"], "Nothing changed.")

    def test_who_it_is_for_comes_first(self):
        code, r = self.act("switch", id="wide", on=True, confirmed=True)
        self.assertEqual((code, r["error"]), (400, "First pick who and which libraries Wide <b> is for, and save that."))
        self.assertEqual(self.nd.calls, [])

    def test_one_that_does_not_start_says_why(self):
        self.nd.fail = "no config"
        code, r = self.act("switch", id="broken", on=True, confirmed=True)
        self.assertEqual((code, r["error"]), (400, "broken didn't start: no config"))

    def test_sonomills_own_and_unknown_ones_are_left_alone(self):
        for pid in ("sonomill", "nope", None, ""):
            self.assertEqual(self.act("switch", id=pid, on=False, confirmed=True)[0], 400, pid)
        self.assertEqual(self.act("switch", id="art", on="yes")[0], 400)
        self.assertEqual(self.nd.calls, [])

    def test_looking_again(self):
        self.assertEqual(self.act("look")[0], 200)
        with mock.patch.object(self.nd, "rescan_plugins", side_effect=RuntimeError("POST /api/plugin/rescan -> HTTP 404")):
            self.assertEqual(self.act("look"), (400, {"error": "Plugins are off in Navidrome."}))


class Scope(Case):
    def test_people_and_libraries(self):
        self.assertEqual(self.act("scope", id="wide", people="all", libs=["2", "77"], write=None)[0], 200)
        self.assertEqual(self.nd.calls, [("wide", {"allUsers": True, "users": "[]", "allLibraries": False, "libraries": "[2]"})])      # only a library that is there
        self.assertEqual(self.act("scope", id="wide", people="all", libs=["2"])[1]["message"], "Nothing changed.")

    def test_the_picks_stay_while_everyone_is_on(self):
        self.act("scope", id="art", people="all")
        self.assertEqual(self.nd.calls, [("art", {"allUsers": True, "users": '["nd2"]'})])

    def test_nobody_would_switch_it_off_so_it_asks(self):
        with self.assertRaises(Asked) as a:
            self.act("scope", id="art", people=[])
        self.assertIn("switches Art off", str(a.exception))
        self.assertEqual(self.nd.calls, [])

    def test_changing_music_files_asks_and_needs_the_right_to_read_them(self):
        with self.assertRaises(Asked) as a:
            self.act("scope", id="wide", write=True)
        self.assertIn("change and delete your music files", str(a.exception))
        self.assertEqual(self.act("scope", id="art", write=True)[1]["message"], "Nothing changed.")
        self.assertEqual(self.act("scope", id="wide", write=True, confirmed=True)[0], 200)
        self.assertEqual(self.nd.calls, [("wide", {"allowWriteAccess": True})])

    def test_nonsense_is_refused(self):
        for body in ({"people": "some"}, {"people": {"a": 1}}, {"libs": ["x"]}, {"libs": [None]}):
            self.assertEqual(self.act("scope", id="wide", **body)[0], 400, body)
        self.assertEqual(self.nd.calls, [])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(Case):
    def test_the_card(self):
        pre = "globalThis.document = {addEventListener(){}, documentElement: {dataset: {}}, querySelector(){return null}}; globalThis.localStorage = {getItem(){return null}, setItem(){}}; globalThis.location = {hash: ''}; globalThis.matchMedia = () => ({matches: false, addEventListener(){}}); globalThis.addEventListener = () => {};\n"
        src = pre + "const D = %s; const P = await import(%s);\nconsole.log(JSON.stringify([P.listHtml(D, 'https://nd.example'), P.listHtml({on: false, plugins: []}), P.listHtml({on: true, plugins: []})])); process.exit(0);" % (json.dumps(P.get()["data"]), json.dumps((JS / "otherplugins.js").as_uri()))
        r = subprocess.run(["node", "--input-type=module", "-e", src], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        some, off, none = json.loads(r.stdout)
        self.assertIn("Wide &lt;b&gt;", some)
        self.assertIn("compiling wasm: &lt;bad&gt;", some)
        self.assertNotIn("javascript:", some)
        self.assertEqual((some.count("data-scope"), some.count("data-write"), some.count("https://nd.example/app/#/plugin/wide/show")), (2, 1, 1))
        self.assertIn("off in Navidrome", off)
        self.assertIn("No other plugins", none)


if __name__ == "__main__":
    unittest.main()
