r"""Sonomill Worker agent W1 (7 Dec 2026): the jobs the old laptop-agent-v2 did that the repo agent lacked: a fixed git pull and
fuller GPU readings in /stats. No Windows, no network: subprocess is faked. python -m unittest tests.test_worker_agent -v"""
import importlib.util, json, os, subprocess, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_spec = importlib.util.spec_from_file_location("worker_agent", ROOT / "worker" / "worker-agent.py")
WA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(WA)


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        (self.d / "worker.token").write_text("t" * 48, encoding="utf-8")

    def cfg(self, **extra):
        c = {"bind_address": "10.0.0.5", "port": 8190, "token_file": str(self.d / "worker.token")}
        c.update(extra)
        p = self.d / "agent.json"
        p.write_text(json.dumps(c), encoding="utf-8")
        return WA._read_config(p)

    def test_no_git_script_by_default(self):
        self.assertIsNone(self.cfg()["git_pull_script"])

    def test_git_script_must_be_an_existing_ps1(self):
        s = self.d / "pull.ps1"
        s.write_text("Write-Output ok", encoding="utf-8")
        self.assertEqual(self.cfg(git_pull_script=str(s))["git_pull_script"], str(s.resolve()))
        self.assertIsNone(self.cfg(git_pull_script=str(self.d / "missing.ps1"))["git_pull_script"])
        (self.d / "pull.bat").write_text("x", encoding="utf-8")
        self.assertIsNone(self.cfg(git_pull_script=str(self.d / "pull.bat"))["git_pull_script"])
        self.assertIsNone(self.cfg(git_pull_script="pull.ps1")["git_pull_script"])          # relative paths are refused


class GitPullTest(unittest.TestCase):
    SCRIPT = r"C:\Users\x\navidrome-clone\pull.ps1"

    def run_ok(self, *a, **k):
        return subprocess.CompletedProcess(a[0], 0, stdout="fetching\nup to date: abc123\n", stderr="")

    def test_not_set_up(self):
        code, out = WA._git_pull({"git_pull_script": None})
        self.assertEqual(code, 404)
        self.assertIn("not set up", out["error"])

    def test_runs_only_the_fixed_command(self):
        with mock.patch.object(WA.subprocess, "run", side_effect=self.run_ok) as run:
            code, out = WA._git_pull({"git_pull_script": self.SCRIPT})
        self.assertEqual((code, out["ok"], out["note"]), (200, True, "up to date: abc123"))
        args = run.call_args[0][0]
        self.assertEqual(args, ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", self.SCRIPT, "-Force"])
        self.assertEqual(run.call_args[1]["timeout"], WA.GIT_PULL_TIMEOUT)

    def test_failure_and_timeout(self):
        bad = subprocess.CompletedProcess([], 1, stdout="", stderr="fatal: not a git repository\n")
        with mock.patch.object(WA.subprocess, "run", return_value=bad):
            code, out = WA._git_pull({"git_pull_script": self.SCRIPT})
        self.assertEqual((code, out["ok"]), (502, False))
        self.assertIn("not a git repository", out["note"])
        with mock.patch.object(WA.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 120)):
            self.assertEqual(WA._git_pull({"git_pull_script": self.SCRIPT})[0], 504)

    def test_one_pull_at_a_time(self):
        WA._git_lock.acquire()
        try:
            code, out = WA._git_pull({"git_pull_script": self.SCRIPT})
        finally:
            WA._git_lock.release()
        self.assertEqual(code, 409)


class StatsTest(unittest.TestCase):
    def test_parse_full_gpu_row(self):
        g = WA._parse_gpu_stats("85.3, 1875, 2100, 7001, 8001, 45, P2, 30, 115.0, 0x0000000000000004")
        self.assertEqual((g["power_w"], g["sm_mhz"], g["sm_max_mhz"], g["mem_mhz"], g["mem_max_mhz"]), (85.3, 1875, 2100, 7001, 8001))
        self.assertEqual((g["fan_pct"], g["pstate"], g["mem_util_pct"], g["power_limit_w"]), (45, "P2", 30, 115.0))
        self.assertEqual(g["throttle"], ["sw_power_cap"])

    def test_parse_na_values(self):
        g = WA._parse_gpu_stats("[N/A], 300, [N/A], 405, 405, [N/A], P8, 0, [N/A], 0x0000000000000000")
        self.assertIsNone(g["power_w"])
        self.assertIsNone(g["fan_pct"])
        self.assertEqual(g["throttle"], [])

    def test_parse_garbage(self):
        self.assertEqual(WA._parse_gpu_stats("nonsense"), {})


