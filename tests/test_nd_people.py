"""Accounts and apps on the People cards (roadmap 78i, 24 Dec 2026), against a stand-in that behaves like Navidrome 0.65.0.
    python -m unittest tests.test_nd_people -v
"""
import json
import re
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
import sonopaths  # noqa: E402,F401
from panels import nd_people as P  # noqa: E402
from sonomill.accounts import library, navidrome as nd_admin, people as S, shared  # noqa: E402
from sonomill.core import ndread, users  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js" / "pages"


class Asked(Exception):
    pass


class Ctx:
    is_local, proxied, user = True, False, "owner"

    def __init__(self, **kw):
        self.lines = []
        self.__dict__.update(kw)

    def need_confirm(self, body, text):
        if not body.get("confirmed"):
            raise Asked(text)

    def log(self, text):
        self.lines.append(text)


class Fake:
    """Admins hold every library, and still do after they are made a normal user, like the real one."""
    def __init__(self):
        self.libs = [{"id": 1, "name": "Music", "path": "/music"}, {"id": 2, "name": "u2", "path": "/listeners/u2"}, {"id": 3, "name": "Family", "path": "/listeners/_shared/family"}]
        self.people = {i: dict(id=i, userName=n, name=n.title(), email="", isAdmin=a, scrobbleFilter="keep", lastAccessAt="2026-12-24T10:00:00Z")
                       for i, n, a in (("a0", "Service", True), ("a1", "milo", False), ("a2", "sam", False), ("a3", "guest", False))}
        self.held = {"a0": {1, 2, 3}, "a1": {1}, "a2": {2, 3}, "a3": {1}}
        self.apps = [dict(id="p1", userId="a2", client="AmpSonic", name="AmpSonic [AmpSonic/3 iOS]", userAgent="AmpSonic/3 iOS", ip="10.0.0.9", maxBitRate=0, transcodingId="",
                          scrobbleEnabled=True, reportRealPath=False, lastSeen="2026-12-24T10:00:00Z"),
                     dict(id="p2", userId="a2", client="sonomill-web", name="x", userAgent="", maxBitRate=0, transcodingId="", scrobbleEnabled=True, lastSeen="2026-12-24T11:00:00Z"),
                     dict(id="p3", userId="a1", client="NavidromeUI", name="NavidromeUI [Firefox/Windows]", userAgent="Firefox/Windows", maxBitRate=128, transcodingId="t1",
                          scrobbleEnabled=False, lastSeen="0001-01-01T00:00:00Z")]
        self.calls, self.break_grants = [], False

    def users(self):
        return [dict(u) for u in self.people.values()]

    def user(self, i):
        return dict(self.people[i], libraries=[x for x in self.libs if x["id"] in self.held[i]])

    def save_user(self, i, rec):
        self.calls.append(("user", i, rec))
        rec = {k: v for k, v in rec.items() if k != "libraries"}
        self.people[i] = rec                                           # the whole record, so what is left out is lost
        if rec.get("isAdmin"):
            self.held[i] = {x["id"] for x in self.libs}

    def players(self):
        return [dict(x) for x in self.apps]

    def save_player(self, i, changes):
        self.calls.append(("app", i, changes))
        next(x for x in self.apps if x["id"] == i).update(changes)

    def forget_player(self, i):
        self.calls.append(("forget", i))
        self.apps = [x for x in self.apps if x["id"] != i]

    def transcodings(self):
        return [{"id": "t1", "name": "mp3 audio", "targetFormat": "mp3", "command": "ffmpeg SECRET"}]

    def _raw(self, method, path, body=None):
        if (method, path) == ("GET", "/api/library"):
            return [dict(x) for x in self.libs]
        m = re.fullmatch(r"/api/user/(\w+)/library", path)
        if method == "PUT" and m:
            if self.break_grants or self.people[m[1]]["isAdmin"] or not body["libraryIds"]:
                raise RuntimeError("PUT %s -> HTTP 400" % path)
            self.held[m[1]] = set(body["libraryIds"])
            return []
        raise AssertionError((method, path))


