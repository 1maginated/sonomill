r"""Roadmap 67 (20 Dec 2026): admin pages show every song on the server. Library > Talk lists other listeners' songs
by name (marked "listener") unless the owner switches on "Hide listeners' song titles from admins" (users.json
hide_listener_titles), and the listener page tells listeners that admins can see their titles. Temp folders only.
    python -m unittest tests.test_admin_sees_titles -v
"""
import importlib.util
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

from sonomill.core import users  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_talk_titles_test", ROOT / "dashboard" / "panels" / "talk.py")
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)


class Ctx:
    def need_confirm(self, body, sentence):
        pass

    def log(self, m):
        pass


class TalkTitles(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        d = Path(td.name)
        self.users = d / "users.json"
        self.users.write_text("{}", encoding="utf-8")
        talk = {"built": "2026-12-20T00:00:00", "items": {
            "mine0000001": {"title": "My podcast", "verdict": "talk", "holders": [users.OWNER_UID], "score": 0.9},
            "theirs00001": {"title": "Their interview", "verdict": "talk", "holders": ["u2"], "score": 0.8}}}
        (d / "talk.json").write_text(json.dumps(talk), encoding="utf-8")
        for p in (mock.patch.object(T, "TALK", d / "talk.json"), mock.patch.object(T, "OVERRIDES", d / "talk-overrides.json"),
                  mock.patch.object(T, "OFF_FLAG", d / "talk-off.flag"), mock.patch.object(T, "MIX", d / "mix-exclude.json"),
                  mock.patch.object(users, "CONFIG", self.users)):
            p.start()
            self.addCleanup(p.stop)

    def hide(self, on):
        self.users.write_text(json.dumps({"hide_listener_titles": on}), encoding="utf-8")

    def test_admins_see_every_title_by_default(self):
        d = T.get()["data"]
        by = {r["stem"]: r for r in d["rows"]["talk"]}
        self.assertEqual(set(by), {"mine0000001", "theirs00001"})
        self.assertTrue(by["theirs00001"].get("listener"))
        self.assertFalse(by["mine0000001"].get("listener"))
        self.assertEqual(d["hidden"]["talk"], 0)
        code, r = T.act("set", {"stem": "theirs00001", "verdict": "song", "from": None}, Ctx())
        self.assertEqual(code, 200, r)

    def test_the_switch_keeps_the_old_count_only_view(self):
        self.hide(True)
        d = T.get()["data"]
        self.assertEqual([r["stem"] for r in d["rows"]["talk"]], ["mine0000001"])
        self.assertEqual(d["hidden"]["talk"], 1)
        self.assertNotIn("Their interview", json.dumps(d))
        code, r = T.act("set", {"stem": "theirs00001", "verdict": "song", "from": None}, Ctx())
        self.assertEqual(code, 400)

    def test_a_broken_users_file_shows_titles(self):
        self.users.write_text("{nope", encoding="utf-8")
        self.assertFalse(T.hide_listener_titles())

    def test_listener_page_says_so(self):
        src = (ROOT / "sonoweb" / "server.py").read_text(encoding="utf-8")
        self.assertIn('"admins_see_titles": admins_see_titles()', src)
        js = (ROOT / "sonoweb" / "static" / "home.js").read_text(encoding="utf-8")
        self.assertIn("ME.admins_see_titles", js)
        self.assertIn("The server's admins can see the titles of the songs in your library.", js)

    def test_switch_on_the_listeners_page(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "peoplesettings.js").read_text(encoding="utf-8")
        self.assertIn("'hide_listener_titles'", js)
        self.assertIn("data-hide", js)
        py = (ROOT / "dashboard" / "panels" / "listeners.py").read_text(encoding="utf-8")
        self.assertIn('("hide_listener_titles", True)', py)
        lib = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "library.js").read_text(encoding="utf-8")
        self.assertIn("in a listener's library", lib)


if __name__ == "__main__":
    unittest.main()
