"""25 Dec 2026: an update also restarts Sonomill's other long-running Windows tasks. The listen receiver answers Instant Mix, and
it ran the code from before the update for days, because the updater only knew the dashboard and the listener page."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import updater as UP  # noqa: E402
from test_updater import Base  # noqa: E402

RECEIVER, POLL = "YouTube Listen Receiver", "Navidrome Now Playing Poll"


class Background(Base):
    def restarts(self):
        return [c[-1].split("$n='")[1].split("'")[0] for c in self.f.cmds if "$n='" in c[-1]]

    def receiver_at(self, bind="100.64.0.5:8766"):
        Path(UP.RECEIVER_STATUS).write_text(json.dumps({"state": "listening", "bind": bind}), encoding="utf-8")
        return "http://%s/health" % bind

    def test_every_service_of_the_schedule_is_restarted_by_an_update(self):
        """The next long-running program Sonomill gets must not be forgotten the same way."""
        jobs = json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
        tasks = {j["replaces"] for j in jobs if j.get("service")}
        self.assertEqual(tasks, set(UP.TASKS) | set(UP.BACKGROUND))
        for j in jobs:
            if j.get("replaces") in UP.BACKGROUND:
                self.assertEqual(j["steps"][0]["run"], UP.BACKGROUND[j["replaces"]] + ".py")

    def test_after_the_new_files_and_packages_are_there(self):
        rec = UP.install("v0.2.1", lay="windows")
        self.assertEqual(rec["result"], "done", rec)
        self.assertEqual(rec["background"], {RECEIVER: "restarted", POLL: "restarted"})
        cmds = self.cmd_text()
        first = next(i for i, c in enumerate(cmds) if "$n='" in c)
        self.assertGreater(first, max(i for i, c in enumerate(cmds) if "checkout" in c or "pip install" in c))
        self.assertEqual(self.notes[-1][1], "ok")

    def test_only_on_windows_tasks(self):
        for lay in ("docker", "git"):
            UP.install("v0.2.1", lay=lay)
        self.assertEqual(self.restarts(), [])

    def test_a_task_that_is_off_or_not_there_is_fine(self):
        self.f.background = {RECEIVER: "absent", POLL: "off"}
        rec = UP.install("v0.2.1", lay="windows")
        self.assertEqual((rec["result"], self.notes[-1][1]), ("done", "ok"))
        self.assertNotIn("old version", rec["message"])

    def test_one_that_does_not_come_back_is_said(self):
        self.f.background = {POLL: "failed"}
        rec = UP.install("v0.2.1", lay="windows")
        self.assertEqual((rec["result"], self.notes[-1][1]), ("done", "warn"))
        self.assertIn(POLL + " didn't start again", rec["message"])
        self.assertNotIn(RECEIVER, rec["message"])

    def test_a_receiver_that_stops_answering_rolls_back_and_is_restarted_on_the_old_files(self):
        url = self.receiver_at()
        fake = self.f.probe
        UP._probe = lambda u: (not self.f.switched) if u == url else fake(u)
        rec = UP.install("v0.2.1", lay="windows")
        self.assertIn("listen receiver", rec["expected"])
        self.assertEqual(rec["result"], "rolled_back", rec)
        self.assertIn("the listen receiver did not answer", rec["message"])
        self.assertEqual(self.restarts(), [RECEIVER, POLL] * 2)

    def test_a_receiver_that_was_down_before_does_not_stop_an_update(self):
        self.receiver_at()
        self.assertEqual(UP.install("v0.2.1", lay="windows")["result"], "done")

    def test_the_address_in_the_status_file_is_only_ever_an_address(self):
        self.assertEqual(UP._receiver_urls("windows"), [])
        self.assertEqual(UP._receiver_urls("docker"), [])
        self.receiver_at("evil.example/x?y:80")
        self.assertEqual(UP._receiver_urls("windows"), [])

    def test_restart_and_rollback_do_it_too(self):
        self.assertEqual(UP.restart(lay="windows")["result"], "done")
        self.assertEqual(self.restarts(), [RECEIVER, POLL])
        UP.install("v0.2.1", lay="windows")
        self.f.cmds.clear()
        self.assertIsNone(UP.rollback(lay="windows"))
        self.assertEqual(self.restarts(), [RECEIVER, POLL])

    def test_the_first_tick_after_the_update_that_brings_this_catches_up_once(self):
        """The updater from before this change installs the version with it, and leaves the receiver alone."""
        with mock.patch.dict(os.environ, SONO_UPDATE_LAYOUT="windows"):
            UP._write(UP.STATE, {"last": {"tag": "v0.2.1", "result": "done", "layout": "windows", "message": "installed"}})
            UP.tick()
            self.assertEqual(self.restarts(), [RECEIVER, POLL])
            last = UP.load()["last"]
            self.assertEqual((last["background"][RECEIVER], last["message"]), ("restarted", "installed"))
            UP.tick()
            self.assertEqual(self.restarts(), [RECEIVER, POLL])

    def test_nothing_to_catch_up_after_other_runs(self):
        for last in ({}, {"result": "stopped", "layout": "windows"}, {"result": "done", "layout": "git"}, {"result": "done", "layout": "docker"}):
            UP._write(UP.STATE, {"last": last})
            self.assertEqual(UP.catch_up(), {})
        self.assertEqual(self.restarts(), [])


class ReceiverRestart(unittest.TestCase):
    def test_it_starts_again_at_once_on_the_same_port(self):
        """Linux kept the port for a minute after the last requests, and the new receiver gave up: "another copy is running"."""
        import socket
        with tempfile.TemporaryDirectory() as d, socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            s.close()
            cmd = [sys.executable, "-m", "sonomill.listening.listen_receiver", "--port", str(port), "--data", d + "/l.jsonl",
                   "--token-file", d + "/t", "--plugin-token-file", d + "/p"]
            get = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
            for _turn in range(2):
                p = subprocess.Popen(cmd, cwd=str(ROOT), env=dict(os.environ, SONO_NAV=d), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    end, seen = time.time() + 30, None
                    while seen is None and time.time() < end and p.poll() is None:
                        try:
                            with get("http://127.0.0.1:%d/health" % port, timeout=2) as r:
                                seen = json.loads(r.read())
                        except OSError:
                            time.sleep(0.1)
                    self.assertIsNotNone(seen, "the receiver ended with %s" % p.poll())
                    self.assertLess(abs(time.time() - seen["started"]), 60)
                finally:
                    p.kill()
                    p.wait()


@unittest.skipUnless(os.name == "nt" and os.environ.get("GITHUB_ACTIONS"), "makes real Windows tasks, so only on GitHub's throwaway computers")
class RealTasks(unittest.TestCase):
    """The PowerShell in _refresh() against real scheduled tasks."""
    TASK = "Sonomill Test Receiver"

    def ps(self, text):
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", text], capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def folder(self, name):
        d = Path(self.tmp.name) / name
        d.mkdir()
        (d / "listen_receiver.py").write_text(
            "import os, pathlib, time\nh = pathlib.Path(__file__).resolve().parent\n(h / 'pid.txt').write_text(str(os.getpid()))\ntime.sleep(600)\n",
            encoding="utf-8")
        for file, wait in (("waits.vbs", "True"), ("leaves.vbs", "False")):
            (d / file).write_text('Dim c, a\nFor Each a In WScript.Arguments\nc = c & """" & a & """ "\nNext\n'
                                  'CreateObject("WScript.Shell").Run Trim(c), 0, %s\n' % wait, encoding="ascii")
        return d

    def pid(self, d, other_than=None):
        end = time.time() + 60
        while time.time() < end:
            try:
                n = int((d / "pid.txt").read_text())
                if n != other_than:
                    return n
            except (OSError, ValueError):
                pass
            time.sleep(0.2)
        self.fail("no process started in %s" % d.name)

    def alive(self, pid):
        return bool(self.ps("Get-Process -Id %d -ErrorAction SilentlyContinue | ForEach-Object { $_.Id }; exit 0" % pid).strip())

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.log = []
        for target, value in (("BACKGROUND", {self.TASK: "listen_receiver"}), ("_log", self.log.append)):
            m = mock.patch.object(UP, target, value)
            m.start()
            self.addCleanup(m.stop)
        self.addCleanup(self.ps, "Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(py|wscript)' -and $_.CommandLine -match 'listen_receiver.py' } | "
                                 "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; "
                                 "Unregister-ScheduledTask -TaskName '%s' -Confirm:$false -ErrorAction SilentlyContinue; exit 0" % self.TASK)

    def task(self, d, how):
        script = str(d / "listen_receiver.py")
        run, args = (sys.executable, '"%s" --bind 127.0.0.1' % script) if how == "direct" else (
            "wscript.exe", '//B //Nologo "%s" "%s" "%s" --bind 127.0.0.1' % (d / (how + ".vbs"), sys.executable, script))
        if how == "relative":
            run, args = sys.executable, "listen_receiver.py --bind 127.0.0.1"
        self.ps("$a=New-ScheduledTaskAction -Execute '%s' -Argument '%s' -WorkingDirectory '%s'; "
                "$p=New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -RunLevel Highest; "
                "$s=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew; "
                "Register-ScheduledTask -TaskName '%s' -Action $a -Principal $p -Settings $s -Force | Out-Null" % (run, args, d, self.TASK))

    def test_the_old_process_is_gone_and_a_new_one_runs(self):
        other = self.folder("second copy")
        keep = subprocess.Popen([sys.executable, str(other / "listen_receiver.py")])
        self.addCleanup(keep.wait)
        self.addCleanup(keep.kill)
        for how in ("waits", "leaves", "direct", "relative"):
            with self.subTest(how=how):
                d = self.folder(how)
                with mock.patch.object(UP, "ROOT", d):
                    self.assertEqual(UP._refresh(self.TASK), "absent" if how == "waits" else "off", self.log)
                    self.task(d, how)
                    self.assertEqual(UP._refresh(self.TASK), "off", self.log)          # it isn't running: left alone
                    self.ps("Start-ScheduledTask -TaskName '%s'" % self.TASK)
                    old = self.pid(d)
                    time.sleep(1)
                    t = time.time()
                    self.assertEqual(UP._refresh(self.TASK), "restarted", self.log)
                    print("%s: restarted in %.1f s" % (how, time.time() - t))
                    new = self.pid(d, other_than=old)
                    self.assertFalse(self.alive(old), how)
                    self.assertTrue(self.alive(new), how)
                    self.assertIsNone(keep.poll(), "the second copy of Sonomill was stopped")
                    self.ps("Stop-ScheduledTask -TaskName '%s'; Stop-Process -Id %d -Force -ErrorAction SilentlyContinue; exit 0" % (self.TASK, new))
                    time.sleep(1)


if __name__ == "__main__":
    unittest.main()
