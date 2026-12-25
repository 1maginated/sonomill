"""Roadmap item 30: updater.py installs a release with a backup, a health check and rollback. Every command is faked."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "dashboard"))

import updatecheck as UC  # noqa: E402
import updater as UP  # noqa: E402

UP_RUN = UP._run


class Fake:
    """Records commands; answers git and pip like a healthy checkout unless told otherwise."""
    def __init__(self):
        self.cmds, self.fail, self.dirty, self.remote = [], set(), "", "https://github.com/1maginated/sonomill.git"
        self.up_before = {"dashboard", "listener page"}
        self.up_after = {"dashboard", "listener page"}
        self.switched = False
        self.backup_json = {"restic": True, "password_set": True}
        self.background = {}                          # what a restart of a background task says; "restarted" when not named

    def run(self, cmd, timeout=900):
        self.cmds.append(cmd)
        s = " ".join(cmd)
        for f in self.fail:
            if f in s:
                return 1, "boom"
        if "$n='" in s:
            return 0, self.background.get(s.split("$n='")[1].split("'")[0], "restarted") + "\n"
        if s.startswith("git remote"):
            return 0, self.remote
        if s.startswith("git status"):
            return 0, self.dirty
        if "rev-parse -q --verify" in s:
            return 0, "b" * 40
        if s == "git rev-parse HEAD":
            return 0, "a" * 40
        if "checkout" in s:
            self.switched = "a" * 40 not in s
            return 0, ""
        if "sonomill.ops.backup status" in s:
            return 0, json.dumps(self.backup_json)
        return 0, ""

    def probe(self, url):
        up = self.up_after if self.switched else self.up_before
        return any(name in up for name, urls in UP.PROBES.items() if url in urls)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.f = Fake()
        self.notes = []
        self.old = {k: getattr(UP, k) for k in ("STATE", "REQUEST", "LOCK", "LOG", "RECEIVER_STATUS", "ROOT", "_run", "_probe", "_sleep", "_notify", "_lost_after")}
        self.old_uc = (UC.CONFIG, UC.STATE, UC.installed, UC._fetch, UC._targets)
        (d / "dashboard").mkdir()
        (d / "dashboard" / "config.json").write_text('{"a": 1}', encoding="utf-8")
        (d / "users.json").write_text("{}", encoding="utf-8")
        (d / ".git").mkdir()
        UP.STATE, UP.REQUEST, UP.LOCK, UP.LOG = (str(d / n) for n in ("run.json", "req.json", "run.lock", "run.log"))
        UP.RECEIVER_STATUS = str(d / "receiver.json")
        UP.ROOT = d
        UP._run, UP._probe, UP._sleep = self.f.run, self.f.probe, lambda s: None
        UP._notify = lambda t, x, lvl: self.notes.append((t, lvl))
        UP._lost_after = lambda tag: []               # never this computer's own scheduled tasks
        UC.CONFIG, UC.STATE = str(d / "dashboard" / "config.json"), str(d / "check.json")
        UC.installed = lambda: "0.2.0"
        UC._fetch = lambda: [{"tag_name": "v0.2.1"}, {"tag_name": "v0.3.0"}]
        UC._targets = lambda: {}
        self.d = d
        # 16 Dec 2026: pin the install layout to the fake git checkout above. Inside a Docker container layout() saw
        # /.dockerenv, said "container" and the updater stopped, so two tests failed only in the sonotest stack.
        self._layout_env = {k: os.environ.get(k) for k in ("SONO_UPDATE_LAYOUT", "SONO_IN_DOCKER")}
        os.environ["SONO_UPDATE_LAYOUT"] = "git"

    def tearDown(self):
        for k, v in self._layout_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for k, v in self.old.items():
            setattr(UP, k, v)
        UC.CONFIG, UC.STATE, UC.installed, UC._fetch, UC._targets = self.old_uc
        self.tmp.cleanup()

    def cmd_text(self):
        return [" ".join(c) for c in self.f.cmds]


class Install(Base):
    def test_happy_path_in_order(self):
        rec = UP.install("v0.2.1", lay="windows")
        self.assertEqual(rec["result"], "done", rec)
        steps = [s["step"] for s in rec["steps"]]
        self.assertEqual(steps, ["checks", "backup", "probe", "switch", "health"])
        cmds = self.cmd_text()
        i_backup = next(i for i, c in enumerate(cmds) if "sonomill.ops.backup run" in c)
        i_stop = next(i for i, c in enumerate(cmds) if "Stop-ScheduledTask" in c)
        i_co = next(i for i, c in enumerate(cmds) if "checkout" in c)
        i_pip = next(i for i, c in enumerate(cmds) if "pip install" in c)
        i_start = next(i for i, c in enumerate(cmds) if "Start-ScheduledTask" in c)
        self.assertTrue(i_backup < i_stop < i_co < i_pip < i_start)
        self.assertTrue((self.d / rec["backup"]["copy"] / "dashboard" / "config.json").is_file())
        self.assertIn("users.json", rec["backup"]["files"])
        self.assertEqual(self.notes[-1], ("Sonomill updated to 0.2.1", "ok"))
        self.assertEqual(UP.load()["last"]["result"], "done")
        self.assertFalse(Path(UP.LOCK).exists())

    def test_a_plain_checkout_says_that_a_restart_is_due(self):
        """22 Dec 2026: the page said "is installed" while the old version still ran."""
        from panels import updates
        self.assertIsNone(UP.restart_needed())
        self.assertIn("Restart Sonomill", UP.install("v0.2.1", lay="git")["message"])
        self.assertEqual(UP.restart_needed(), {"version": "0.2.1", "running": "0.2.0"})
        self.assertEqual(updates._restart(), UP.restart_needed())
        UC.installed = lambda: "0.2.1"
        d = updates.get()
        self.assertEqual(d["summary"], "restart to use 0.2.1")
        self.assertIn("0.2.0 still runs", d["alerts"][0]["text"])
        self.assertIsNone(UP.restart_needed(loaded_at=time.time() + 1))              # it was started again since
        with mock.patch.object(UP, "restart_needed", create=True):                   # the old updater.py is still in memory
            del UP.restart_needed
            self.assertEqual(updates._restart()["version"], "0.2.1")

    def test_an_install_that_restarts_by_itself_asks_for_nothing(self):
        for lay in ("windows", "docker"):
            self.assertNotIn("Restart", UP.install("v0.2.1", lay=lay)["message"])
            self.assertIsNone(UP.restart_needed())

    def test_the_listener_page_is_looked_for_on_its_own_port(self):
        self.assertEqual(UP._page_urls(), ["http://127.0.0.1:4541/sonomill/api/ping", "http://127.0.0.1:4541/api/ping"])
        cfg = self.d / "dashboard" / "config.json"
        cfg.write_text('{"listener_web": {"port": 4641, "host": "192.168.1.9"}}', encoding="utf-8")
        urls = UP._page_urls()
        self.assertIn("http://127.0.0.1:4641/api/ping", urls)
        self.assertIn("http://192.168.1.9:4641/api/ping", urls)
        self.assertFalse([u for u in urls if "4541" in u])                           # another copy's page must not count
        (self.d / ".env").write_text("# ports\nSONO_PAGE_PORT=4741   # mine\nSONO_BIND_IP=0.0.0.0\n", encoding="utf-8")
        self.assertEqual(UP._page_urls("docker")[1:], ["http://127.0.0.1:4741/api/ping"])
        UP._probe = lambda url: ":4641/" in url
        self.assertEqual(UP._answering(), ["listener page"])
        cfg.write_text('{"listener_web": "x"}', encoding="utf-8")
        self.assertEqual(UP._answering(), [])

    def test_its_own_files_never_show_up_in_git(self):
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for path in (self.old["STATE"], self.old["REQUEST"], UP.RESTART_REQUEST):
            self.assertIn(Path(path).name, ignored)

    def test_backup_copy_is_in_the_ignored_local_folder(self):
        rec = UP.install("v0.2.1", lay="git")
        self.assertTrue(rec["backup"]["copy"].replace("\\", "/").startswith("local/update-backups/"))
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("/local/", ignore)

    def test_health_failure_rolls_back(self):
        self.f.up_after = {"dashboard"}
        rec = UP.install("v0.2.1", lay="windows")
        self.assertEqual(rec["result"], "rolled_back")
        self.assertIn("listener page", rec["message"])
        cos = [c for c in self.cmd_text() if "checkout" in c]
        self.assertEqual(len(cos), 2)
        self.assertIn("a" * 40, cos[-1])
        self.assertEqual(self.notes[-1][1], "warn")

    def test_pip_failure_rolls_back(self):
        self.f.fail.add("pip install")
        # the rollback's pip fails too, so this ends as failed and says where the settings are
        rec = UP.install("v0.2.1", lay="git")
        self.assertEqual(rec["result"], "failed")
        self.assertIn("local/update-backups", rec["message"].replace("\\", "/"))
        self.assertEqual(self.notes[-1][1], "bad")

    def test_services_that_were_down_before_are_not_required(self):
        self.f.up_before = {"dashboard"}
        self.f.up_after = {"dashboard"}
        self.assertEqual(UP.install("v0.2.1", lay="git")["result"], "done")

    def test_edited_files_stop_before_anything_changes(self):
        self.f.dirty = " M dashboard/server.py"
        rec = UP.install("v0.2.1", lay="git")
        self.assertEqual(rec["result"], "stopped")
        self.assertFalse(any("checkout" in c or "sonomill.ops.backup run" in c for c in self.cmd_text()))

    def test_edited_runtime_file_does_not_stop(self):
        self.f.dirty = " M password-resets.json"
        self.assertEqual(UP.install("v0.2.1", lay="git")["result"], "done")

    def test_edited_update_check_file_does_not_stop(self):
        self.f.dirty = " M update-check.json\n M password-resets.json"
        self.assertEqual(UP.install("v0.2.1", lay="git")["result"], "done")

    def test_other_edits_still_stop_beside_a_runtime_file(self):
        self.f.dirty = " M update-check.json\n M updater.py"
        self.assertEqual(UP.install("v0.2.1", lay="git")["result"], "stopped")

    def test_runtime_file_is_in_the_update_backup(self):
        (self.d / "password-resets.json").write_text('{"requests": [1]}', encoding="utf-8")
        rec = UP.install("v0.2.1", lay="git")
        self.assertIn("password-resets.json", rec["backup"]["files"])
        self.assertEqual((self.d / "password-resets.json").read_text(encoding="utf-8"), '{"requests": [1]}')

    def test_wrong_remote_stops(self):
        self.f.remote = "https://github.com/someone/fork.git"
        self.assertEqual(UP.install("v0.2.1", lay="git")["result"], "stopped")

    def test_missing_tag_stops(self):
        self.f.fail.add("rev-parse -q --verify")
        rec = UP.install("v0.2.1", lay="git")
        self.assertEqual(rec["result"], "stopped")
        self.assertIn("v0.2.1", rec["message"])

    def test_failed_backup_stops(self):
        self.f.fail.add("sonomill.ops.backup run")
        rec = UP.install("v0.2.1", lay="git")
        self.assertEqual(rec["result"], "stopped")
        self.assertFalse(any("checkout" in c for c in self.cmd_text()))

    def test_no_restic_still_copies_settings(self):
        self.f.backup_json = {"restic": False, "password_set": False}
        rec = UP.install("v0.2.1", lay="git")
        self.assertEqual(rec["result"], "done")
        self.assertFalse(rec["backup"]["restic"])
        self.assertFalse(any("sonomill.ops.backup run" in c for c in self.cmd_text()))

    def test_major_and_older_versions_are_refused(self):
        self.assertEqual(UP.install("v1.0.0", lay="git")["result"], "stopped")
        self.assertEqual(UP.install("v0.1.0", lay="git")["result"], "stopped")
        self.assertEqual(self.f.cmds, [])

    def test_major_allowed_by_hand(self):
        self.assertEqual(UP.install("v1.0.0", lay="git", major=True)["result"], "done")

    def test_container_and_pipx_refuse(self):
        for lay in ("container", "pipx"):
            rec = UP.install("v0.2.1", lay=lay)
            self.assertEqual(rec["result"], "stopped")
        self.assertEqual(self.f.cmds, [])

    def test_docker_layout_rebuilds(self):
        UP.install("v0.2.1", lay="docker")
        self.assertIn("docker compose up -d --build", self.cmd_text())

    def test_one_at_a_time(self):
        Path(UP.LOCK).write_text("1")
        self.assertEqual(UP.install("v0.2.1", lay="git")["result"], "stopped")
        self.assertTrue(Path(UP.LOCK).exists(), "someone else's lock is left alone")

    def test_commands_are_lists_not_shell_strings(self):
        UP.install("v0.2.1", lay="windows")
        self.assertTrue(all(isinstance(c, list) for c in self.f.cmds))

    def test_manual_rollback(self):
        UP.install("v0.2.1", lay="git")
        self.f.cmds.clear()
        self.assertIsNone(UP.rollback("git"))
        self.assertTrue(any("a" * 40 in c and "checkout" in c for c in self.cmd_text()))


def open_now():
    """An update window that is open right now. "00:00-23:59" is closed for the day's last minute, and a run met it (22 Dec 2026)."""
    import time
    h = time.localtime().tm_hour
    return "%02d:00-%02d:00" % ((h - 1) % 24, (h + 2) % 24)


