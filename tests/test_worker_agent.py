r"""Sonomill Worker agent W1 (7 Dec 2026): fuller GPU readings in /stats. 14 Dec 2026 (roadmap item 35): the owner's personal git
pull (POST /git/pull, -GitPullScript) and the retired v2 agent's port were removed. No Windows, no network.
python -m unittest tests.test_worker_agent -v"""
import importlib.util, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
from tests.repofiles import present  # noqa: E402  (live installs: only tracked files count)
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

    def test_old_git_pull_script_key_is_ignored(self):
        # an agent.json written before 14 Dec 2026 may still name a pull script: it loads, and nothing keeps it
        s = self.d / "pull.ps1"
        s.write_text("Write-Output ok", encoding="utf-8")
        cfg = self.cfg(git_pull_script=str(s))
        self.assertNotIn("git_pull_script", cfg)
        self.assertEqual(cfg["port"], 8190)


class GitPullGoneTest(unittest.TestCase):
    def test_no_git_pull_code(self):
        for name in ("_git_pull", "_git_script", "_git_lock", "GIT_PULL_TIMEOUT"):
            self.assertFalse(hasattr(WA, name), name)
        src = (ROOT / "worker" / "worker-agent.py").read_text(encoding="utf-8")
        self.assertNotIn('"git", "pull"', src)

    def test_installer_has_no_git_pull_script(self):
        src = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertNotIn("GitPullScript", src)
        self.assertNotIn("git_pull_script", src)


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
    """14 Dec 2026: the retired v2 agent's port is gone; LAPTOP_GIT_AGENT_PORT no longer changes anything."""
    def test_no_legacy_port(self):
        import importlib
        from sonomill.worker import client as laptop_ctl
        with mock.patch.dict(os.environ, {"LAPTOP_AGENT_PORT": "8190", "LAPTOP_GIT_AGENT_PORT": "8189"}, clear=False):
            mod = importlib.reload(laptop_ctl)
        self.addCleanup(importlib.reload, laptop_ctl)
        self.assertEqual(mod.PORT, 8190)
        self.assertFalse(hasattr(mod, "LEGACY_PORT"))


class GitSyncGoneTest(unittest.TestCase):
    """14 Dec 2026: the dashboard's Commit now / Pull now (the owner's personal git sync) are removed, not switched off."""
    def test_files_and_routes_are_gone(self):
        self.assertFalse(present(ROOT / "dashboard" / "gitsync.py"))
        self.assertFalse(present(ROOT / "dashboard" / "panels" / "git_sync.py"))
        self.assertNotIn("/api/git/", (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8"))
        classic = ROOT / "dashboard" / "static" / "index.html"        # the classic page itself may be gone too (PR 148)
        if classic.exists():
            self.assertNotIn("/api/git/", classic.read_text(encoding="utf-8"))
        js = ROOT / "dashboard" / "static" / "app" / "js"
        for f in js.rglob("*.js"):
            self.assertNotIn("git_sync", f.read_text(encoding="utf-8"), f.name)
