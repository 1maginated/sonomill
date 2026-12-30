"""Listener page > You (roadmap 86, 24 Dec 2026): the cards come in the order people need them, and clearing the starting
picks, which can't be undone, asks first and stands away from Sign out."""
import re
import unittest
from pathlib import Path

ST = Path(__file__).resolve().parents[1] / "sonoweb" / "static"


class You(unittest.TestCase):
    def setUp(self):
        self.home = (ST / "home.js").read_text(encoding="utf-8")
        self.app = (ST / "app.js").read_text(encoding="utf-8")
        self.html = (ST / "index.html").read_text(encoding="utf-8")

    def test_the_groups_in_order(self):
        """30 Dec 2026 (roadmap 79): numbers first, then the settings in groups; the source playlists moved to Library."""
        page = self.home[self.home.index("function youPage("):self.home.index("function homePage(")]
        order = [page.index(k) for k in ('"listening"', "detailCards(", "tasteCard(", '"picks"', "prefsCard(", '"elsewhere"', "listensCard", '"look"', '"signin"', "pwCard", '"apps"', "appsSlot")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("sourcesCard(", page)
        self.assertIn('q("#you-picks .yg").append(picks)', self.home)        # the starting picks stand with what else steers the mixes

    def test_starting_picks_have_their_own_card(self):
        head = self.html[self.html.index('class="youhead'):self.html.index('id="youBody"')]
        self.assertIn('id="logout"', head)
        self.assertNotIn('id="reset"', head)
        self.assertNotIn('id="redo"', head)
        card = self.html[self.html.index('id="startPicks"'):]
        self.assertIn('id="redo"', card)
        self.assertIn('id="reset"', card)
        self.assertRegex(self.html, r'id="startPicks" hidden')
        self.assertIn('$("#startPicks").hidden = !ME.user.listener', self.app)

    def test_clearing_asks_before_it_calls_the_server(self):
        act = self.app[self.app.index('$("#reset").onclick'):]
        act = act[:act.index("\n};")]
        self.assertLess(re.search(r"window\.confirm\(", act).start(), act.index("/api/onboarding/reset"))


if __name__ == "__main__":
    unittest.main()