class Tick(Base):
    def config(self, **kw):
        (self.d / "dashboard" / "config.json").write_text(json.dumps({"updates": kw}), encoding="utf-8")

    def test_request_is_installed_and_removed(self):
        self.assertIsNone(UP.request("v0.3.0", by="milique"))
        rec = UP.tick(now=1000)
        self.assertEqual(rec["tag"], "v0.3.0")
        self.assertIn("milique", rec["reason"])
        self.assertIsNone(UP.pending())

    def test_old_request_is_dropped(self):
        UP.request("v0.2.1", now=0)
        self.assertIsNone(UP.tick(now=UP.REQUEST_MAX_AGE_S + 10))
        self.assertIsNone(UP.pending())
        self.assertEqual(self.f.cmds, [])

    def test_bad_request_refused(self):
        self.assertIsNotNone(UP.request("main; rm -rf /"))

    def test_tick_records_that_the_updater_runs(self):
        UP.tick(now=1234)
        self.assertEqual(UP.load()["seen_at"], 1234)

    def test_auto_off_does_nothing(self):
        self.assertIsNone(UP.tick())
        self.assertEqual(self.f.cmds, [])

    def test_auto_in_window_installs_the_patch_only(self):
        self.config(auto=True, window=open_now())
        rec = UP.tick()
        self.assertEqual(rec["tag"], "v0.2.1")

    def test_auto_outside_window_waits(self):
        import time
        t = time.localtime()
        h = (t.tm_hour + 2) % 24
        self.config(auto=True, window="%02d:00-%02d:30" % (h, h))
        self.assertIsNone(UP.tick())

    def test_auto_skips_minor_unless_allowed(self):
        UC._fetch = lambda: [{"tag_name": "v0.3.0"}]
        self.config(auto=True, window=open_now())
        self.assertIsNone(UP.tick())
        self.config(auto=True, window=open_now(), allow_minor=True)
        UC.STATE = str(self.d / "check2.json")
        self.assertEqual(UP.tick()["tag"], "v0.3.0")

    def test_a_version_that_rolled_back_is_not_retried_by_itself(self):
        self.config(auto=True, window=open_now())
        self.f.up_after = set()
        self.assertEqual(UP.tick()["result"], "rolled_back")
        self.f.cmds.clear()
        self.assertIsNone(UP.tick())
        self.assertEqual([c for c in self.cmd_text() if "checkout" in c], [])


