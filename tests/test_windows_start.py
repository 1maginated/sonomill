r"""23 Dec 2026, from the fresh-install test: how Sonomill starts, runs without a window and stops (sonomill/ops/background.py,
startup.py, restart.py). The sign-in task had Windows' defaults: stopped after 72 hours, not started on battery, and a console
window that stopped Sonomill when it was closed. Here everything is faked; OnGitHub runs the real thing on GitHub's throwaway
computers only, so the test suite never touches the tasks or the desktop of somebody's own PC."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill import cli  # noqa: E402
from sonomill.ops import background as B  # noqa: E402
from sonomill.ops import restart, scheduler, startup  # noqa: E402

NS = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
OLD = ("<?xml version=\"1.0\" encoding=\"UTF-16\"?>\r\n<Task version=\"1.2\"><Settings><DisallowStartIfOnBatteries>true</DisallowStartIfOnBatteries>"
       "<StopIfGoingOnBatteries>true</StopIfGoingOnBatteries></Settings><Actions><Exec><Command>C:\\x\\sonomill.EXE</Command>"
       "<Arguments>run --home C:\\Users\\a\\Sonomill</Arguments></Exec></Actions></Task>")


class Task(unittest.TestCase):
    def xml(self, **k):
        return startup.task_xml("C:/Users/A & B/Sonomill", account=k.pop("account", "PC\\A & B"), **k)

    def test_no_time_limit_no_battery_rules_no_window(self):
        t = ET.fromstring(self.xml().replace(' encoding="UTF-16"', ""))
        get = lambda path: t.find("/".join(NS + p for p in path.split("/"))).text
        self.assertEqual(get("Settings/ExecutionTimeLimit"), "PT0S")
        self.assertEqual(get("Settings/DisallowStartIfOnBatteries"), "false")
        self.assertEqual(get("Settings/StopIfGoingOnBatteries"), "false")
        self.assertEqual(get("Settings/MultipleInstancesPolicy"), "IgnoreNew")
        self.assertEqual(get("Triggers/LogonTrigger/UserId"), "PC\\A & B")
        self.assertEqual(get("Principals/Principal/RunLevel"), "LeastPrivilege")
        self.assertIn('run --background --home "C:/Users/A & B/Sonomill"', get("Actions/Exec/Arguments"))

    def test_pythonw_is_used_where_there_is_one(self):
        with tempfile.TemporaryDirectory() as t:
            for n in ("python.exe", "pythonw.exe"):
                (Path(t) / n).write_text("")
            exe = str(Path(t) / "python.exe")
            self.assertTrue(B.python(True, exe).endswith("pythonw.exe"))
            self.assertTrue(B.python(False, str(Path(t) / "pythonw.exe")).endswith("python.exe"))
            (Path(t) / "pythonw.exe").unlink()
            self.assertEqual(B.python(True, exe), exe)

    def test_an_old_task_is_found_and_repaired(self):
        calls, state = [], {"xml": OLD, "create": 0}

        def run(cmd, timeout=30):
            calls.append(list(cmd))
            if "/Query" in cmd:
                return (0, state["xml"]) if state["xml"] else (1, "not found")
            if "/Create" in cmd:
                if state["create"] == 0:
                    state["xml"] = Path(cmd[cmd.index("/XML") + 1]).read_bytes().decode("utf-16")
                return state["create"], "ERROR: Access is denied." if state["create"] else "SUCCESS"
            return 0, ""
        s = startup.status("C:/S", lay="pipx", run=run, nt=True)
        self.assertEqual((s["on"], s["old"]), (False, True))
        self.assertIn("after 3 days", s["sentence"])
        self.assertFalse(startup.start_now("C:/S", run=run, nt=True), "an old task is never used to start it")
        state["create"] = 1
        self.assertIn("as administrator", startup.repair("C:/S", run=run, nt=True, lay="pipx"))
        state["create"] = 0
        self.assertIn("Repaired", startup.repair("C:/S", run=run, nt=True, lay="pipx"))
        self.assertTrue(startup.status("C:/S", lay="pipx", run=run, nt=True)["on"])
        self.assertEqual(startup.repair("C:/S", run=run, nt=True, lay="pipx"), "")
        self.assertTrue(startup.start_now("C:/S", run=run, nt=True))
        self.assertEqual(calls[-1], ["schtasks", "/Run", "/TN", "Sonomill"])
        state["xml"], n = "", len(calls)
        self.assertEqual(startup.repair("C:/S", run=run, nt=True, lay="pipx"), "", "never makes a task nobody asked for")
        self.assertEqual(len(calls), n + 1)
        for lay in ("windows", "git", "container"):
            self.assertEqual(startup.repair("C:/S", run=run, nt=True, lay=lay), "")
        self.assertEqual(len(calls), n + 1, "the original server's own tasks are not looked at")


class Supervise(unittest.TestCase):
    def go(self, codes, up=(), stopped=lambda: False, secs=1):
        self.slept, self.t, codes, up = [], 0, list(codes), list(up)

        def once(home):
            self.t += secs
            return codes.pop(0)
        code = B.supervise("/h", once=once, sleep=self.slept.append, clock=lambda: self.t, up=lambda: up.pop(0) if up else False, stopped=stopped)
        return code, codes

    def test_a_stop_on_purpose_ends_it(self):
        self.assertEqual(self.go([0]), (0, []))
        self.assertEqual(self.slept, [])

    def test_a_failure_starts_it_again_later_each_time(self):
        self.go([1, 1, 1, 1, 1, 0])
        self.assertEqual(len(self.slept), 30 + 60 + 120 + 300 + 300)
        self.go([1, 1, 0], secs=700)
        self.assertEqual(len(self.slept), 60, "it ran a while each time: always the short wait")

    def test_never_beside_another_sonomill(self):
        self.assertEqual(self.go([1], up=[True]), (0, [1]))
        self.assertEqual(self.go([1, 1], up=[False, True]), (0, [1]))

    def test_a_stop_while_it_waits(self):
        self.assertEqual(self.go([1, 1], stopped=lambda: True), (0, [1]))


class StartAndStop(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        for p in (mock.patch.object(startup, "layout", lambda: "pipx"), mock.patch.object(scheduler, "STOP_FILE", Path(self.home.name) / "stop.json")):
            p.start()
            self.addCleanup(p.stop)

    def beat(self, age=10, **k):
        return {"services": True, "jobs": {"_scheduler": dict({"heartbeat": (datetime.now() - timedelta(seconds=age)).isoformat()}, **k),
                                           "dashboard": {"state": "running"}}}

    def test_start(self):
        begun, answers = [], [False, False, True]
        ok, text = B.start(self.home.name, up=lambda: answers.pop(0), begin=begun.append, sleep=lambda s: None)
        self.assertEqual((ok, begun), (True, [self.home.name]))
        self.assertIn("http://127.0.0.1:", text)
        self.assertEqual(B.start(self.home.name, up=lambda: True, begin=begun.append)[0], True)
        self.assertEqual(len(begun), 1, "already running: nothing is started")
        ok, text = B.start(self.home.name, up=lambda: False, begin=begun.append, sleep=lambda s: None, seconds=3)
        self.assertFalse(ok)
        self.assertIn("sonomill.log", text)

    def test_stop(self):
        states = [self.beat(), self.beat(), self.beat(state="stopped")]
        ok, text = B.stop(self.home.name, status=lambda: states.pop(0) if len(states) > 1 else states[0], sleep=lambda s: None)
        self.assertTrue(ok, text)
        self.assertEqual(scheduler.take_stop()["by"], "the command line")
        self.assertIsNone(scheduler.take_stop(), "a request counts once")
        self.assertEqual(B.stop(self.home.name, up=lambda: False, status=lambda: self.beat(age=900)), (True, "Sonomill isn't running."))
        self.assertFalse(B.stop(self.home.name, up=lambda: True, status=lambda: {})[0])
        with mock.patch.object(startup, "layout", lambda: "container"):
            self.assertIn("docker compose stop", B.stop(self.home.name)[1])

    def test_the_card_can_stop_it_only_where_the_scheduler_runs_everything(self):
        self.assertTrue(restart.can_stop(sched_status=self.beat(), upd_layout="pipx")["ok"])
        self.assertIn("sonomill start", restart.can_stop(sched_status=self.beat(), upd_layout="pipx")["text"])
        self.assertFalse(restart.can_stop(sched_status=self.beat(age=900), upd_layout="pipx")["ok"])
        for lay, word in (("container", "docker compose stop"), ("docker", "docker compose stop"), ("windows", "Task Scheduler")):
            r = restart.can_stop(sched_status={}, upd_layout=lay)
            self.assertFalse(r["ok"])
            self.assertIn(word, r["text"])

    def test_open_starts_it_first(self):
        seen = []
        B.open_dashboard(self.home.name, up=lambda: True, begin=lambda h: seen.append("start"), browse=seen.append)
        self.assertEqual(seen, [B.url()])
        B.open_dashboard(self.home.name, up=lambda: False, begin=lambda h: (True, "up"), browse=seen.append)
        self.assertEqual(seen[-1], B.url())
        B.open_dashboard(self.home.name, up=lambda: False, begin=lambda h: (False, "no"), browse=seen.append)
        self.assertTrue(seen[-1].endswith("sonomill.log"))


class Shortcuts(unittest.TestCase):
    def test_made_and_removed(self):
        with tempfile.TemporaryDirectory() as t:
            home, desk, menu = Path(t) / "it's home", Path(t) / "Desktop", Path(t) / "Programs"
            for d in (home, desk, menu):
                d.mkdir()
            (home / "sonoweb" / "static").mkdir(parents=True)
            png = (ROOT / "sonoweb" / "static" / "apple-touch-icon.png").read_bytes()
            (home / "sonoweb" / "static" / "apple-touch-icon.png").write_bytes(png)
            made = []

            def ps(script, env=None):
                if env is None:
                    return "%s\r\n%s\r\n" % (desk, menu)
                self.assertNotIn("it's", script, "a path never goes into the script itself")
                Path(env["SONO_LNK"]).write_text("lnk")
                made.append(env)
                return ""
            self.assertFalse(B.has_shortcuts(ps))
            ok, text = B.shortcuts(home, True, ps)
            self.assertTrue(ok, text)
            self.assertEqual([Path(e["SONO_LNK"]) for e in made], [desk / "Sonomill.lnk", menu / "Sonomill.lnk"])
            self.assertIn("open --home", made[0]["SONO_ARGS"])
            ico = Path(made[0]["SONO_ICO"]).read_bytes()
            self.assertEqual((ico[:6], ico[22:]), (b"\0\0\1\0\1\0", png))
            self.assertTrue(B.has_shortcuts(ps))
            self.assertTrue(B.shortcuts(home, False, ps)[0])
            self.assertFalse(B.has_shortcuts(ps))

    def test_a_refusal_is_said(self):
        def ps(script, env=None):
            raise OSError("not allowed")
        self.assertEqual(B.shortcuts("/h", True, ps), (False, "The shortcuts couldn't be made: not allowed"))


@unittest.skipUnless(os.environ.get("GITHUB_ACTIONS") == "true", "starts a real Sonomill and makes a real task: GitHub's computers only")
class OnGitHub(unittest.TestCase):
    def test_start_and_stop_for_real(self):
        import socket
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = str(s.getsockname()[1])
            home = Path(t) / "Sono mill"
            site = Path(t) / "site"                  # like pipx: only the package is on the path, and the app files are in the home folder
            shutil.copytree(ROOT / "sonomill", site / "sonomill", ignore=shutil.ignore_patterns("__pycache__"))
            env = dict(os.environ, SONO_HOME=str(home), DASH_PORT=port, PYTHONPATH=str(site), SONO_PAYLOAD=str(ROOT), PYTHONIOENCODING="utf-8")
            for k in ("SONO_CONFIG", "SONO_USERS", "SONO_KEYS_FILE"):
                env.pop(k, None)

            def sono(*args):
                r = subprocess.run([sys.executable, "-m", "sonomill", *args, "--home", str(home)], env=env, cwd=t, capture_output=True, text=True, timeout=240)
                return r.returncode, r.stdout + r.stderr
            self.assertEqual(sono("setup", "--quiet")[0], 0)
            try:
                code, out = sono("start")
                log = home / "digest" / "scheduler" / "sonomill.log"
                self.assertEqual(code, 0, out + (log.read_text(encoding="utf-8", errors="replace")[-3000:] if log.exists() else ""))
                self.assertIn("already running", sono("start")[1])
            finally:
                code, out = sono("stop")
            self.assertEqual(code, 0, out)
            self.assertIn("has stopped", out)
            with mock.patch.dict(os.environ, {"DASH_PORT": port}):
                self.assertFalse(B.running())
            jobs = json.loads((home / "digest" / "scheduler-status.json").read_text(encoding="utf-8"))["jobs"]
            self.assertEqual(jobs["_scheduler"]["state"], "stopped")

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_windows_takes_the_task_and_the_shortcuts(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(startup, "TASK", "Sonomill"):
            self.assertNotEqual(startup._run(["schtasks", "/Query", "/TN", "Sonomill"])[0], 0, "a clean computer")
            said = []
            try:
                self.assertEqual(cli.service(t, "install", call=lambda c: startup._run(c)[0], say=said.append), 0, said)
                self.assertEqual(startup._task(startup._run), (True, False), startup._run(["schtasks", "/Query", "/TN", "Sonomill", "/XML"])[1])
            finally:
                cli.service(t, "remove", call=lambda c: startup._run(c)[0], say=said.append)
            self.assertEqual(startup._task(startup._run), (False, False))
            try:
                ok, text = B.shortcuts(t, True)
                self.assertTrue(ok, text)
                self.assertTrue(B.has_shortcuts())
            finally:
                self.assertTrue(B.shortcuts(t, False)[0])
            self.assertFalse(B.has_shortcuts())


if __name__ == "__main__":
    unittest.main()
