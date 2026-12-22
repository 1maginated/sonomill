"""20 Dec 2026, cleanup stage 4 (tenth area, the Worker, server side): the Worker switch, client, rules, settings, LM Link
use, unloading, pairing, window calls and version check live in sonomill/worker/. The nine scripts keep their old file
names as forwarders (install.ps1's closing hint runs worker_settings.py by name), and the scheduler and `sonomill script`
run the module instead. The Worker computer's own files stay in worker/ and never import these modules."""
import importlib, importlib.util, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import old_files  # noqa: E402

SCRIPTS = {"laptop_ctl.py": "sonomill.worker.client", "laptop_llm.py": "sonomill.worker.llm",
           "laptop_switch.py": "sonomill.worker.switch", "worker_free.py": "sonomill.worker.free",
           "worker_pairing.py": "sonomill.worker.pairing", "worker_rules.py": "sonomill.worker.rules",
           "worker_self.py": "sonomill.worker.window", "worker_settings.py": "sonomill.worker.settings",
           "worker_version.py": "sonomill.worker.version"}


class MovedWorkerTest(unittest.TestCase):
    def test_old_scripts_only_forward_to_the_module(self):
        for old, mod in old_files(SCRIPTS).items():
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_script_cannot_be_imported(self):
        for old in old_files(SCRIPTS):
            spec = importlib.util.spec_from_file_location("old_" + old[:-3], REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_install_hint_still_runs_from_the_app_folder(self):
        # worker/install.ps1 ends with "python worker_settings.py set profile=..."; --help proves the forwarder runs it
        out = subprocess.run([sys.executable, str(REPO / "worker_settings.py"), "--help"], cwd=str(REPO / "tests"),
                             capture_output=True, text=True, timeout=120)
        self.assertNotIn("Traceback", out.stderr, out.stderr[-800:])
        self.assertIn("worker_settings.py", (REPO / "worker" / "install.ps1").read_text(encoding="utf-8"))

    def test_lookup(self):
        from sonomill import moved
        for old, mod in SCRIPTS.items():
            self.assertEqual(moved.module_for(old), mod)

    def test_every_moved_module_imports(self):
        for mod in SCRIPTS.values():
            importlib.import_module(mod)

    def test_no_module_finds_its_folder_by_file(self):
        for p in (REPO / "sonomill" / "worker").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("__file__", src, p.name)
            self.assertNotIn("sys.path.insert(0", src, p.name)
            self.assertFalse(src.startswith("\ufeff"), p.name)

    def test_data_files_stay_in_the_app_folder(self):
        import sonomill.worker as W
        from sonomill.worker import settings, version
        self.assertTrue((W.app_folder() / "sonopaths.py").is_file())
        self.assertEqual(settings.HERE, W.app_folder())
        self.assertEqual(version.HERE, W.app_folder())
        self.assertTrue((version.HERE / "worker" / "worker-agent.py").is_file())

    def test_worker_computer_files_import_nothing_moved(self):
        for p in (REPO / "worker").glob("*.py*"):
            src = p.read_text(encoding="utf-8")
            for old in SCRIPTS:
                self.assertNotIn("import " + old[:-3], src, p.name)

    def test_no_code_imports_the_old_names(self):
        for p in list(REPO.rglob("*.py")):
            if ".git" in p.parts or p.name in SCRIPTS or p.parent.name == "worker" and p.parent.parent == REPO:
                continue
            src = p.read_text(encoding="utf-8", errors="replace")
            for old in SCRIPTS:
                name = old[:-3]
                self.assertNotRegex(src, r"(?m)^\s*import %s\b|^\s*from %s import" % (name, name), str(p))

    def test_packaged(self):
        self.assertIn('"sonomill.worker"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
