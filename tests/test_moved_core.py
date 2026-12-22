"""22 Dec 2026, cleanup stage 4, fourteenth area: the parts every other part reads (durable, config_lock, dbsnap, safepath,
songkey, sonokeys, users, ndread) moved to sonomill/core/. The original server's music folder holds older copies of a few scripts, and
people have scripts of their own, so dbsnap, ndread, songkey, sonokeys and users must still work: imported, imported from, and run by
path. The other three had no such caller and lost their files (22 Dec 2026, test_root_files.py)."""
import importlib
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _fixtures import TempCase, old_files  # noqa: E402

MOVED = ("config_lock", "dbsnap", "durable", "ndread", "safepath", "songkey", "sonokeys", "users")


class MovedCore(TempCase):
    def run_py(self, *args, **more):
        env = {k: v for k, v in os.environ.items() if not k.startswith("SONO_") and k != "PYTHONPATH"}
        return subprocess.run([sys.executable, *map(str, args)], cwd=str(self.tmp), env=dict(env, **more), capture_output=True,
                              text=True, timeout=120)

    def ok(self, code, **more):
        r = self.run_py("-c", "import sys; sys.path.append(%r)\n%s\nprint('ok')" % (str(REPO), code), **more)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), (code, r.stderr[-800:]))

    def test_the_old_names_only_forward(self):
        from sonomill import moved
        for old in MOVED:
            self.assertEqual(moved.module_for(old + ".py"), "sonomill.core." + old)
        for old in old_files(MOVED):
            text = (REPO / (old + ".py")).read_text(encoding="utf-8")
            self.assertIn('runpy.run_module("sonomill.core.%s", run_name="__main__", alter_sys=True)' % old, text, old)

    def test_the_old_name_hands_over_the_module(self):
        for old in old_files(MOVED):
            self.ok("import importlib, %s as m\nassert m is importlib.import_module('sonomill.core.%s')" % (old, old))

    def test_the_ways_older_scripts_import_them(self):
        self.ok("from users import multiuser\nimport ndread")
        self.ok("import songkey\nassert songkey.of('x/abcdefghijk.mp3') == 'abcdefghijk'")
        # the old and the new name share one module, so a lock or a cache is never kept twice
        self.ok("import songkey as a\nfrom sonomill.core import songkey as b\na.RECHECK = 7\nassert b.RECHECK == 7")

    def test_run_by_path_from_any_folder(self):
        r = self.run_py(REPO / "songkey.py", "Artist/abcdefghijk.mp3")
        self.assertEqual((r.returncode, r.stdout.split("\t")[0]), (0, "abcdefghijk"), r.stderr[-800:])

    def test_the_keys_stay_where_they_were(self):
        self.ok("from pathlib import Path\nfrom sonomill.core import sonokeys as k\nassert k.store_file() == Path(%r), k.store_file()" %
                str(REPO / "dashboard" / "keys.secrets.json"))
        cfg = Path(self.tmp) / "conf" / "config.json"
        cfg.parent.mkdir()
        (cfg.parent / "keys.secrets.json").write_text(json.dumps({}), encoding="utf-8")
        self.ok("from pathlib import Path\nfrom sonomill.core import sonokeys as k\nassert k.store_file() == Path(%r)" %
                str(cfg.parent / "keys.secrets.json"), SONO_CONFIG=str(cfg))

    def test_the_listeners_file_stays_where_it_was(self):
        self.ok("from pathlib import Path\nimport users\nassert (users.HERE, users.CONFIG.name) == (Path(%r), 'users.json')" % str(REPO))
        r = self.run_py(REPO / "users.py")
        self.assertEqual((r.returncode, str(REPO / "users.json") in r.stdout), (0, True), r.stderr[-800:])

    def test_the_wrappers_still_get_their_list_of_listeners(self):
        # run-digest.ps1, run-discovery.ps1 and task-wrapper.ps1, and older copies of them, run `users.py others <feature>`
        reg = Path(self.tmp) / "users.json"
        reg.write_text(json.dumps({"multiuser": True, "users": [
            {"uid": "u1", "role": "owner", "display": "A"},
            {"uid": "u2", "role": "user", "display": "B", "nd_user_id": "nd-2", "features": {"mixes": True, "digest": False}}]}), encoding="utf-8")
        got = {f: self.run_py(REPO / "users.py", "others", f, SONO_USERS=str(reg)).stdout.split() for f in ("mixes", "digest")}
        self.assertEqual(got, {"mixes": ["u2"], "digest": []})

    def test_core_needs_no_other_area_to_load(self):
        for f in (REPO / "sonomill" / "core").glob("*.py"):
            top = re.findall(r"(?m)^(?:from|import) (sonomill\.[\w.]+)", f.read_text(encoding="utf-8"))
            self.assertEqual([m for m in top if not m.startswith("sonomill.core")], [], f.name)

    def test_the_package_ships_the_area(self):
        self.assertIn('"sonomill.core"', (REPO / "pyproject.toml").read_text(encoding="utf-8"))

    def test_no_module_imports_an_old_name(self):
        names = "|".join(MOVED)
        pat = re.compile(r"(?m)^\s*(?:try: )?(?:from (?:%s) import|import (?:[\w ]+, *)*(?:%s)\b)|__import__\(.(?:%s).\)" % ((names,) * 3))
        tracked = subprocess.run(["git", "ls-files", "*.py"], cwd=str(REPO), capture_output=True, text=True).stdout.split()
        bad = [f for f in tracked if (REPO / f).is_file() and f != "tests/test_moved_core.py"
               and pat.search((REPO / f).read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    importlib.invalidate_caches()
    unittest.main()
