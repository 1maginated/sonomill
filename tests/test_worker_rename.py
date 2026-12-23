r"""Sonomill Worker rename (W2, 7 Dec 2026): laptop-helper/ became worker/. The server finds its token in the new place and still
reads the old one, so an existing install keeps working. python -m unittest tests.test_worker_rename -v"""
import importlib, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.worker import client as LC  # noqa: E402
from tests.repofiles import files  # noqa: E402  (live installs: only tracked files count)


class TokenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.nav = Path(self.tmp.name)
        p = mock.patch.object(LC._sp, "NAV", self.nav)
        p.start()
        self.addCleanup(p.stop)

    def put(self, rel, text):
        f = self.nav / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text + "\n", encoding="utf-8")

    def test_new_token_place_wins(self):
        self.put("laptop-helper/laptop-agent.token", "old" * 20)
        self.put("worker/worker.token", "new" * 20)
        self.assertEqual(LC.token_file(), self.nav / "worker" / "worker.token")
        self.assertEqual(LC._token(), "new" * 20)

    def test_old_token_still_read(self):
        self.put("laptop-helper/laptop-agent.token", "old" * 20)
        self.assertEqual(LC._token(), "old" * 20)

    def test_no_token(self):
        self.assertEqual(LC.token_file(), self.nav / "worker" / "worker.token")
        self.assertEqual(LC._token(), "")


class LayoutTest(unittest.TestCase):
    def test_worker_folder_has_the_helper(self):
        for f in ("worker-agent.py", "install.ps1", "uninstall.ps1", "restart.ps1", "create-token.py", "services.example.json"):
            self.assertTrue((ROOT / "worker" / f).is_file(), f)

    def test_old_folder_only_points_to_the_new_one(self):
        old = ROOT / "laptop-helper"
        self.assertEqual(sorted(p.name for p in files(old)), ["README.md"])
        self.assertIn("worker/", (old / "README.md").read_text(encoding="utf-8"))

    def test_installer_names(self):
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("'Sonomill Worker'", ps)
        self.assertIn("SonomillWorker", ps)
        self.assertIn("'Sonomill Laptop Agent'", ps)          # the old task is found and replaced
        self.assertIn("[ValidateSet('laptop', 'desktop', '')]", ps)

    def test_task_keeps_itself_running(self):
        """8 Dec: the Worker task stopped and stayed down. Windows' task defaults stop it on battery and after 3 days,
        and never restart it. The server's require_ac rule already handles battery, so the task must not."""
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        for bit in ("-AllowStartIfOnBatteries", "-DontStopIfGoingOnBatteries", "-ExecutionTimeLimit ([TimeSpan]::Zero)",
                    "-RestartCount", "-MultipleInstances IgnoreNew", "-RepetitionInterval", "-Settings $settings"):
            self.assertIn(bit, ps)

    def test_reinstall_stops_its_own_task_before_the_port_check(self):
        """8 Dec: re-running install.ps1 failed with 'port 8190 is unavailable' because the running Worker held it."""
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        stop = ps.index("Stop-ScheduledTask -TaskName $taskName")
        self.assertLess(stop, ps.index("TcpListener"))
        self.assertIn("$ownTask.Actions", ps[ps.index("$ownTask ="):stop])

    def test_restart_shortcut(self):
        rs = (ROOT / "worker" / "restart.ps1").read_text(encoding="utf-8")
        self.assertIn("Stop-ScheduledTask -TaskName 'Sonomill Worker'", rs)
        self.assertIn("Start-ScheduledTask -TaskName 'Sonomill Worker'", rs)
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("Restart Sonomill Worker.lnk", ps)
        self.assertIn("restart.ps1", ps)

    def test_create_token_writes_worker_token(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "config.json"
            cfg.write_text('{"nav": "%s"}' % d.replace("\\", "\\\\"), encoding="utf-8")
            env = dict(os.environ, SONO_CONFIG=str(cfg))
            r = subprocess.run([sys.executable, str(ROOT / "worker" / "create-token.py")], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            tok = Path(d) / "worker" / "worker.token"
            self.assertTrue(tok.is_file())
            self.assertNotIn(tok.read_text().strip(), r.stdout)


if __name__ == "__main__":
    unittest.main()
