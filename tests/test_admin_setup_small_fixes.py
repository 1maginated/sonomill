"""Roadmap 44d (15 Dec 2026): small first-run confusions the fresh-install simulation showed (docs/designs/admin-onboarding.md,
snags 3 and 6).

1. The starter users.json had a disabled "Friend" listener with a placeholder Navidrome id.
2. Server health's third ring was "D: drive", which only the original Windows server has; elsewhere it was empty.
3. Before Navidrome's first start, panels said "SQLite backup failed after 3 attempts; refusing an unsafe sidecar copy".
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.core import ndread  # noqa: E402
from sonomill.core import users  # noqa: E402


class StarterUsers(unittest.TestCase):
    def test_only_the_owner(self):
        raw = json.loads((ROOT / "users.example.json").read_text(encoding="utf-8"))
        self.assertEqual([u["uid"] for u in raw["users"]], ["u1"])
        self.assertNotIn("Friend", json.dumps(raw))

    def test_it_loads_without_problems(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "users.json"
            shutil.copy(ROOT / "users.example.json", f)
            with mock.patch.object(users, "CONFIG", f):
                self.assertIsNone(users.load_error())
                self.assertEqual([u["uid"] for u in users._records()], ["u1"])


class MusicDiskRing(unittest.TestCase):
    def test_music_disk_on_any_os(self):
        import serverdata as sd
        with tempfile.TemporaryDirectory() as d:
            got = sd.music_disk(Path(d) / "library" / "not-made-yet")
        self.assertIsNotNone(got)
        self.assertGreater(got["total"], 0)
        self.assertIn("free", got)

    def test_ring_uses_it_and_says_music_disk(self):
        import serverhealth as sh
        data = {"cpu": 10.0, "ram_total_kb": 1000, "ram_free_kb": 500, "uptime_str": "1 day", "containers": [],
                "docker_ok": None, "services": [], "disks": [],
                "music_disk": {"path": "/music", "total": 1000, "used": 250, "free": 750}}
        with mock.patch.object(sh, "_gather", return_value=data):
            res = sh.get()
        rings = next(b for b in res["blocks"] if b["type"] == "ring")["items"]
        self.assertEqual(rings[2]["label"], "Music disk")
        self.assertEqual(rings[2]["value"], 25.0)
        self.assertNotIn("D: drive", json.dumps(res))

    def test_windows_d_drive_still_works_without_it(self):
        import serverhealth as sh
        data = {"cpu": None, "ram_total_kb": None, "ram_free_kb": None, "uptime_str": None, "containers": [],
                "docker_ok": None, "services": [], "music_disk": None,
                "disks": [{"drive": "D:\\", "total": 100, "used": 40, "free": 60}]}
        with mock.patch.object(sh, "_gather", return_value=data):
            rings = next(b for b in sh.get()["blocks"] if b["type"] == "ring")["items"]
        self.assertEqual(rings[2]["value"], 40.0)


class NoNavidromeDatabaseYet(unittest.TestCase):
    def test_plain_message(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(ndread, "CACHE_DIR", Path(d) / "cache"):
                with self.assertRaises(ndread.NoDatabase) as e:
                    ndread.snapshot_path(max_age=0, src=Path(d) / "navidrome.db")
        msg = str(e.exception)
        self.assertIn("hasn't made its database yet", msg)
        self.assertNotIn("sidecar", msg)
        self.assertIsInstance(e.exception, RuntimeError)        # callers that catch RuntimeError still do


if __name__ == "__main__":
    unittest.main()