class LegacyPortTest(unittest.TestCase):
    """9 Dec 2026: the retired v2 agent's port is asked only when LAPTOP_GIT_AGENT_PORT is set on purpose."""
    def _load(self, env):
        import importlib
        import laptop_ctl
        with mock.patch.dict(os.environ, env, clear=False):
            for k in ("LAPTOP_AGENT_PORT", "LAPTOP_GIT_AGENT_PORT"):
                if k not in env:
                    os.environ.pop(k, None)
            mod = importlib.reload(laptop_ctl)
        self.addCleanup(importlib.reload, laptop_ctl)
        return mod

    def test_no_legacy_probe_by_default(self):
        mod = self._load({"LAPTOP_AGENT_PORT": "8190"})
        self.assertEqual((mod.PORT, mod.LEGACY_PORT), (8190, 8190))

    def test_legacy_port_when_asked(self):
        mod = self._load({"LAPTOP_AGENT_PORT": "8190", "LAPTOP_GIT_AGENT_PORT": "8189"})
        self.assertEqual((mod.PORT, mod.LEGACY_PORT), (8190, 8189))


class GitSyncPortTest(unittest.TestCase):
    """The dashboard's Pull now asks the Worker first and falls back to the old v2 agent while that one still runs."""
    def setUp(self):
        sys.path.insert(0, str(ROOT / "dashboard"))
        import gitsync
        import laptop_ctl
        self.G, self.LC = gitsync, laptop_ctl
        for p in (mock.patch.object(laptop_ctl, "_enabled", return_value=True), mock.patch.object(laptop_ctl, "PORT", 8190),
                  mock.patch.object(laptop_ctl, "LEGACY_PORT", 8189), mock.patch.object(gitsync, "_done", side_effect=lambda a, c, ok, m: (c, {"ok": ok, "message": m}))):
            p.start()
            self.addCleanup(p.stop)

    def test_worker_answers(self):
        with mock.patch.object(self.LC, "_req", return_value=(200, {"ok": True, "note": "up to date"})) as req:
            code, out = self.G.pull()
        self.assertEqual(code, 200)
        self.assertEqual(req.call_args[1]["port"], 8190)

    def test_falls_back_to_old_agent(self):
        answers = [(404, {"ok": False, "error": "git pull is not set up on this Worker"}), (200, {"ok": True, "note": "pulled"})]
        with mock.patch.object(self.LC, "_req", side_effect=answers) as req:
            code, out = self.G.pull()
        self.assertEqual(code, 200)
        self.assertEqual([c[1]["port"] for c in req.call_args_list], [8190, 8189])

    def _status(self, answers):
        self.G._st[0], self.G._st[1] = 0, None
        with mock.patch.object(self.G, "_git", return_value=(0, "")), mock.patch.object(self.G, "_unpushed", return_value=0), \
                mock.patch.object(self.LC, "_req", side_effect=answers) as req:
            return self.G.status(), [c[1]["port"] for c in req.call_args_list]

    def test_status_asks_the_worker_first(self):
        out, ports = self._status([(200, {"gpu": {}, "cpu": {}})])
        self.assertEqual(ports, [8190])
        self.assertTrue(out["agent"])
        self.assertTrue(out["pull_ready"])
        self.assertEqual(out["agent_ver"], "Worker")

    def test_status_falls_back_to_old_agent(self):
        out, ports = self._status([(None, None), (200, {"agent": "2.2"})])
        self.assertEqual(ports, [8190, 8189])
        self.assertTrue(out["pull_ready"])
        self.assertEqual(out["agent_ver"], "2.2")

    def test_status_nothing_answers(self):
        out, ports = self._status([(None, None), (None, None)])
        self.assertFalse(out["agent"])
        self.assertFalse(out["pull_ready"])


if __name__ == "__main__":
    unittest.main()
