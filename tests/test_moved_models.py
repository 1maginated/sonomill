"""19 Dec 2026, cleanup stage 4 (ninth area, AI and models): the local model list and check, the model presets, the
extras' model downloads, model-compare, and LM Studio's load and unload helpers live in sonomill/models/. The seven scripts
keep their old file names as forwarders (run-discovery.ps1, schedule.json or a habit may run them by their full path), and
the scheduler and `sonomill script` run the module instead."""
import importlib, importlib.util, json, re, subprocess, sys, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import old_files  # noqa: E402

SCRIPTS = {"models.py": "sonomill.models.extras", "model_presets.py": "sonomill.models.presets",
           "localmodels.py": "sonomill.models.local", "model-compare.py": "sonomill.models.compare",
           "lmgate.py": "sonomill.models.lmgate", "lmroom.py": "sonomill.models.lmroom", "lmwake.py": "sonomill.models.lmwake"}
NAMES = ["models", "model_presets", "localmodels", "lmgate", "lmroom", "lmwake"]


class MovedModelsTest(unittest.TestCase):
    def test_old_scripts_only_forward_to_the_module(self):
        for old, mod in old_files(SCRIPTS).items():
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_script_cannot_be_imported(self):
        for old in old_files(SCRIPTS):
            spec = importlib.util.spec_from_file_location("old_" + old[:-3].replace("-", "_"), REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_script_runs_the_module_from_any_folder(self):
        # run-discovery.ps1 runs lmroom.py by its full path; schedule.default.json runs models.py and lmroom.py by name
        for old, args in (("models.py", ["list"]), ("lmroom.py", ["--help"])):
            out = subprocess.run([sys.executable, str(REPO / old)] + args, cwd=str(REPO / "tests"), capture_output=True,
                                 text=True, timeout=120)
            self.assertEqual(out.returncode, 0, (old, out.stderr[-800:]))
            self.assertTrue(out.stdout.strip(), old)

    def test_module_runs_from_the_app_folder(self):
        out = subprocess.run([sys.executable, "-m", "sonomill.models.presets", "--help"], cwd=str(REPO),
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-800:])

    def test_lookup(self):
        from sonomill import moved
        for old, mod in SCRIPTS.items():
            self.assertEqual(moved.module_for(old), mod)
            self.assertEqual(moved.module_for("./" + old), mod)

    def test_every_moved_module_imports(self):
        for mod in SCRIPTS.values():
            importlib.import_module(mod)

    def test_no_module_puts_its_own_folder_on_the_import_path(self):
        for p in (REPO / "sonomill" / "models").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn("sys.path.insert(0", src, p.name)
            self.assertNotIn("__file__", src, p.name)
            self.assertFalse(src.startswith("\ufeff"), p.name)

    def test_app_folder_and_data_stay_put(self):
        import sonomill.models as M
        self.assertTrue((M.app_folder() / "sonopaths.py").is_file())
        for name in ("presets", "compare"):
            src = (REPO / "sonomill" / "models" / (name + ".py")).read_text(encoding="utf-8")
            self.assertIn("HERE = sonomill.models.app_folder()", src, name)
        from sonomill.models import local
        self.assertIn("sonomill/discovery/curator.py", local.LIVE_FILES)
        rows = local.scan(M.app_folder())
        self.assertTrue(all((M.app_folder() / r["file"]).is_file() for r in rows))

    def test_schedule_steps_resolve(self):
        rows = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))
        names = {s.get("run") for job in rows.get("jobs", []) for s in job.get("steps", [])}
        from sonomill import moved
        for old in ("lmroom.py", "models.py"):
            self.assertIn(old, names)
            self.assertEqual(moved.module_for(old), SCRIPTS[old])

    def test_packaged(self):
        self.assertIn('"sonomill.models"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_callers_use_the_package(self):
        for path in REPO.rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel in SCRIPTS or rel.startswith((".git/", ".venv/", "venv/", "node_modules/", "taste_layer/")):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for name in NAMES:
                self.assertNotRegex(src, r"(?m)^\s*import (\w+, *)*%s\b(?!\.)|^\s*from %s import|__import__\(.%s.\)" % (name, name, name), rel)
            for old in SCRIPTS:       # loading the forwarder as a module raises ImportError
                self.assertNotRegex(src, r"(spec_from_file_location|load_script|load_rooted)\([^)\n]*\W%s[\"']" % re.escape(old), rel)


if __name__ == "__main__":
    unittest.main()
