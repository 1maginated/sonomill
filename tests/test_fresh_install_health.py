"""22 Dec 2026 (onboarding finding 16): Health on a new install warned about Docker that this install doesn't use, and called
the dashboard down when it runs on another port."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "dashboard"), str(ROOT / "dashboard" / "panels")]
import common  # noqa: E402
import feedkit  # noqa: E402
import serverdata as sd  # noqa: E402
import serverhealth as SH  # noqa: E402


class FreshHealth(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="sono-health-"))
        self.addCleanup(shutil.rmtree, self.d, True)
        p = mock.patch.object(common, "DIGEST", self.d)
        p.start()
        self.addCleanup(p.stop)

    def alerts(self, docker):
        answers = {"serverhealth.docker": docker, "serverhealth.svc": [], "serverhealth.feeds": [], "serverhealth.backup": None}
        with mock.patch.object(feedkit, "bg", lambda key, fn, every: answers[key]), \
                mock.patch.object(SH, "stability_alert", return_value=None):
            return [a["key"] for a in SH.feed()["alerts"]]

    def test_docker_that_was_never_used_is_no_alert(self):
        self.assertNotIn("docker-unavailable", self.alerts({"ok": False, "rows": []}))
        self.assertFalse((self.d / "docker-seen.txt").exists())

    def test_docker_that_ran_containers_here_still_is(self):
        self.assertNotIn("docker-unavailable", self.alerts({"ok": True, "rows": [["navidrome", "Up 2 days"]]}))
        self.assertIn("docker-unavailable", self.alerts({"ok": False, "rows": []}))

    def test_no_docker_command_is_never_an_alert(self):
        (self.d / "docker-seen.txt").write_text("x", encoding="utf-8")
        self.assertNotIn("docker-unavailable", self.alerts({"ok": None, "rows": []}))

    def test_the_dashboard_is_checked_on_its_own_port(self):
        with mock.patch.dict(os.environ, {"DASH_PORT": "4640"}):
            self.assertEqual(sd._dashboard_port({}), 4640)
        with mock.patch.dict(os.environ, {"DASH_PORT": ""}):
            self.assertEqual(sd._dashboard_port({"admin_web": {"dashboard_port": 4700}}), 4700)
            self.assertEqual(sd._dashboard_port({}), 4540)


if __name__ == "__main__":
    unittest.main()