class Case(unittest.TestCase):
    def setUp(self):
        self.nd = Fake()
        records = [{"uid": users.OWNER_UID, "nd_user_id": "a1"}, {"uid": "u2", "nd_user_id": "a2"}]
        self.setup_calls = []

        def setup(uid, apply=False, log=print):
            self.setup_calls.append((uid, apply))
            self.nd._raw("PUT", "/api/user/a2/library", {"libraryIds": [2, 3]})
        for m in (mock.patch.object(S, "_api", lambda: self.nd), mock.patch.object(users, "_records", lambda: records), mock.patch.object(library, "setup", setup),
                  mock.patch.object(nd_admin, "admin_login", lambda: ("service", "pw")), mock.patch.object(ndread, "roots", lambda *a, **k: ("/music", "/listeners")),
                  mock.patch.object(shared, "wanted_ids", lambda uid, libs, data=None: [3])):
            m.start()
            self.addCleanup(m.stop)

    def act(self, action, ctx=None, **body):
        return P.act(action, dict(body, confirmed=True), ctx or Ctx())

    def asked(self, action, ctx=None, **body):
        with self.assertRaises(Asked) as e:
            P.act(action, body, ctx or Ctx())
        self.assertEqual(self.nd.calls, [])
        return str(e.exception)

    def did(self, what):
        return [c[1:] for c in self.nd.calls if c[0] == what]


class TheList(Case):
    def test_who_is_who(self):
        d = P.get()["data"]
        self.assertEqual([(a["login"], a["uid"], a["admin"], a["ours"]) for a in d["accounts"]],
                         [("guest", "", False, False), ("milo", users.OWNER_UID, False, False), ("sam", "u2", False, False), ("Service", "", True, True)])
        self.assertIn("signs in to Navidrome with this account", d["accounts"][3]["lock"])

    def test_the_apps_and_what_is_never_sent(self):
        d = P.get()["data"]
        by = {a["login"]: a["apps"] for a in d["accounts"]}
        self.assertEqual([(x["name"], x["device"], x["bitrate"]) for x in by["sam"]], [("AmpSonic", "iPhone", 0)])          # not Sonomill's own page
        self.assertEqual([(x["name"], x["device"], x["bitrate"], x["format"], x["seen"], x["plays"]) for x in by["milo"]],
                         [("Navidrome in a browser", "Windows", 128, "t1", "", False)])
        self.assertEqual(d["formats"], [{"id": "t1", "name": "MP3"}])
        text = json.dumps(d)
        for secret in ("10.0.0.9", "SECRET", "a2", "/listeners"):
            self.assertNotIn(secret, text)

    def test_navidrome_away_is_said_not_raised(self):
        with mock.patch.object(S, "_api", side_effect=OSError("x")):
            r = P.get()
        self.assertEqual((r["status"], r["data"]["accounts"]), ("info", []))
        self.assertIn("didn't answer", r["data"]["error"])

    def test_devices(self):
        for agent, want in (("Symfonium/9 (Android 15)", "Android"), ("okhttp/4.12", "Android"), ("Feishin Mac OS X", "Mac"), ("App/1 CFNetwork/1 Darwin/25", "Apple device"),
                            ("Mozilla (iPad; CPU OS 18)", "iPad"), ("Chrome/Linux", "Linux"), ("thing/1", ""), (None, ""), ("Curiosity/1", "")):
            self.assertEqual(S.device(agent), want, agent)


class NameAndEmail(Case):
    def test_a_change_keeps_the_rest_of_the_record(self):
        self.assertIn("the name and the email address of Sam", self.asked("person", login="sam", name="Samuel", email="s@example.com"))
        self.assertEqual(self.act("person", login="SAM", name=" Samuel ", email="s@example.com")[0], 200)
        u = self.nd.people["a2"]
        self.assertEqual((u["name"], u["email"], u["userName"], u["scrobbleFilter"], u["isAdmin"]), ("Samuel", "s@example.com", "sam", "keep", False))
        self.assertNotIn("password", u)
        self.assertEqual(self.nd.held["a2"], {2, 3})

    def test_an_admin_stays_one(self):
        self.act("person", login="service", name="Robot", email="")
        self.assertTrue(self.nd.people["a0"]["isAdmin"])

    def test_nothing_to_do_and_nonsense(self):
        self.assertIn("Nothing changed", self.act("person", login="sam", name="Sam", email="")[1]["message"])
        for bad in ({"name": ""}, {"name": "<b>"}, {"name": "x" * 61}, {"email": "nope"}, {"email": "a b@c"}):
            self.assertEqual(self.act("person", login="sam", **bad)[0], 400, bad)
        self.assertEqual(self.act("person", login="nobody", name="X")[0], 400)
        self.assertEqual(self.act("person", name="X")[0], 400)
        self.assertEqual(self.nd.calls, [])