class HeldBack(Base):
    """24 Dec 2026: a release that removes a file a job on this computer uses is not installed until somebody says so."""
    LOST = [{"job": "Artist Lookup", "file": "durable.py", "in": "artist-web-run.py", "use": "sonomill.core.durable", "import": True, "path": "", "script": "C:/nav/artist-web-run.py"}]

    def setUp(self):
        super().setUp()
        self.lost = list(self.LOST)
        self.config = lambda **kw: Tick.config(self, **kw)
        UP._lost_after = lambda tag: self.lost
        self.config(auto=True, window=open_now(), allow_minor=True)

    def test_an_automatic_update_waits_and_says_so_once(self):
        rec = UP.tick()
        self.assertEqual(rec["result"], "held")
        self.assertIn('Artist Lookup needs durable.py (named in artist-web-run.py): use "from sonomill.core import durable" instead.', rec["message"])
        self.assertFalse(self.f.switched)
        self.assertEqual(self.notes, [("Sonomill update waits for you", "warn")])
        self.assertEqual(UP.load()["last"]["result"], "held")
        at = UP.load()["held"]["at"]
        self.assertEqual(UP.tick()["result"], "held")                       # 15 minutes later: the same, without a message
        self.assertEqual((len(self.notes), UP.load()["held"]["at"]), (1, at))
        self.assertEqual(UP.load()["last"]["ended_at"], rec["ended_at"])
        UP._write(UP.STATE, dict(UP.load(), held=None, last={"tag": "v0.2.0", "result": "done", "from_commit": "c" * 40}))
        UP.tick()
        self.assertEqual(UP.load()["last"]["from_commit"], "c" * 40)          # going back still means the last real install
        self.notes.pop()
        self.lost = self.LOST + [dict(self.LOST[0], job="Covers")]           # another job: that is news
        UP.tick()
        self.assertEqual(len(self.notes), 2)
        self.assertFalse(self.f.switched)

    def test_install_now_goes_ahead_once_it_was_said(self):
        UP.request("v0.3.0")
        self.assertEqual(UP.tick()["result"], "held")                        # nobody had seen the warning yet
        self.assertFalse(self.f.switched)
        UP.request("v0.3.0")
        rec = UP.tick()
        self.assertEqual(rec["result"], "done")
        self.assertIn("Artist Lookup needs durable.py", rec["message"])
        self.assertNotIn("held", UP.load())

    def test_after_the_job_is_changed_it_installs_by_itself(self):
        UP.tick()
        self.lost = []
        self.assertEqual(UP.tick()["result"], "done")
        self.assertNotIn("held", UP.load())

    def test_the_check_never_stops_an_update(self):
        UP._lost_after = self.old["_lost_after"]
        with mock.patch("sonomill.ops.lost_files.after_update", side_effect=RuntimeError):
            self.assertEqual(UP.tick()["result"], "done")

    def test_settings_updates_shows_it(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("updates_panel_held", ROOT / "dashboard" / "panels" / "updates.py")
        P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(P)
        UP.tick()
        got = P.get()
        self.assertIn("Artist Lookup needs durable.py", got["data"]["updater"]["held"])
        self.assertEqual((got["alerts"][0]["key"], got["summary"]), ("update-held", "0.3.0 waits for you"))
        c = Ctx()
        P.act("install", {"tag": "v0.3.0"}, c)
        self.assertIn("These jobs stop working until you change them. Artist Lookup needs", c.asked[0])
        self.assertIn("Install Sonomill 0.3.0 anyway?", c.asked[0])


class WhereTheTestsRun(Base):
    """16 Dec 2026: the tests behave the same on a PC and inside the Docker sonotest stack."""
    def test_the_tests_use_the_git_layout_even_in_docker(self):
        os.environ["SONO_IN_DOCKER"] = "1"
        self.assertEqual(UP.layout(), "git")

    def test_a_rolled_back_version_is_not_retried_in_docker_either(self):
        os.environ["SONO_IN_DOCKER"] = "1"
        (self.d / "dashboard" / "config.json").write_text(json.dumps({"updates": {"auto": True, "window": open_now()}}),
                                                          encoding="utf-8")
        self.f.up_after = set()
        self.assertEqual(UP.tick()["result"], "rolled_back")
        self.assertIsNone(UP.tick())

    def test_without_the_pin_docker_is_still_detected(self):
        os.environ.pop("SONO_UPDATE_LAYOUT", None)
        os.environ["SONO_IN_DOCKER"] = "1"
        self.assertEqual(UP.layout(), "container")


class Policy(unittest.TestCase):
    def test_allowed(self):
        A = UC.allowed
        self.assertTrue(A("0.2.0", "0.2.1", "stable")[0])
        self.assertFalse(A("0.2.0", "0.3.0", "stable")[0])
        self.assertTrue(A("0.2.0", "0.3.0", "stable", allow_minor=True)[0])
        self.assertTrue(A("0.2.0", "0.3.0", "stable", manual=True)[0])
        self.assertFalse(A("0.2.0", "0.3.0-beta.1", "stable", manual=True)[0])
        self.assertTrue(A("0.2.0", "0.3.0-beta.1", "beta")[0])
        self.assertFalse(A("0.2.0", "1.0.0", "beta", manual=True)[0])
        self.assertFalse(A("0.2.1", "0.2.0", "beta", manual=True)[0])

    def test_window(self):
        import time
        base = time.mktime((2026, 12, 14, 3, 30, 0, 0, 0, -1))
        self.assertTrue(UC.in_window("03:00-05:00", base))
        self.assertFalse(UC.in_window("04:00-05:00", base))
        self.assertTrue(UC.in_window("23:00-04:00", base))
        self.assertFalse(UC.in_window("bad", base))

    def test_settings_validation(self):
        clean, err = UC.validate({"auto": True, "window": "02:00 - 04:30", "allow_minor": True})
        self.assertIsNone(err)
        self.assertEqual(clean["window"], "02:00-04:30")
        self.assertIsNotNone(UC.validate({"window": "25:00-01:00"})[1])
        self.assertIsNotNone(UC.validate({"auto": "yes"})[1])


class Ctx:
    is_local, is_tailnet, proxied, user = False, False, True, "milique"

    def __init__(self):
        self.asked = []

    def need_confirm(self, body, msg):
        self.asked.append(msg)

    def log(self, m):
        pass


class Panel(Base):
    def setUp(self):
        super().setUp()
        import importlib.util
        spec = importlib.util.spec_from_file_location("updates_panel_test30", ROOT / "dashboard" / "panels" / "updates.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)
        UC.check(now=1000)

    def test_install_asks_first_and_writes_a_request(self):
        c = Ctx()
        code, body = self.P.act("install", {"tag": "v0.3.0"}, c)
        self.assertEqual(code, 200, body)
        self.assertEqual(len(c.asked), 1)
        self.assertEqual(UP.pending()["tag"], "v0.3.0")
        self.assertEqual(UP.pending()["by"], "milique")
        # the dashboard never runs the install itself; on Windows it only starts the Sonomill Updater task (15 Dec 2026)
        self.assertEqual([c for c in self.f.cmds if c[:2] != ["schtasks", "/Run"]], [])

    def test_install_only_the_newest(self):
        code, _ = self.P.act("install", {"tag": "v0.2.1"}, Ctx())
        self.assertEqual(code, 400)
        self.assertIsNone(UP.pending())

    def test_cancel(self):
        UP.request("v0.2.1")
        self.assertEqual(self.P.act("cancel", {}, Ctx())[0], 200)
        self.assertIsNone(UP.pending())

    def test_data_shows_the_updater(self):
        UP.tick(now=__import__("time").time())
        u = self.P.get()["data"]["updater"]
        self.assertTrue(u["running"])
        self.assertTrue(u["can_install"])


@unittest.skipUnless(shutil.which("git"), "needs git")
class RealGit(unittest.TestCase):
    """_checkout with real git: the live password-resets.json survives the release that stops tracking it, and the
    rollback to a release that still tracks it."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.old = (UP.ROOT, UP._run, UP.LOG)
        UP.ROOT, UP._run, UP.LOG = self.d, UP_RUN, str(self.d / "run.log")
        self.git("init", "-q")
        (self.d / "password-resets.json").write_text('{"requests": []}', encoding="utf-8")
        (self.d / "app.py").write_text("v1", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "tracks it")
        self.old_commit = self.git("rev-parse", "HEAD").strip()
        self.git("rm", "-q", "--cached", "password-resets.json")
        (self.d / ".gitignore").write_text("password-resets.json\n", encoding="utf-8")
        (self.d / "app.py").write_text("v2", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "untracks it")
        self.new_commit = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", self.old_commit)

    def tearDown(self):
        UP.ROOT, UP._run, UP.LOG = self.old
        self.tmp.cleanup()

    def git(self, *args):
        p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "advice.detachedHead=false",
                            *args], cwd=str(self.d), capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def live(self):
        return (self.d / "password-resets.json").read_text(encoding="utf-8")

    def test_edited_copy_survives_the_update_and_the_rollback(self):
        (self.d / "password-resets.json").write_text('{"requests": ["live"]}', encoding="utf-8")
        self.assertTrue(UP._checkout(self.new_commit))
        self.assertEqual((self.d / "app.py").read_text(encoding="utf-8"), "v2")
        self.assertEqual(self.live(), '{"requests": ["live"]}')
        self.assertEqual(self.git("status", "--porcelain", "--untracked-files=no").strip(), "")
        self.assertTrue(UP._checkout(self.old_commit))
        self.assertEqual((self.d / "app.py").read_text(encoding="utf-8"), "v1")
        self.assertEqual(self.live(), '{"requests": ["live"]}')

    def test_unedited_copy_is_not_deleted(self):
        self.assertTrue(UP._checkout(self.new_commit))
        self.assertEqual(self.live(), '{"requests": []}')

    def test_failed_checkout_still_puts_it_back(self):
        (self.d / "password-resets.json").write_text('{"requests": ["live"]}', encoding="utf-8")
        self.assertFalse(UP._checkout("no-such-ref"))
        self.assertEqual(self.live(), '{"requests": ["live"]}')

    def test_repository_no_longer_tracks_them(self):
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for rel in UP.RUNTIME_FILES:
            p = subprocess.run(["git", "ls-files", "--", rel], cwd=str(ROOT), capture_output=True, text=True)
            if p.returncode == 0:
                self.assertEqual(p.stdout.strip(), "", rel)
            self.assertIn(rel, ignored)


class Docs(unittest.TestCase):
    def test_windows_task_script_and_guide(self):
        ps = (ROOT / "contrib" / "windows" / "Register-UpdaterTask.ps1").read_text(encoding="utf-8")
        self.assertIn("updater.py tick", ps)
        self.assertIn("Sonomill Updater", ps)
        guide = (ROOT / "docs" / "UPDATING.md").read_text(encoding="utf-8")
        self.assertIn("updater.py", guide)


if __name__ == "__main__":
    unittest.main()
