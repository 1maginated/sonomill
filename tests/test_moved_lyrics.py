"""15 Dec 2026, cleanup stage 4 (second area, lyrics): the lyrics scripts and their helpers live in sonomill/lyrics/. The six
scripts keep their old file names as forwarders (a schedule.json, run-digest.ps1, task-wrapper.ps1 or a habit may run them),
and the scheduler and `sonomill script` run the module instead. The four helpers (lyrics_asr, lyrics_marks, lyrics_settings,
lyrics_signal) were only ever imported, so their old files are gone."""
import importlib, importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import old_files, start  # noqa: E402

SCRIPTS = {"lyrics-align.py": "sonomill.lyrics.align", "lyrics-embed.py": "sonomill.lyrics.embed",
           "lyrics-eval.py": "sonomill.lyrics.evaluate", "lyrics-second.py": "sonomill.lyrics.second",
           "lyrics-sync.py": "sonomill.lyrics.sync", "lyrics-transcribe.py": "sonomill.lyrics.transcribe"}
HELPERS = {"lyrics_asr": "sonomill.lyrics.asr", "lyrics_marks": "sonomill.lyrics.marks",
           "lyrics_settings": "sonomill.lyrics.settings", "lyrics_signal": "sonomill.lyrics.similarity"}


class MovedLyricsTest(unittest.TestCase):
    def test_old_scripts_only_forward_to_the_module(self):
        for old, mod in old_files(SCRIPTS).items():
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)
            text = (REPO / old).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % mod, text, old)
            self.assertLess(len(text.splitlines()), 15, old)

    def test_old_script_cannot_be_imported(self):
        for old in old_files(SCRIPTS):
            spec = importlib.util.spec_from_file_location("old_" + old[:-3].replace("-", "_"), REPO / old)
            with self.assertRaises(ImportError, msg=old):
                spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_old_script_runs_the_module(self):
        for old in SCRIPTS:
            out = subprocess.run(start(old, SCRIPTS[old]) + ["--help"], cwd=str(REPO), capture_output=True,
                                 text=True, timeout=120)
            self.assertEqual(out.returncode, 0, (old, out.stderr))
            self.assertIn("usage:", out.stdout, old)

    def test_old_helper_files_are_gone(self):
        for old, mod in HELPERS.items():
            self.assertFalse((REPO / (old + ".py")).exists(), old)
            self.assertTrue((REPO / (mod.replace(".", "/") + ".py")).exists(), mod)

    def test_lookup(self):
        from sonomill import moved
        for old, mod in SCRIPTS.items():
            self.assertEqual(moved.module_for(old), mod)
            self.assertEqual(moved.module_for("./" + old), mod)
        self.assertIsNone(moved.module_for("lyrics_marks.py"))      # a helper, never a step

    def test_every_moved_module_imports(self):
        for mod in list(SCRIPTS.values()) + list(HELPERS.values()):
            importlib.import_module(mod)

    def test_no_module_puts_its_own_folder_on_the_import_path(self):
        # The old scripts put their own folder first on sys.path. From sonomill/lyrics/ that would let similarity.py or
        # settings.py shadow anything else of that name, so the package adds only the app folder (sonomill/lyrics/__init__.py).
        for p in (REPO / "sonomill" / "lyrics").glob("*.py"):
            self.assertNotIn("os.path.dirname(os.path.abspath(__file__))", p.read_text(encoding="utf-8"), p.name)

    def test_scheduler_runs_the_module(self):
        from sonomill.ops import scheduler
        argv = scheduler.command({"name": "lyrics", "run": "lyrics-sync.py", "args": ["--limit", "25"]})
        self.assertEqual(argv, [sys.executable, "-m", "sonomill.lyrics.sync", "--limit", "25"])

    def test_every_shipped_lyrics_step_is_installed(self):
        from sonomill.ops import scheduler
        jobs = json.loads((REPO / "schedule.default.json").read_text(encoding="utf-8"))["jobs"]
        runs = [st["run"] for j in jobs for st in j["steps"] if st["run"].startswith("lyrics")]
        self.assertGreaterEqual(len(runs), 5)
        for r in runs:
            self.assertIn(r, SCRIPTS)
            self.assertTrue(scheduler.installed({"name": r, "run": r}), r)

    def test_packaged(self):
        self.assertIn('"sonomill.lyrics"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_callers_use_the_package(self):
        skip = set(SCRIPTS)
        for path in REPO.rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel in skip or rel.startswith((".git/", ".venv/", "venv/", "node_modules/")):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for name in HELPERS:
                self.assertNotRegex(src, r"(?m)^\s*import %s\b|^\s*from %s import|__import__\(.%s.\)" % (name, name, name), rel)

    def test_transcribe_reruns_itself_in_the_lyrics_venv_as_a_module(self):
        # The lyrics venv has its own packages. The rerun starts it in another folder here, to show the module and sonopaths
        # are still found: the folder that holds the sonomill package is added at the end of the venv's import path.
        from sonomill.lyrics import transcribe as T
        argv = T.venv_command(sys.executable, ["--help"])
        self.assertEqual(argv[:2], [sys.executable, "-c"])
        self.assertIn("sonomill.lyrics.transcribe", argv[2])
        self.assertIn("sys.path.append(", argv[2])
        self.assertEqual(argv[-1], "--help")
        env = T.venv_env()
        self.assertEqual(env["SONO_LYRICS_IN_VENV"], "1")
        env = {k: v for k, v in env.items() if k not in ("PYTHONPATH", "SONO_HOME")}
        with tempfile.TemporaryDirectory() as d:
            out = subprocess.run(argv, cwd=d, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("usage:", out.stdout)


if __name__ == "__main__":
    unittest.main()