class Admins(Case):
    def test_giving_it_says_what_it_opens(self):
        with mock.patch.object(P, "_two_step", lambda: True), mock.patch("sonoweb.twostep.is_on", lambda i: False):
            text = self.asked("admin", login="sam", on=True)
        self.assertIn("other people's own libraries", text)
        self.assertIn("two-step", text)
        ctx = Ctx(is_local=False)
        with mock.patch.object(P.admin_alert, "notify") as note:
            self.assertEqual(self.act("admin", ctx, login="sam", on=True)[0], 200)
        self.assertTrue(self.nd.people["a2"]["isAdmin"])
        self.assertIn("Sam", note.call_args[0][1])                    # the owner hears about it when it wasn't done on the server
        self.assertTrue(ctx.lines)

    def test_taking_it_back_closes_the_other_libraries(self):
        self.act("admin", login="sam", on=True)
        self.assertEqual(self.nd.held["a2"], {1, 2, 3})
        self.nd.calls.clear()
        self.assertIn("only see their own library", self.asked("admin", login="sam", on=False))
        self.assertEqual(self.act("admin", login="sam", on=False)[0], 200)
        self.assertFalse(self.nd.people["a2"]["isAdmin"])
        self.assertEqual((self.nd.held["a2"], self.setup_calls), ({2, 3}, [("u2", True)]))

    def test_somebody_not_registered_never_keeps_a_listeners_library(self):
        self.act("admin", login="guest", on=True)
        self.nd.calls.clear()
        self.assertIn("they see Music in Navidrome", self.asked("admin", login="guest", on=False))
        self.act("admin", login="guest", on=False)
        self.assertEqual(self.nd.held["a3"], {1})

    def test_the_owner_keeps_the_main_library_and_their_collections(self):
        self.act("admin", login="milo", on=True)
        self.nd.calls.clear()
        self.assertIn("In Sonomill they stay an admin", self.asked("admin", login="milo", on=False))
        self.act("admin", login="milo", on=False)
        self.assertEqual(self.nd.held["a1"], {1, 3})

    def test_when_the_libraries_cant_be_set_nothing_changes(self):
        self.act("admin", login="guest", on=True)
        self.act("admin", login="sam", on=True)
        self.nd.break_grants = True
        for who, i in (("guest", "a3"), ("sam", "a2")):
            code, r = self.act("admin", login=who, on=False)
            self.assertEqual(code, 400)
            self.assertIn("nothing was changed", r["error"])
            self.assertTrue(self.nd.people[i]["isAdmin"])

    def test_the_service_account_and_the_last_admin_are_locked(self):
        self.act("admin", login="sam", on=True)
        self.assertIn("signs in to Navidrome", self.act("admin", login="service", on=False)[1]["error"])
        self.act("admin", login="sam", on=False)
        with mock.patch.object(nd_admin, "admin_login", lambda: None):
            self.assertIn("only admin", self.act("admin", login="service", on=False)[1]["error"])
        self.assertTrue(self.nd.people["a0"]["isAdmin"])

    def test_the_account_in_use_is_told(self):
        self.act("admin", login="guest", on=True)
        self.nd.calls.clear()
        self.assertIn("closes for you", self.asked("admin", Ctx(proxied=True, user="guest"), login="guest", on=False))
        self.assertNotIn("closes for you", self.asked("admin", Ctx(proxied=True, user="sam"), login="guest", on=False))

    def test_only_on_or_off(self):
        for v in (None, "yes", 1):
            self.assertEqual(self.act("admin", login="sam", on=v)[0], 400)
        self.assertIn("Nothing changed", self.act("admin", login="sam", on=False)[1]["message"])
        self.assertEqual(self.nd.calls, [])


