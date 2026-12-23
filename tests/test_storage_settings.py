r"""Settings > Storage and backups (14 Dec 2026, roadmap item 41c): sonomill/settings/storage.py and its panel.
Runs in a temp folder; the real users.json, config.json and drives are never read or written.
    python -m unittest tests.test_storage_settings -v
"""
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.ops import backup     # noqa: E402
from sonomill.ops import diskguard                   # noqa: E402
import sonopaths                   # noqa: E402
from sonomill.settings import storage as S       # noqa: E402
from sonomill.core import users                       # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_storage_settings_test", ROOT / "dashboard" / "panels" / "storage_settings.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

JS = ROOT / "dashboard" / "static" / "app" / "js"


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


GUARD = {"enabled": True, "library": {"warn": 50, "stop": 10, "resume": 15}, "data": {"warn": 15, "stop": 5, "resume": 10}}


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.users = self.dir / "users.json"
        self.cfg = self.dir / "config.json"
        self.users.write_text(json.dumps({"multiuser": True, "users": [{"uid": "owner"}], "owner_state": {"x": 1}}), encoding="utf-8")
        self.cfg.write_text(json.dumps({"music": "D:/Music", "backup": {"enabled": True, "repository": "s3:example/bucket", "keep": {"daily": 7, "weekly": 4, "monthly": 6}}}), encoding="utf-8")
        self.patches = [mock.patch.object(users, "CONFIG", self.users),
                        mock.patch.object(sonopaths, "CONFIG_FILE", self.cfg),
                        mock.patch.object(diskguard, "free_gb", return_value=123.45),
                        mock.patch.object(backup, "repository", return_value=("s3:https://AKIAKEY@s3.example.com/my-bucket/sono", False))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def j(self, path):
        return json.loads(path.read_text(encoding="utf-8"))


class Clean(unittest.TestCase):
    def test_guard_ok_and_resume_default(self):
        g = S.clean_guard({"enabled": True, "library": {"warn": 40, "stop": 8}, "data": {"warn": 10, "stop": 4, "resume": 6}})
        self.assertEqual(g["library"], {"warn": 40.0, "stop": 8.0, "resume": 13.0})
        self.assertEqual(g["data"]["resume"], 6.0)

    def test_guard_refuses_bad_levels(self):
        for bad in ({"library": {"warn": 5, "stop": 10}, "data": GUARD["data"]},
                    {"library": {"warn": 50, "stop": 10, "resume": 9}, "data": GUARD["data"]},
                    {"library": {"warn": 50, "stop": 0}, "data": GUARD["data"]},
                    {"library": {"warn": "50", "stop": 10}, "data": GUARD["data"]},
                    {"library": {"warn": True, "stop": 10}, "data": GUARD["data"]}):
            with self.assertRaises(ValueError):
                S.clean_guard(bad)

    def test_backup_limits(self):
        self.assertEqual(S.clean_backup({"keep": {"daily": 1, "weekly": 0, "monthly": 60}})["keep"], {"daily": 1, "weekly": 0, "monthly": 60})
        for bad in ({"keep": {"daily": 0, "weekly": 4, "monthly": 6}}, {"keep": {"daily": 7, "weekly": 53, "monthly": 6}},
                    {"keep": {"daily": 7.5, "weekly": 4, "monthly": 6}}, {"music": "yes"}, {"check_day": "funday"}):
            with self.assertRaises(ValueError):
                S.clean_backup(bad)

    def test_backup_keeps_only_known_keys(self):
        self.assertEqual(S.clean_backup({"enabled": False, "repository": "elsewhere", "password": "x"}), {"enabled": False})


class Read(_Tmp):
    def test_current_defaults_and_offsite_masked(self):
        d = S.current()
        self.assertEqual(d["guard"], GUARD)
        self.assertEqual(d["backup"]["keep"], {"daily": 7, "weekly": 4, "monthly": 6})
        bk = [f for f in d["folders"] if f["key"] == "backup"][0]
        self.assertTrue(bk["offsite"])
        self.assertTrue(bk["path"].startswith("s3: "))
        self.assertNotIn("AKIAKEY", json.dumps(d))
        self.assertIsNone(bk["free_gb"])
        self.assertEqual([f for f in d["folders"] if f["key"] == "library"][0]["free_gb"], 123.5)


class BackupPlace(_Tmp):
    """22 Dec 2026, from the fresh-install test: the backup folder is picked on the page, with the computer's drives to choose from."""
    def setUp(self):
        super().setUp()
        self.new = self.dir / "other disk" / "SonomillBackups"
        self.new.parent.mkdir()
        self.saved = []
        for p in (mock.patch.object(backup, "repository", side_effect=lambda: (self.saved[-1] if self.saved else str(self.dir / "old"), True)),
                  mock.patch.object(S.sonopaths, "LIB", self.dir / "music"), mock.patch.object(S.sonopaths, "NAV", self.dir / "home"),
                  mock.patch("sonomill.ops.bridge.in_docker", return_value=False),
                  mock.patch("sonomill.core.sonokeys.lookup", return_value=("", "")),
                  mock.patch("sonomill.core.sonokeys.set_value", side_effect=lambda n, v: self.saved.append(v))):
            p.start()
            self.addCleanup(p.stop)

    def test_a_folder_is_saved_after_a_yes(self):
        body = {"backup_folder": '"%s"' % self.new}
        with self.assertRaises(_Confirm) as c:
            P.act("save", body, Ctx())
        self.assertIn(str(self.new), str(c.exception))
        self.assertIn("same disk as your music", str(c.exception))         # one temp folder, one disk
        self.assertIn("stay where they are", str(c.exception))
        self.assertEqual(self.saved, [])
        ctx = Ctx()
        with mock.patch("admin_alert.notify") as told:
            code, res = P.act("save", dict(body, confirmed=True), ctx)
        self.assertEqual((code, self.saved), (200, [str(self.new)]))
        self.assertEqual(res["data"]["place"]["folder"], str(self.new))
        self.assertTrue(told.called)
        self.assertNotIn(str(self.new), " ".join(ctx.logs), "the log never holds a path")
        self.assertFalse(self.new.exists(), "the backup makes it, not the page")
        self.assertEqual(P.act("save", body, Ctx())[1]["message"], "Backups already go there.")

    def test_folders_that_would_not_work_are_refused(self):
        (self.dir / "file").write_text("x")
        for bad, word in (("", "Pick a drive"), ("backups", "whole path"), ("rclone:gdrive:sonomill", "online"), (self.dir.anchor, "folder on that drive"),
                          (self.dir / "music" / "b", "outside the music folder"), (self.dir / "home", "outside Sonomill's own folder"),
                          (self.dir / "file", "a file"), (str(self.new) + "/../x", "whole path"), ("a" * 500, "too long")):
            with self.assertRaises(ValueError, msg=bad) as c:
                S.clean_backup_folder(str(bad))
            self.assertIn(word, str(c.exception))
        with self.assertRaises(ValueError):
            S.clean_backup_folder("//nas/share/backups", is_local=False)

    def test_docker_and_the_environment_decide_for_themselves(self):
        with mock.patch("sonomill.ops.bridge.in_docker", return_value=True):
            self.assertEqual(S.backup_place()["fixed"], "docker")
            code, res = P.act("save", {"backup_folder": str(self.new), "confirmed": True}, Ctx())
            self.assertEqual(code, 400)
            self.assertIn("SONO_BACKUP_DIR", res["error"])

    def test_windows_drives_are_offered_with_their_room(self):
        with mock.patch.object(S.sonopaths, "os", mock.Mock(wraps=S.sonopaths.os)) as o, \
                mock.patch.object(S, "_windows_drives", return_value=["C:\\", "E:\\"]), \
                mock.patch.object(S, "_same_disk", side_effect=lambda a, b: str(a).startswith("C")):
            o.name = "nt"
            self.assertEqual(S.drives(), [{"name": "C:", "free_gb": 123.5, "folder": "C:\\SonomillBackups", "music": True},
                                          {"name": "E:", "free_gb": 123.5, "folder": "E:\\SonomillBackups", "music": False}])

    def test_a_folder_may_have_a_space_in_it(self):
        from sonomill.core import sonokeys
        self.assertEqual(sonokeys.validate("backup_repository", "D:/My backups"), "D:/My backups")
        with self.assertRaises(ValueError):
            sonokeys.validate("lastfm_api_key", "a b")


class Save(_Tmp):
    def test_guard_saves_into_users_json_keeping_the_rest(self):
        g = json.loads(json.dumps(GUARD))
        g["library"]["stop"] = 20
        g["library"]["resume"] = 25
        self.assertTrue(S.save_guard(g))
        raw = self.j(self.users)
        self.assertEqual(raw["storage_guard"]["library"]["stop"], 20.0)
        self.assertEqual(raw["owner_state"], {"x": 1})
        self.assertEqual(raw["users"], [{"uid": "owner"}])
        self.assertEqual(len(list(self.dir.glob("users.json.bak-storage-*"))), 1)
        self.assertEqual(diskguard.settings()["library"]["stop"], 20.0)

    def test_backup_merges_and_keeps_location(self):
        self.assertTrue(S.save_backup({"covers": False, "keep": {"daily": 14, "weekly": 4, "monthly": 6}}))
        raw = self.j(self.cfg)
        self.assertEqual(raw["backup"]["repository"], "s3:example/bucket")
        self.assertEqual(raw["backup"]["keep"]["daily"], 14)
        self.assertFalse(raw["backup"]["covers"])
        self.assertEqual(raw["music"], "D:/Music")
        self.assertFalse(backup.settings()["covers"])

    def test_same_values_write_nothing(self):
        S.save_backup({"enabled": True})
        self.assertFalse(S.save_backup({"enabled": True}))


class Panel(_Tmp):
    def test_get_warns_when_off(self):
        self.users.write_text(json.dumps({"storage_guard": dict(GUARD, enabled=False)}), encoding="utf-8")
        out = P.get()
        self.assertEqual(out["status"], "warn")
        self.assertIn("storage-guard-off", [a["key"] for a in out["alerts"]])

    def test_guard_save_asks_in_plain_words_then_saves(self):
        body = {"guard": {"library": {"warn": 50, "stop": 12, "resume": 17}}}
        with self.assertRaises(_Confirm) as cm:
            P.act("save", body, Ctx())
        self.assertIn("music drive: jobs stop at 12 GB", str(cm.exception))
        self.assertNotIn("storage_guard", self.j(self.users))
        ctx = Ctx()
        code, out = P.act("save", dict(body, confirmed=True), ctx)
        self.assertEqual(code, 200)
        self.assertEqual(out["data"]["guard"]["library"]["stop"], 12.0)
        self.assertEqual(out["data"]["guard"]["data"], GUARD["data"])
        self.assertTrue(ctx.logs and "D:" not in ctx.logs[0])

    def test_guard_off_warns(self):
        with self.assertRaises(_Confirm) as cm:
            P.act("save", {"guard": {"enabled": False}}, Ctx())
        self.assertIn("completely full", str(cm.exception))

    def test_fewer_backups_says_old_ones_go(self):
        with self.assertRaises(_Confirm) as cm:
            P.act("save", {"backup": {"keep": {"daily": 3, "weekly": 4, "monthly": 6}}}, Ctx())
        self.assertIn("removed at the next run", str(cm.exception))

    def test_bad_input_and_no_change(self):
        code, out = P.act("save", {"backup": {"keep": {"daily": 99, "weekly": 4, "monthly": 6}}}, Ctx())
        self.assertEqual(code, 400)
        self.assertIn("1 to 60", out["error"])
        code, out = P.act("save", {"backup": {"enabled": True}}, Ctx())
        self.assertEqual((code, out["message"]), (200, "Nothing changed."))
        self.assertEqual(P.act("nope", {}, Ctx())[0], 400)


class Page(unittest.TestCase):
    def test_tab_route_and_index(self):
        pages = (JS / "pages.js").read_text(encoding="utf-8")
        settings = (JS / "pages" / "settings.js").read_text(encoding="utf-8")
        self.assertIn("{ id: 'storage', title: 'Storage & backups' }", pages)
        self.assertIn("storage_settings: ['#/settings/storage'", pages)
        self.assertIn("import('./storagesettings.js')", settings)
        self.assertRegex(settings, r"page: 'settings', tab: 'storage'")

    def test_page_uses_the_panel_and_no_inline_styles(self):
        js = (JS / "pages" / "storagesettings.js").read_text(encoding="utf-8")
        self.assertIn("/api/panel/storage_settings?fresh=1", js)
        self.assertIn("/api/action/storage_settings/", js)
        self.assertIn("needs_confirm", js)
        self.assertNotIn("style=", js)
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", js))


if __name__ == "__main__":
    unittest.main()
