"""Time zone setting (10 Dec 2026, idea from navidrome-stat): days and hours are counted in config "timezone", not a fixed UTC-4.

Covered: an IANA name is used; empty or unknown falls back to this computer's zone; SONO_TZ wins; the scripts that counted
days in UTC-4 now read sonopaths.TZ; Admin > Settings > Server saves, clears and refuses the setting, keeping the other keys
and a backup; the card shows on the Server tab and in All settings.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

import sonopaths  # noqa: E402
from panels import server_config  # noqa: E402

try:
    from zoneinfo import ZoneInfo
    ZoneInfo("Europe/London")
    HAVE_ZONES = True
except Exception:                     # Windows without tzdata
    HAVE_ZONES = False


class Ctx:
    is_local = True
    proxied = False

    def need_confirm(self, body, message):
        return None

    def log(self, message):
        return None


class TimeZoneTest(unittest.TestCase):
    @unittest.skipUnless(HAVE_ZONES, "no zone database")
    def test_named_zone(self):
        tz = sonopaths.time_zone("America/Port_of_Spain")
        self.assertEqual(datetime(2026, 12, 10, 12, tzinfo=timezone.utc).astimezone(tz).hour, 8)

    def test_empty_or_unknown_is_this_computers_zone(self):
        here = datetime.now().astimezone().utcoffset()
        for name in ("", "  ", "Not/AZone"):
            self.assertEqual(datetime.now(sonopaths.time_zone(name)).utcoffset(), here, name)

    @unittest.skipUnless(HAVE_ZONES, "no zone database")
    def test_env_wins(self):
        with mock.patch.dict(os.environ, {"SONO_TZ": "Asia/Tokyo"}), mock.patch.dict(sonopaths.CFG, {"timezone": "Europe/London"}):
            self.assertEqual(str(sonopaths.time_zone()), "Asia/Tokyo")

    def test_no_fixed_utc_minus_4_left(self):
        for f in ("sonomill/listening/digest.py", "sonomill/discovery/engine.py", "sonomill/listening/ytlistens.py"):
            src = (ROOT / f).read_text(encoding="utf-8")
            self.assertNotIn("hours=-4", src, f)
            self.assertIn("_sp.TZ", src, f)


class AdminSettingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.json"
        self.path.write_text(json.dumps({"music": "C:/Music"}), encoding="utf-8")
        p = mock.patch.object(sonopaths, "CONFIG_FILE", self.path)
        p.start()
        self.addCleanup(p.stop)

    def _cfg(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    @unittest.skipUnless(HAVE_ZONES, "no zone database")
    def test_save_and_clear(self):
        code, r = server_config.act("timezone", {"timezone": "Europe/London"}, Ctx())
        self.assertEqual(code, 200, r)
        self.assertEqual(self._cfg(), {"music": "C:/Music", "timezone": "Europe/London"})
        self.assertEqual(r["timezone"]["saved"], "Europe/London")
        self.assertTrue(list(Path(self.tmp.name).glob("config.json.bak-server-config-*")))
        code, r = server_config.act("timezone", {"timezone": ""}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(self._cfg(), {"music": "C:/Music"})

    def test_bad_names_are_refused(self):
        for bad in ("../../etc", "Not/AZone" if HAVE_ZONES else "a b", 5, "x" * 200):
            code, _ = server_config.act("timezone", {"timezone": bad}, Ctx())
            self.assertEqual(code, 400, bad)
        self.assertEqual(self._cfg(), {"music": "C:/Music"})

    def test_remote_viewer_cannot_change_it(self):
        ctx = Ctx()
        ctx.is_local = False
        code, _ = server_config.act("timezone", {"timezone": ""}, ctx)
        self.assertEqual(code, 403)

    def test_get_reports_the_zone(self):
        tz = server_config.get()["data"]["timezone"]
        self.assertEqual(tz["saved"], "")
        self.assertRegex(tz["own_offset"], r"^[+-]\d{4}$")

    def test_card_is_on_the_server_tab_and_indexed(self):
        js = (ROOT / "dashboard/static/app/js/pages/serverconfig.js").read_text(encoding="utf-8")
        self.assertIn("/api/action/server_config/timezone", js)
        from sonomill.settings import catalogue
        self.assertIn(("Time zone", "settings", "server"), [(e["name"], e["page"], e["tab"]) for e in catalogue.entries()])


if __name__ == "__main__":
    unittest.main()
