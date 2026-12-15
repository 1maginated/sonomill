"""14 Dec 2026 (owner's decision, roadmap item 35): the original server's own leftovers are removed, not switched off.

The Immich restart in boot-check.ps1, the classic page's POST /api/laptop and /api/brain/* routes, Project > Map with
project_state.py, and the owner's own scheduled jobs (Project Watch, C to E Sync, Doc Maintenance).
    python -m unittest tests.test_owner_leftovers_gone -v
"""
import re
import unittest
from pathlib import Path

from tests.repofiles import files, present  # noqa: E402  (live installs: only tracked files count)

ROOT = Path(__file__).resolve().parent.parent
DASH = ROOT / "dashboard"


def read(p):
    return p.read_text(encoding="utf-8-sig")


class OwnerLeftoversGone(unittest.TestCase):
    def test_boot_check_no_longer_heals_immich(self):
        s = read(ROOT / "boot-check.ps1")
        self.assertNotIn("immich_server", s)
        self.assertNotIn("immich_2283", s)
        self.assertNotIn("$immich", s)
        self.assertIn("$navUp = Heal 'navidrome'", s)          # the Navidrome heal stays

    def test_classic_only_routes_are_gone(self):
        s = read(DASH / "server.py")
        self.assertNotIn('route == "/api/laptop"', s)
        self.assertNotIn('route.startswith("/api/brain/")', s)
        self.assertNotIn("import laptop_switch", s)
        self.assertNotIn("import brainreg", s)

    def test_project_map_and_project_state_are_gone(self):
        self.assertFalse(present(ROOT / "project_state.py"))
        self.assertFalse(present(DASH / "panels" / "overview.py"))
        pages = read(DASH / "static" / "app" / "js" / "pages.js")
        self.assertNotIn("{ id: 'map'", pages)
        self.assertNotIn("#/project/map", pages)
        self.assertIn("map: ['project', 'lab']", pages)        # old Map links open the Lab
        proj = read(DASH / "static" / "app" / "js" / "pages" / "project.js")
        self.assertNotIn("function map(", proj)
        self.assertNotIn("project-watch", read(DASH / "logs.json"))
        self.assertNotIn('"overview"', read(DASH / "folders.json"))
        for f in files(ROOT, "*.py") + files(DASH / "panels", "*.py"):
            self.assertIsNone(re.search(r"^\s*(import|from)\s+project_state\b", read(f), re.M), f.name)

    def test_owner_jobs_are_not_listed(self):
        tasks = read(DASH / "panels" / "tasks.py")
        for name in ("Project Watch", "C to E Sync", "Doc Maintenance"):
            self.assertNotIn('"%s"' % name, tasks)
        self.assertNotIn("doc-maint", read(ROOT / "sonomill" / "ops" / "morning_check.py"))
        self.assertNotIn("project-watch.py", read(ROOT / "localmodels.py"))


if __name__ == "__main__":
    unittest.main()
