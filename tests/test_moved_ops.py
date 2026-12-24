"""11 Dec 2026, cleanup stage 4 (first area, ops): backup, health alerts, the morning check and the run log live in
sonomill/ops/. Their old file names keep working: the scheduler and `sonomill script` look them up in sonomill/moved.py
and run the module instead, so a user's own schedule.json and habits like `sonomill script backup.py status` still work."""
import importlib, importlib.util, json, sys, unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

OPS = {"backup.py": "sonomill.ops.backup", "health_alerts.py": "sonomill.ops.health_alerts",
       "morning-check.py": "sonomill.ops.morning_check", "runlog.py": "sonomill.ops.runlog"}


class MovedOpsTest(unittest.TestCase):
    def test_old_files_only_forward_to_the_module(self):
        # 15 Dec 2026: Windows tasks registered before the move (Sonomill Backup, Morning Check) run the old file by name,
        # so each old file stays as a few lines that run the module. The code itself lives only in sonomill/ops/.
        for old, mod in OPS.items():
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)
            if not (REPO / old).is_file():           # gone since 24 Dec 2026 (tests/test_root_files.py)
                continue
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_file_cannot_be_imported(self):
        # An `import backup` would get the forwarding file, not the code, so it fails loudly instead.
        for old, mod in ((o, m) for o, m in OPS.items() if (REPO / o).is_file()):
            spec = importlib.util.spec_from_file_location("old_" + old[:-3].replace("-", "_"), REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_file_runs_the_module(self):
        import subprocess
        for old, mod in ((o, m) for o, m in OPS.items() if (REPO / o).is_file()):
            out = subprocess.run([sys.executable, str(REPO / old), "--help"], cwd=str(REPO), capture_output=True,
                                 text=True, timeout=60)
            self.assertEqual(out.returncode, 0, (old, out.stderr))
            self.assertIn("usage:", out.stdout, old)

    def test_lookup(self):
        from sonomill import moved
        for old, mod in OPS.items():
            self.assertEqual(moved.module_for(old), mod)
            self.assertEqual(moved.module_for("./" + old), mod)
        self.assertEqual(moved.module_for(".\\backup.py"), "sonomill.ops.backup")
        self.assertIsNone(moved.module_for("sonopaths.py"))
        self.assertIsNone(moved.module_for("/somewhere/else/backup.py"))
        self.assertIsNone(moved.module_for("sonoweb/backup.py"))

    def test_every_moved_module_imports(self):
        for mod in OPS.values():
            importlib.import_module(mod)

    def test_scheduler_runs_the_module(self):
        from sonomill.ops import scheduler
        argv = scheduler.command({"name": "backup", "run": "backup.py", "args": ["run"]})
        self.assertEqual(argv, [sys.executable, "-m", "sonomill.ops.backup", "run"])
        argv = scheduler.command({"name": "paths", "run": "sonopaths.py"})
        self.assertEqual(argv[1], str(scheduler.HERE / "sonopaths.py"))

    def test_scheduler_counts_a_moved_step_as_installed(self):
        from sonomill.ops import scheduler
        with mock.patch.object(scheduler, "HERE", Path("/nonexistent-sonomill-home")):
            self.assertTrue(scheduler.installed({"name": "backup", "run": "backup.py"}))
            self.assertFalse(scheduler.installed({"name": "paths", "run": "sonopaths.py"}))

    def test_every_shipped_step_is_installed(self):
        jobs = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
        from sonomill.ops import scheduler
        for j in jobs:
            for st in j["steps"]:
                self.assertTrue(scheduler.installed(st), "%s step %s" % (j["name"], st["run"]))

    def test_sonomill_script_runs_the_module(self):
        import os, tempfile
        from sonomill import cli
        home = Path(tempfile.mkdtemp(prefix="sono-home-"))
        (home / "scheduler.py").write_text("")
        with mock.patch.dict(os.environ, {}), mock.patch.object(cli.subprocess, "call", return_value=0) as call:
            self.assertEqual(cli.main(["script", "--home", str(home), "backup.py", "status"]), 0)
            argv = call.call_args[0][0]
            self.assertEqual(argv[1:], ["-m", "sonomill.ops.backup", "status"])
            self.assertEqual(call.call_args[1]["cwd"], str(home))
            cli.main(["script", "--home", str(home), "my-own.py", "list"])   # someone's own script runs as it is
            self.assertEqual(call.call_args[0][0][1:], [str(home / "my-own.py"), "list"])

    def test_packaged(self):
        text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"sonomill.ops"', text)

    def test_callers_use_the_package(self):
        # 15 Dec 2026: every Python file, so new code (storage_settings.py, admin_setup.py) can't import a forwarding file.
        skip = {"backup.py", "health_alerts.py", "runlog.py", "morning-check.py"}
        for path in REPO.rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel in skip or rel.startswith((".git/", ".venv/", "venv/", "node_modules/")):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for name in ("runlog", "backup", "health_alerts", "morning_check"):
                self.assertNotRegex(src, r"(?m)^\s*import %s\b|^\s*from %s import|__import__\(.%s.\)" % (name, name, name), rel)
        self.assertNotIn("\\runlog.py", (REPO / "run-digest.ps1").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
