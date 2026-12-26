"""A new admin starts in the setup guide, not on their own empty music pages (24 Dec 2026, roadmap 86).

The owner's Docker test: signing in on the listener page of a new install opened the listener's Home, and the admin had to
find the Admin button before Settings > Get started could help them. Opening /admin/ signed out lost the way back too."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonomill.settings import admin_setup  # noqa: E402
from tests import test_sonoweb as TS  # noqa: E402
from tests.test_two_step import Home  # noqa: E402

APP = ROOT / "sonoweb" / "static" / "app.js"


class Unfinished(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.lib = Path(self._t.name) / "music"
        self.lib.mkdir()
        for p in (mock.patch.object(admin_setup.sonopaths, "LIB", self.lib),
                  mock.patch("sonomill.tags.ownership.folders", return_value={"youtube"})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._t.cleanup)

    def song(self, folder):
        (self.lib / folder).mkdir()
        (self.lib / folder / "a.mp3").write_bytes(b"x")

    def test_until_sonomill_has_added_a_song(self):
        self.assertTrue(admin_setup.unfinished({}))
        self.song("My albums")                       # songs the admin brought don't finish the setup
        self.assertTrue(admin_setup.unfinished({}))
        self.song("youtube")
        self.assertFalse(admin_setup.unfinished({}))

    def test_a_finished_postponed_or_hidden_guide_stays_away(self):
        for k in ("done_at", "later", "hidden"):
            self.assertFalse(admin_setup.unfinished({k: 1}), k)

    def test_what_cannot_be_read_counts_as_no(self):
        with mock.patch.object(admin_setup, "_sono_songs", side_effect=OSError):
            self.assertFalse(admin_setup.unfinished({}))

    def test_no_music_folder(self):
        with mock.patch.object(admin_setup.sonopaths, "LIB", self.lib / "gone"):
            for owner, want in (({}, True), ({"nd_user_id": "PASTE-ID"}, True), ({"nd_user_id": "abc"}, False)):
                with mock.patch("sonomill.core.users.owner", return_value=owner):
                    self.assertEqual(admin_setup.unfinished({}), want, owner)


class SignIn(Home, TS.ServerTest):
    """The server's side: only the answer to a sign-in says it, and only to an admin who can open the Admin tab."""

    def test_setup_first(self):
        srv = sys.modules["sonoweb.server"]
        with mock.patch.object(srv, "setup_unfinished", return_value=True):
            ck, me = self.login("boss")
            self.assertTrue(me["setup_first"])
            self.assertNotIn("setup_first", self.call("GET", "/api/me", cookie=ck)[1])     # a reload stays where it is
            self.assertFalse(self.login("lis")[1]["setup_first"])
            with mock.patch.object(srv.Handler, "_admin_reach_ok", return_value=False):
                self.assertFalse(self.login("boss")[1]["setup_first"])
        with mock.patch.object(srv, "setup_unfinished", return_value=False):
            self.assertFalse(self.login("boss")[1]["setup_first"])

    def test_a_broken_state_never_stops_a_sign_in(self):
        with mock.patch.object(admin_setup, "unfinished", side_effect=RuntimeError):
            self.assertFalse(self.login("boss")[1]["setup_first"])


for _n in [n for n in dir(TS.ServerTest) if n.startswith("test_")]:      # run only this file's own tests, not the parent's again
    setattr(SignIn, _n, None)


class Page(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_where_each_person_lands(self):
        src = APP.read_text(encoding="utf-8")
        fn = src[src.index("function adminFirst("):src.index("function signedIn(")]
        boss, new = {"admin_dashboard": True}, {"admin_dashboard": True, "setup_first": True}
        cases = [(boss, "", "", ""), (new, "", "", "admin/#/settings/setup"), (boss, "?admin", "", "admin/"),
                 (new, "?admin", "#/system/machines", "admin/#/system/machines"), ({"admin_dashboard": False}, "?admin", "", ""),
                 (boss, "?admin", "#//evil.example/<x>", "admin/"), (boss, "?two-step", "", "")]
        out = subprocess.run(["node", "-e", fn + "console.log(JSON.stringify(%s.map(c => adminFirst(c[0], c[1], c[2]))))" % json.dumps(cases)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout), [c[3] for c in cases])

    def test_both_ways_to_sign_in_use_it(self):
        src = APP.read_text(encoding="utf-8")
        self.assertIn("window.SonoTwoStep.ask(r.ticket, signedIn, r.remember_days)", src)
        self.assertIn("signedIn(r);", src)

    def test_install_guide_points_new_admins_at_the_admin_address(self):
        self.assertIn("http://localhost:4541/sonomill/admin/", (ROOT / "INSTALL.md").read_text(encoding="utf-8"))


del Home

if __name__ == "__main__":
    unittest.main()
