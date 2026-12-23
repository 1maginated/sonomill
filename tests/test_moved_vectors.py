"""22 Dec 2026, cleanup stage 4: the song vectors (embed-*.py) live in sonomill/audio/, and calibrate, flow, the playlist box and
the skew report in sonomill/mixes/. embed-songs, embed-opening and flow keep an
old file, run by a task or imported by an older copy of a script; the other names work through `sonomill script`."""
import importlib
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import TempCase, old_files, start  # noqa: E402

MOVED = {"embed-songs": "sonomill.audio.embed_songs", "embed-opening": "sonomill.audio.embed_opening",
         "embed-compare": "sonomill.audio.embed_compare", "calibrate": "sonomill.mixes.calibrate", "flow": "sonomill.mixes.flow",
         "playlistbox": "sonomill.mixes.playlistbox", "skew-report": "sonomill.mixes.skew_report"}
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None


class MovedVectors(TempCase):
    def run_py(self, *args, cwd=None):      # args: a file, or what follows python
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "SONO_NAV", "SONO_HOME")}
        return subprocess.run([sys.executable, *map(str, args)], cwd=str(cwd or self.tmp), env=env, capture_output=True, text=True,
                              timeout=120)

    def test_the_old_names_only_forward(self):
        from sonomill import moved
        for old, new in MOVED.items():
            self.assertEqual(moved.module_for(old + ".py"), new)
        for old, new in old_files(MOVED).items():
            text = (REPO / (old + ".py")).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("%s", run_name="__main__", alter_sys=True)' % new, text, old)
            self.assertLess(len(text.splitlines()), 16, old)

    @unittest.skipUnless(HAVE_NUMPY, "needs numpy")
    def test_an_older_script_in_another_folder_still_imports_them(self):
        names = [o for o in old_files(MOVED) if "-" not in o]
        (Path(self.tmp) / "old.py").write_text("import importlib, sys\nsys.path.append(%r)\n" % str(REPO) + "".join(
            "import %s as m\nassert m is importlib.import_module(%r), m\n" % (o, MOVED[o]) for o in names) + "print('ok')\n", encoding="utf-8")
        r = self.run_py(Path(self.tmp) / "old.py")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), r.stderr[-1500:])

    @unittest.skipUnless(HAVE_NUMPY, "needs numpy")
    def test_run_by_name_from_any_folder(self):
        for old in ("embed-songs", "embed-opening", "embed-compare", "flow", "playlistbox", "skew-report"):
            r = self.run_py(*start(old + ".py", MOVED[old])[1:], "--help", cwd=None if old_files([old]) else REPO)
            self.assertEqual(r.returncode, 0, (old, r.stderr[-800:]))
            self.assertIn("usage:", r.stdout, old)

    @unittest.skipUnless(HAVE_NUMPY, "needs numpy")
    def test_the_model_python_runs_the_module_from_the_app_folder(self):
        from sonomill import audio
        from sonomill.discovery import engine
        argv = audio.venv_command(sys.executable, engine.EMBED_SONGS, ["--help"])
        self.assertIn("sys.path.append", argv[2], "after the model Python's own packages, never before")
        r = subprocess.run(argv, cwd=str(audio.app_folder()), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("--clips", r.stdout)

    def test_the_app_folder_is_found_through_the_import_path(self):
        for mod in MOVED.values():
            src = (REPO / (mod.replace(".", "/") + ".py")).read_text(encoding="utf-8")
            self.assertNotIn("__file__", src, mod)
            self.assertNotIn("sys.path.insert(0", src, mod)


if __name__ == "__main__":
    unittest.main()
