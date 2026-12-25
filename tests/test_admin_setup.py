"""Roadmap 44a (15 Dec 2026): the checks and state behind the admin's Get started guide (admin_setup.py,
dashboard/panels/setup.py). Plan: docs/designs/admin-onboarding.md."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sonomill.settings import admin_setup as A  # noqa: E402
from sonomill import home as H  # noqa: E402

FRESH = {"owner_linked": False, "scripts_login": False, "music_exists": True, "music_writable": True,
         "music_free_gb": 60.0, "music_stop_gb": 10.0, "playlist_link": False, "songs": False, "backup_local": True,
         "backup_same_disk": True, "backup_ok": False, "backup_off": False, "restic": False, "alerts": False,
         "contact": False, "phone": False, "own_songs": 0, "tag_others_chosen": False, "tag_others": False}
READY = dict(FRESH, owner_linked=True, scripts_login=True, playlist_link=True, songs=True, backup_same_disk=False,
             backup_ok=True, restic=True, alerts=True, contact=True, phone=True, browser=True, radar=True,
             startup={"how": "windows", "can_switch": True, "on": True, "title": "Starts when you sign in"})


def by_id(steps):
    return {s["id"]: s for s in steps}


class Checks(unittest.TestCase):
    def test_fresh_install_has_nothing_done_but_the_folder(self):
        s = by_id(A.evaluate(FRESH, {}))
        self.assertEqual(s["music"]["status"], "done")
        for sid in ("me", "playlist", "sync", "backups", "alerts", "contact", "phone"):
            self.assertEqual(s[sid]["status"], "todo", sid)
        sm = A.summary(list(s.values()))
        self.assertEqual((sm["required_done"], sm["required_total"], sm["done"]), (1, 4, False))
        self.assertEqual(sm["next"]["id"], "me")

    def test_every_step_turns_done(self):
        st = {"kept_password": 1, "alert_seen": 1}
        steps = A.evaluate(READY, st)
        self.assertTrue(all(s["status"] in ("done", "later") for s in steps), [(s["id"], s["status"]) for s in steps])
        self.assertTrue(A.summary(steps)["done"])

    def test_me_needs_both_the_link_and_the_scripts_login(self):
        self.assertEqual(by_id(A.evaluate(dict(FRESH, owner_linked=True), {}))["me"]["status"], "todo")
        self.assertEqual(by_id(A.evaluate(dict(FRESH, owner_linked=True, scripts_login=True), {}))["me"]["status"], "done")
        self.assertEqual(by_id(A.evaluate(dict(FRESH, owner_linked=None), {}))["me"]["status"], "unknown")

    def test_placeholder_id_from_the_example_is_not_a_link(self):
        self.assertFalse(A._linked("PASTE-YOUR-NAVIDROME-USER-ID"))
        self.assertFalse(A._linked(""))
        self.assertTrue(A._linked("b3f1c2"))

    def test_music_folder_problems(self):
        self.assertEqual(by_id(A.evaluate(dict(FRESH, music_exists=False), {}))["music"]["status"], "todo")
        self.assertEqual(by_id(A.evaluate(dict(FRESH, music_writable=False), {}))["music"]["status"], "todo")
        low = by_id(A.evaluate(dict(FRESH, music_free_gb=4.0), {}))["music"]
        self.assertEqual(low["status"], "todo")
        self.assertIn("10 GB", low["text"])

    def test_backups_are_recommended_and_warn_about_the_same_disk(self):
        s = by_id(A.evaluate(dict(READY, backup_same_disk=True), {"kept_password": 1, "alert_seen": 1}))
        self.assertEqual(s["backups"]["kind"], A.RECOMMENDED)
        self.assertEqual(s["backups"]["status"], "todo")
        self.assertIn("same disk", s["backups"]["text"])
        self.assertTrue(A.summary(list(s.values()))["done"], "backups must not block 'done' (owner's pick, 15 Dec)")

    def test_backups_need_the_password_kept(self):
        s = by_id(A.evaluate(READY, {}))
        self.assertEqual(s["backups"]["status"], "todo")
        self.assertIn("password", s["backups"]["text"])

    def test_alerts_need_the_admin_to_see_the_test(self):
        self.assertEqual(by_id(A.evaluate(READY, {"kept_password": 1}))["alerts"]["status"], "todo")


class NewInstall(unittest.TestCase):
    def test_fresh_install_is_new(self):
        self.assertTrue(A.is_new(FRESH, {}))

    def test_existing_install_is_not_new(self):
        for k in ("playlist_link", "songs", "backup_ok"):
            self.assertFalse(A.is_new(dict(FRESH, **{k: True}), {}), k)

    def test_unreadable_counts_as_not_new(self):
        self.assertFalse(A.is_new(dict(FRESH, playlist_link=None), {}))
        self.assertFalse(A.is_new({}, {}))

    def test_closed_guide_does_not_reopen(self):
        for k in ("later", "hidden", "done_at"):
            self.assertFalse(A.is_new(FRESH, {k: 1}), k)


class State(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "admin-setup.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_required_step_cannot_be_skipped(self):
        # 20 Dec 2026 (roadmap 65 A1): "playlist" can be skipped where it is optional (a library of your own); on an empty
        # folder the skip doesn't count (tests/test_admin_setup_existing_library.py).
        for sid in ("me", "music", "sync"):
            with self.assertRaises(ValueError):
                A.apply({}, "skip", sid)

    def test_skip_and_unskip_a_recommended_step(self):
        st = A.apply({}, "skip", "contact")
        self.assertEqual(by_id(A.evaluate(FRESH, st))["contact"]["status"], "skipped")
        st = A.apply(st, "unskip", "contact")
        self.assertEqual(by_id(A.evaluate(FRESH, st))["contact"]["status"], "todo")

    def test_a_skipped_step_that_gets_done_shows_done(self):
        st = A.apply({}, "skip", "contact")
        self.assertEqual(by_id(A.evaluate(dict(FRESH, contact=True), st))["contact"]["status"], "done")

    def test_bad_actions_and_steps(self):
        with self.assertRaises(ValueError):
            A.apply({}, "explode")
        with self.assertRaises(ValueError):
            A.apply({}, "skip", "nope")

    def test_state_survives_a_restart(self):
        A.change("skip", "phone", path=self.path)
        A.change("later", path=self.path)
        st = A.read_state(self.path)
        self.assertEqual(st["skipped"], ["phone"])
        self.assertTrue(st["later"])
        A.change("show", path=self.path)
        self.assertNotIn("later", A.read_state(self.path))

    def test_broken_state_file_reads_as_empty(self):
        self.path.write_text("not json", encoding="utf-8")
        self.assertEqual(A.read_state(self.path), {})

    def test_done_is_recorded_once(self):
        d = A.status(READY, {"kept_password": 1, "alert_seen": 1}, path=self.path)
        self.assertTrue(d["summary"]["done"])
        first = A.read_state(self.path)["done_at"]
        A.status(READY, A.read_state(self.path), path=self.path)
        self.assertEqual(A.read_state(self.path)["done_at"], first)
        self.assertFalse(d["new_install"])


class Helpers(unittest.TestCase):
    def test_has_audio_stops_early_and_skips_hidden(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            self.assertFalse(A._has_audio(root))
            (root / ".hidden").mkdir()
            (root / ".hidden" / "x.mp3").write_bytes(b"")
            self.assertFalse(A._has_audio(root))
            (root / "Main").mkdir()
            (root / "Main" / "song.MP3").write_bytes(b"")
            self.assertTrue(A._has_audio(root))

    def test_device_walks_up_to_an_existing_folder(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNotNone(A._device(Path(t) / "not" / "made" / "yet"))
            self.assertEqual(A._device(Path(t) / "later"), A._device(t))

    def test_facts_never_raise(self):
        f = A.facts()
        for k in ("owner_linked", "scripts_login", "music_exists", "playlist_link", "songs", "alerts", "contact", "phone",
                  "own_songs", "tag_others_chosen"):
            self.assertIn(k, f)

    def test_every_step_links_a_real_dashboard_route(self):
        known = {"library/tagging", "library/names", "listeners/people", "listeners/add", "settings/storage", "settings/schedule", "settings/alerts",
                 "settings/keys", "settings/connect", "settings/models", "settings/worker", "settings/updates",
                 "settings/startup", "library/follow",                     # library/follow: Lidarr (65 A2, 21 Dec)
                 "settings/mixes",                                            # Release Radar (82, 25 Dec)
                 "settings/navidrome"}                                        # the Navidrome plugin (51 step 2, 21 Dec)
        for sid, _k, _t, _w, where in A.STEPS:
            self.assertIn(where, known, sid)


class NeverShipped(unittest.TestCase):
    def test_state_file_is_not_copied_into_a_home_or_committed(self):
        self.assertIn("admin-setup.json", H.SKIP_NAMES)
        self.assertIn("admin-setup.json", (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())
        # A running server has a real admin-setup.json in its folder, so the test asks git whether the file is tracked
        # instead of whether it exists (15 Dec 2026: the old check failed on every live server).
        import shutil
        import subprocess
        if shutil.which("git") and (ROOT / ".git").exists():
            out = subprocess.run(["git", "ls-files", "--", "admin-setup.json"], cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(out.stdout.strip(), "")


class Panel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = A.STATE_FILE
        A.STATE_FILE = Path(self.tmp.name) / "admin-setup.json"
        sys.path.insert(0, str(ROOT / "dashboard"))
        import importlib.util
        spec = importlib.util.spec_from_file_location("panel_setup_test", ROOT / "dashboard" / "panels" / "setup.py")
        self.p = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.p)
        self.logged = []

        class Ctx:
            def log(_s, msg):
                self.logged.append(msg)
        self.ctx = Ctx()

    def tearDown(self):
        A.STATE_FILE = self.old
        self.tmp.cleanup()

    def test_get_reports_steps_and_no_alert_yet(self):
        d = self.p.get()
        self.assertEqual(d["alerts"], [])
        self.assertEqual(len(d["data"]["steps"]), len(A.STEPS))

    def test_actions(self):
        code, d = self.p.act("skip", {"step": "phone"}, self.ctx)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(A.STATE_FILE.read_text())["skipped"], ["phone"])
        code, d = self.p.act("skip", {"step": "me"}, self.ctx)
        self.assertEqual(code, 400)
        self.assertEqual(self.p.act("rm -rf", {}, self.ctx)[0], 400)
        self.assertEqual(self.logged, ["setup guide: skip phone"])


if __name__ == "__main__":
    unittest.main()
