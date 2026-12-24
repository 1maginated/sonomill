"""22 Dec 2026, cleanup stage 4 (thirteenth area): sync.py, sources.py, extsources.py and prune-removed.py live in sonomill/fetch/.
The old names keep working: sync.ps1, playlist.ps1, task-wrapper.ps1 and run-digest.ps1 run them by path, and the original server's
own copies of daily-mixes.py and prune-removed.py import sources by name from its music folder."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import TempCase  # noqa: E402

MOVED = {"sync": "sync", "sources": "sources", "extsources": "extsources", "prune-removed": "prune_removed"}


class MovedFetch(TempCase):
    def run_py(self, *args, cwd=None, **more):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "SONO_NAV", "SONO_HOME")}
        return subprocess.run([sys.executable, *map(str, args)], cwd=str(cwd or self.tmp), env=dict(env, **more), capture_output=True,
                              text=True, timeout=120)

    def test_the_old_names_only_forward(self):
        from sonomill import moved
        for old, new in MOVED.items():
            self.assertEqual(moved.module_for(old + ".py"), "sonomill.fetch." + new)
            if old != "sources":                     # the others are leaving the app folder (tests/test_root_files.py)
                continue
            text = (REPO / (old + ".py")).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("sonomill.fetch.%s", run_name="__main__", alter_sys=True)' % new, text, old)
            self.assertLess(len(text.splitlines()), 35, old)

    def test_an_older_script_in_another_folder_still_imports_them(self):
        (Path(self.tmp) / "old.py").write_text("import importlib, sys\nsys.path.append(%r)\n" % str(REPO) + "".join(
            "import %s as m\nassert m is importlib.import_module('sonomill.fetch.%s'), m\n" % (o, n) for o, n in MOVED.items() if o == "sources")
            + "from sources import refs, stale_sources, owner_sync_roles\nprint('ok')\n", encoding="utf-8")
        r = self.run_py(Path(self.tmp) / "old.py")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), r.stderr[-1500:])

    def test_sync_ps1_reads_the_owners_roles_by_path(self):
        cfg = Path(self.t("config.json"))
        cfg.write_text(json.dumps({"music_dir": self.tmp}), encoding="utf-8")
        r = self.run_py(REPO / "sources.py", "owner-roles", SONO_CONFIG=str(cfg))
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertTrue(r.stdout.strip().splitlines()[-1].startswith("roles:"), r.stdout)

    def test_run_by_name_from_any_folder(self):
        for old in ("sources",):
            r = self.run_py(REPO / (old + ".py"), "--help")
            self.assertEqual((r.returncode, "usage:" in r.stdout), (0, True), (old, r.stderr[-800:]))

    def test_prune_removed_works_from_the_music_folder(self):
        music = Path(self.t("music"))
        music.mkdir()
        shutil.copy(REPO / "contrib" / "windows" / "old-name.py", music / "prune-removed.py")
        (music / "sonomill-home.txt").write_text(str(REPO) + "\n", encoding="utf-8")
        r = self.run_py(music / "prune-removed.py", "--help")
        self.assertEqual((r.returncode, "--apply" in r.stdout), (0, True), r.stderr[-800:])

    def test_the_app_folder_is_found_through_the_import_path(self):
        for new in MOVED.values():
            src = (REPO / "sonomill" / "fetch" / (new + ".py")).read_text(encoding="utf-8")
            self.assertNotIn("__file__", src, new)
            self.assertNotIn("sys.path.insert(0", src, new)

    def test_packaged(self):
        self.assertIn('"sonomill.fetch"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
