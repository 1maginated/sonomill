r"""22 Dec 2026, from the fresh-install test: Last login showed 19:33 while the clock said 11:33 PM. Navidrome stores a time with
its offset, and the page read every time as UTC."""
import importlib.util
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.core import ndread  # noqa: E402
from sonomill.listening import taste  # noqa: E402

WHEN = 1797996780          # 2026-12-23 03:33:00 UTC
SAME = ("2026-12-22T23:33:00-04:00", "2026-12-22 23:33:00.123456789-04:00", "2026-12-22 23:33:00 -0400 AST", "2026-12-23T03:33:00Z",
        "2026-12-23 03:33:00.9+00:00", "2026-12-23 03:33:00")


class Times(unittest.TestCase):
    def test_every_way_navidrome_writes_a_time(self):
        for s in SAME:
            self.assertEqual(ndread.nd_time(s), WHEN, s)
            self.assertEqual(taste._parse_time(s), WHEN, s)
        for s in (None, "", "never", "2026-13-40 99:00:00"):
            self.assertIsNone(ndread.nd_time(s), s)

    @unittest.skipUnless(hasattr(time, "tzset"), "needs a settable time zone")
    def test_the_listeners_page_shows_the_clock_on_the_wall(self):
        spec = importlib.util.spec_from_file_location("panel_listeners_times", ROOT / "dashboard" / "panels" / "listeners.py")
        P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(P)
        old = os.environ.get("TZ")
        try:
            os.environ["TZ"] = "America/Port_of_Spain"
            time.tzset()
            for s in SAME:
                self.assertEqual(P._local(s), "2026-12-22 23:33", s)
            self.assertEqual((P._local(None), P._local("sometime in the autumn")), ("", "sometime in the "))
        finally:
            os.environ.pop("TZ") if old is None else os.environ.update(TZ=old)
            time.tzset()


if __name__ == "__main__":
    unittest.main()
