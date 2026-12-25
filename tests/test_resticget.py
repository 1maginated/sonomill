"""Get it for restic (25 Dec 2026, roadmap 71): the official file only, checked, tried once; a restic that is already there is
used and never replaced; nothing is downloaded without the press. No network and no real restic: both are stand-ins.
    python -m unittest tests.test_resticget -v
"""
import bz2
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "tests", ROOT / "dashboard", ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import test_admin_setup_page as page  # noqa: E402  (the Get started page in node)
from sonomill.ops import backup, programs, resticget as R  # noqa: E402
from sonomill.settings import admin_setup as A, keytest  # noqa: E402


def zipped(name="restic_0.20.0_windows_amd64.exe", body=b"program"):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, body)
    return b.getvalue()


def ran(code=0):
    return lambda cmd, **k: subprocess.CompletedProcess(cmd, code)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)
        self.dir = self.tmp / "helpers"
        env = {k: v for k, v in os.environ.items() if k not in ("SONO_RESTIC", "LOCALAPPDATA", "ProgramFiles")}
        env["PATH"] = str(self.tmp / "empty")
        self.asked = []
        self.data = bz2.compress(b"program")
        for p in (mock.patch.object(programs, "folder", return_value=self.dir), mock.patch.dict(os.environ, env, clear=True),
                  mock.patch.object(R.shutil, "which", return_value=None), mock.patch.object(R, "_download", self.download),
                  mock.patch.object(R, "_job", {"thread": None, "got": 0, "problem": ""})):
            p.start()
            self.addCleanup(p.stop)
        self.offer("f.bz2", self.data)

    def download(self, url, limit, seen):
        self.asked.append(url)
        if seen:
            seen(len(self.data) // 2)
        return self.data

    def offer(self, file, data, sha=None, size=None):
        self.data = data
        p = mock.patch.object(R, "release", return_value=(file, sha or hashlib.sha256(data).hexdigest(), size or len(data), 7))
        p.start()
        self.addCleanup(p.stop)

    def fails(self, words, **k):
        with self.assertRaisesRegex(R.Failed, words):
            R.install(run=k.pop("run", ran()), **k)
        self.assertEqual(list(self.dir.iterdir()) if self.dir.exists() else [], [], "nothing half-done stays")


class Fetch(Base):
    def test_both_kinds_of_release(self):
        for file, data in (("f.bz2", bz2.compress(b"program")), ("f.zip", zipped())):
            self.offer(file, data)
            self.assertIsNone(R.find())
            where = R.install(run=ran())
            self.assertEqual(R.find(), where)
            self.assertEqual(backup.restic_bin(), where)
            self.assertEqual([p.name for p in self.dir.iterdir()], [Path(where).name])
            self.assertEqual(Path(where).read_bytes(), b"program")
            if os.name != "nt":
                self.assertTrue(os.access(where, os.X_OK))
            Path(where).unlink()
        self.assertTrue(all(u.startswith("https://github.com/restic/restic/releases/download/v%s/" % R.VERSION) for u in self.asked))

    def test_a_restic_somebody_has_is_used_and_never_replaced(self):
        with mock.patch.object(R.shutil, "which", return_value="/usr/bin/restic"):
            self.assertEqual(R.install(run=ran()), "/usr/bin/restic")
        with mock.patch.dict(os.environ, SONO_RESTIC="/my/restic"):
            self.assertEqual(R.install(run=ran()), "/my/restic")
        self.assertEqual((self.asked, self.dir.exists()), ([], False))
        mine = R.install(run=ran())
        self.assertEqual(R.install(run=ran()), mine)
        self.assertEqual(len(self.asked), 1)
        with mock.patch.object(R.shutil, "which", return_value="/usr/bin/restic"):      # theirs wins over the fetched one
            self.assertEqual(R.find(), "/usr/bin/restic")

    def test_a_changed_file_is_thrown_away(self):
        self.offer("f.bz2", bz2.compress(b"program"), sha="0" * 64)
        self.fails("isn't the file")

    def test_a_download_that_breaks_off(self):
        self.offer("f.bz2", bz2.compress(b"program"), size=5000)
        self.fails("stopped halfway")

    def test_no_network(self):
        with mock.patch.object(R, "_download", side_effect=OSError("no route")):
            self.fails("is online")

    def test_nothing_useful_inside(self):
        for file, data in (("f.bz2", b"not packed"), ("f.zip", b"no zip"), ("f.zip", zipped("readme.txt"))):
            self.offer(file, data)
            self.fails("no restic in it")

    def test_a_program_that_wont_start(self):
        self.fails("doesn't start", run=ran(1))
        self.fails("doesn't start", run=mock.Mock(side_effect=OSError("blocked")))

    def test_no_right_to_write_or_no_room_is_said_before_the_download(self):
        with mock.patch.object(programs.tempfile, "TemporaryFile", side_effect=PermissionError()):
            self.fails("can't write in .*nothing was downloaded")
        with mock.patch.object(programs.shutil, "disk_usage", return_value=mock.Mock(free=1000)):
            self.fails("too full")
        self.assertEqual(self.asked, [])

    def test_a_save_that_fails(self):
        with mock.patch.object(programs, "replace_retry", side_effect=PermissionError()):
            self.fails("couldn't be saved")

    def test_a_computer_without_a_release(self):
        with mock.patch.object(R, "release", return_value=None):
            self.fails("no ready-made")
            self.assertFalse(R.status()["can_get"])


class Releases(unittest.TestCase):
    def test_which_file_for_which_computer(self):
        for (system, machine), part in {("Windows", "AMD64"): "windows_amd64.zip", ("Windows", "ARM64"): "windows_amd64.zip",
                                        ("Linux", "x86_64"): "linux_amd64.bz2", ("Linux", "aarch64"): "linux_arm64.bz2",
                                        ("Darwin", "arm64"): "darwin_arm64.bz2"}.items():
            self.assertTrue(R.release(system, machine)[0].endswith(part), (system, machine))
        self.assertIsNone(R.release("Linux", "armv7l"))
        for file, sha, size, unpacked in R.FILES.values():
            self.assertTrue(file.startswith("restic_%s_" % R.VERSION))
            self.assertRegex(sha, "^[0-9a-f]{64}$")
            self.assertTrue(5 * R.MB < size < unpacked < 100 * R.MB)


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise Asked(sentence)

    def log(self, msg):
        self.logs.append(msg)


class Asked(Exception):
    pass


class Press(Base):
    """panels/storage_settings.py, get_restic."""
    def setUp(self):
        super().setUp()
        from panels import storage_settings
        self.P = storage_settings
        p = mock.patch.object(R, "install", side_effect=lambda seen=None, _i=R.install: _i(run=ran(), seen=seen))
        p.start()
        self.addCleanup(p.stop)

    def test_asks_first_with_the_size_and_the_place(self):
        with mock.patch.object(R, "release", return_value=R.FILES[("windows", "x86_64")]), self.assertRaises(Asked) as cm:
            self.P.act("get_restic", {}, Ctx())
        for words in ("restic %s" % R.VERSION, "GitHub", "14 MB download", "40 MB on disk"):
            self.assertIn(words, str(cm.exception))
        self.assertEqual(self.P.act("get_restic", {"follow": True}, Ctx())[0], 502)     # following never starts one
        R.status(), A.status({"restic": False}, {"done_at": 1})
        self.assertEqual(self.asked, [])

    def test_the_press_fetches_it(self):
        ctx = Ctx()
        code, r = self.P.act("get_restic", {"confirmed": True}, ctx)
        self.assertEqual((code, r["message"]), (200, "The backup program is ready."))
        R._job["thread"].join(5)
        self.assertIn("saved to", ctx.logs[0])
        self.assertEqual(self.P.act("get_restic", {}, Ctx())[0], 200)       # there now: no question, no download
        self.assertEqual(len(self.asked), 1)

    def test_a_problem_reaches_the_page(self):
        with mock.patch.object(R, "_download", side_effect=OSError()):
            code, r = self.P.act("get_restic", {"confirmed": True}, Ctx())
        self.assertEqual(code, 502)
        self.assertIn("is online", r["error"])

    def test_a_slow_download_is_followed_and_never_started_twice(self):
        go, calls = threading.Event(), []

        def slow(url, limit, seen):
            calls.append(1)
            seen(limit // 2)
            go.wait(10)
            return self.data
        wait = R.wait
        with mock.patch.object(R, "_download", slow), mock.patch.object(R, "wait", lambda s: wait(0.2)):
            code, r = self.P.act("get_restic", {"confirmed": True}, Ctx())
            self.assertTrue(code == 200 and r["running"])
            self.assertIn(r["restic"]["percent"], range(40, 60))
            self.assertTrue(self.P.act("get_restic", {}, Ctx())[1]["running"])          # a second press joins, no question
            go.set()
            R._job["thread"].join(5)
            self.assertNotIn("running", self.P.act("get_restic", {"follow": True}, Ctx())[1])
        self.assertEqual(len(calls), 1)

    def test_no_release_for_this_computer(self):
        with mock.patch.object(R, "release", return_value=None):
            code, r = self.P.act("get_restic", {"confirmed": True}, Ctx())
        self.assertEqual(code, 400)
        self.assertIn("package manager", r["error"])


class Words(Base):
    def test_every_place_names_the_button(self):
        self.assertIn("Get it on System > Backups", R.MISSING)
        with mock.patch.object(keytest.sonokeys, "get", return_value="x"):
            ok, why = keytest._backup(mock.Mock(side_effect=FileNotFoundError()))
        self.assertIsNone(ok)
        self.assertIn("Get it on System > Backups", why)
        with mock.patch.object(backup, "read_status", return_value=None), mock.patch.object(backup.sonopaths, "SCHEDULER", "builtin"):
            self.assertIn("Get it on System > Backups", backup.health_row()["text"])
            with mock.patch.object(backup, "restic_bin", return_value="/usr/bin/restic"):
                self.assertIn("Back up now", backup.health_row()["text"])

    def test_the_fetched_program_stays_out_of_the_backup(self):
        with mock.patch.object(backup, "HERE", self.tmp), mock.patch.object(backup, "stage_navidrome", return_value=None), \
                mock.patch.object(backup, "repository", return_value=("rclone:x:y", False)):
            self.assertIn(str(self.tmp / "helpers"), backup.paths(dict(backup.DEFAULTS))[1])

    def step(self, **f):
        f = dict({"restic": False, "backup_same_disk": True, "backup_off": False}, **f)
        return next(s for s in A.status(f, {"done_at": 1})["steps"] if s["id"] == "backups")

    def test_get_started_says_the_missing_program_first(self):
        s = self.step()
        self.assertIn("restic", s["text"])
        self.assertTrue(s["restic"]["can_get"])
        self.assertNotIn("restic", self.step(restic=True))
        self.assertNotIn("restic", self.step(backup_off=True))


@unittest.skipUnless(page.NODE, "node is not installed")
class Pages(unittest.TestCase):
    OFFER = {"here": False, "can_get": True, "version": "0.20.0", "project": "https://github.com/restic/restic", "mb": 14, "busy": False}

    def guide(self, **step):
        d = page.status()
        next(s for s in d["steps"] if s["id"] == "backups").update(key_ready=False, **step)
        return page.run("out.h = m.guideHtml(%s);" % json.dumps(d))["h"]

    def test_get_started(self):
        h = self.guide(restic=self.OFFER, can_back_up=False)
        self.assertIn("data-get-restic", h)
        self.assertNotIn('data-run-job="backup"', h)
        for words in ("0.20.0 (14 MB)", 'href="https://github.com/restic/restic"', "Sonomill's own folder"):
            self.assertIn(words, h)
        h = self.guide(can_back_up=True)
        self.assertNotIn("data-get-restic", h)
        h = self.guide(restic=dict(self.OFFER, can_get=False), can_back_up=False)
        self.assertNotIn("data-get-restic", h)
        self.assertIn("package manager", h)

    def test_storage_and_backups(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "storagesettings.js").as_uri()
        b = {"enabled": True, "covers": True, "music": False, "check_day": "sun", "keep": {"daily": 7, "weekly": 4, "monthly": 6}}
        out = page.run("const p = await import(%s); out.r = %s.map(r => p.backupHtml(%s, null, r));" % (
            json.dumps(js), json.dumps([self.OFFER, dict(self.OFFER, here=True)]), json.dumps(b)))["r"]
        self.assertIn("data-get-restic", out[0])
        self.assertNotIn("data-get-restic", out[1])


if __name__ == "__main__":
    unittest.main()