class Apps(Case):
    def test_only_what_changed_is_sent_and_nothing_is_asked(self):
        code, r = P.act("app", {"login": "sam", "id": "p1", "bitrate": 128}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(next(a for a in r["data"]["accounts"] if a["login"] == "sam")["apps"][0]["bitrate"], 128)
        self.act("app", login="sam", id="p1", format="t1")
        self.act("app", login="sam", id="p1", format="")
        self.act("app", login="sam", id="p1", plays=False)
        self.act("app", login="sam", id="p1", bitrate=0)
        self.assertEqual(self.did("app"), [("p1", {"maxBitRate": 128}), ("p1", {"transcodingId": "t1"}), ("p1", {"transcodingId": ""}), ("p1", {"scrobbleEnabled": False}),
                                           ("p1", {"maxBitRate": 0})])

    def test_refusals(self):
        for bad in ({"id": "p1", "bitrate": 5000}, {"id": "p1", "bitrate": "128"}, {"id": "p1", "bitrate": True}, {"id": "p1", "format": "t9"}, {"id": "p3", "bitrate": 128}, {"id": "zz"}, {}):
            self.assertEqual(self.act("app", login="sam", **bad)[0], 400, bad)      # p3 is somebody else's
        self.assertEqual(self.nd.calls, [])

    def test_taking_one_off_the_list(self):
        self.assertIn("comes back by itself", self.asked("forget_app", login="sam", id="p1"))
        self.nd.apps[0]["hasApiKey"] = True
        self.assertIn("that key stops working", self.asked("forget_app", login="sam", id="p1"))
        self.assertEqual(self.act("forget_app", login="sam", id="p1")[0], 200)
        self.assertEqual(self.did("forget"), [("p1",)])

    def test_navidrome_refusing(self):
        with mock.patch.object(self.nd, "save_player", side_effect=RuntimeError("PUT -> HTTP 403")):
            self.assertEqual(self.act("app", login="sam", id="p1", bitrate=128)[0], 502)
        self.assertEqual(self.act("nope")[0], 400)


class TheAdminAudit(Case):
    def test_a_listener_who_is_an_admin_is_no_alarm(self):
        src = (ROOT / "sonomill" / "accounts" / "library.py").read_text(encoding="utf-8")
        self.assertIn('Row("ok", "%s is an admin and sees every library"', src)


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class Page(Case):
    def js(self, code):
        r = subprocess.run(["node", "--input-type=module", "-e",
                            "globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '' };"
                            "globalThis.document = { addEventListener() {}, documentElement: { dataset: {} } }; globalThis.window = globalThis;\n"
                            "const m = await import(%s); const d = %s; console.log(JSON.stringify(%s)); process.exit(0);" % (
                                json.dumps((JS / "personaccount.js").as_uri()), json.dumps(P.get()["data"]), code)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def test_a_card(self):
        self.nd.people["a2"].update(name="Sam <b>", email='"><i>')
        self.nd.apps[0]["maxBitRate"] = 112                            # set in Navidrome, not one we offer
        html = self.js("m.personHtml('u2', d)")
        self.assertIn("Sam &lt;b&gt;", html)
        self.assertNotIn("<i>", html)
        self.assertIn('<option value="112" selected>112 kbps, 50 MB an hour</option>', html)
        self.assertIn('<option value="t1">Always MP3</option>', html)
        self.assertRegex(html, r'data-pa-admin="0" aria-pressed="true"')
        self.assertNotIn("Service", html)

    def test_loading_error_and_nobody(self):
        got = self.js("[m.personHtml('u2', null), m.personHtml('u2', {error: 'No <x>'}), m.personHtml('u9', d), m.othersCard(null), m.othersCard({error: 'x'})]")
        self.assertIn("sx-wait", got[0])
        self.assertIn("No &lt;x&gt;", got[1])
        self.assertEqual(got[2:], ["", "", ""])

    def test_the_other_accounts_and_the_lock(self):
        html = self.js("m.othersCard(d, k => k === 'nd:guest')")
        self.assertEqual(re.findall(r'data-more="nd:(\w+)" data-drawn="(\d)"( open)?', html), [("guest", "1", " open"), ("Service", "0", "")])
        self.assertIn("Used by Sonomill", html)
        self.assertEqual(len(re.findall(r'data-pa-admin="1"', html)), 1)      # the locked one has no switch

    def test_old_apps_are_folded_away(self):
        self.nd.apps.append(dict(self.nd.apps[0], id="p9", client="Old app", lastSeen="2025-01-01T00:00:00Z"))
        html = self.js("m.personHtml('u2', d)")
        self.assertIn("1 not used for 60 days", html)
        self.assertGreater(html.index("Old app"), html.index("not used for 60 days"))


if __name__ == "__main__":
    unittest.main()
