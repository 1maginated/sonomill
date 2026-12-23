"""22 Dec 2026, cleanup stage 4 (eleventh area): adding and checking listeners, the scripts' Navidrome login, Navidrome's admin
interface, each listener's own library and the shared collections live in sonomill/accounts/. The six scripts keep their old
file names as forwarders (task-wrapper.ps1, schedule.json, the guides and the dashboard run them by name)."""
import importlib, importlib.util, json, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import old_files  # noqa: E402

SCRIPTS = {"users-admin.py": "admin", "set-nd-login.py": "set_login", "nd_admin.py": "navidrome", "ndlogin.py": "login",
           "listener_library.py": "library", "shared_collections.py": "shared"}


class MovedAccounts(unittest.TestCase):
    def test_old_scripts_only_forward(self):
        for old, m in old_files(SCRIPTS).items():
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("sonomill.accounts.%s", run_name="__main__", alter_sys=True)' % m, text, old)
            self.assertLess(len(text.splitlines()), 16, old)
            spec = importlib.util.spec_from_file_location("old_" + m, REPO / old)
            if old == "shared_collections.py":      # the original server's own copy of daily-mixes.py imports it by this name
                self.assertIn('sys.modules[__name__] = importlib.import_module("sonomill.accounts.shared")', text)
                continue
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_scripts_run_the_module_from_any_folder(self):
        for old in ("nd_admin.py", "listener_library.py", "shared_collections.py"):
            out = subprocess.run([sys.executable, str(REPO / old), "--help"], cwd=str(REPO / "tests"), capture_output=True, text=True, timeout=120)
            self.assertEqual(out.returncode, 0, (old, out.stderr[-800:]))
            self.assertIn("usage:", out.stdout, old)

    def test_the_ones_without_a_file_run_as_modules(self):
        for m in ("admin", "set_login"):
            out = subprocess.run([sys.executable, "-m", "sonomill.accounts." + m, "--help"], cwd=str(REPO), capture_output=True, text=True, timeout=120)
            self.assertEqual((out.returncode, "usage:" in out.stdout), (0, True), (m, out.stderr[-800:]))

    def test_lookup_and_import(self):
        from sonomill import moved
        for old, m in SCRIPTS.items():
            self.assertEqual(moved.module_for(old), "sonomill.accounts." + m)
            importlib.import_module("sonomill.accounts." + m)

    def test_the_app_folder_and_the_key_files_stay_put(self):
        import sonomill.accounts as A
        from sonomill.accounts import navidrome
        self.assertEqual(A.app_folder(), REPO)
        self.assertEqual(navidrome.HERE, REPO)
        for p in (REPO / "sonomill" / "accounts").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("__file__", src, p.name)
            self.assertNotIn("sys.path.insert(0", src, p.name)

    def test_the_schedule_still_finds_them(self):
        rows = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))
        names = {s.get("run") for job in rows.get("jobs", []) for s in job.get("steps", [])}
        self.assertLessEqual({"nd_admin.py", "listener_library.py"}, names)

    def test_packaged(self):
        self.assertIn('"sonomill.accounts"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
