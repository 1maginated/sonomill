"""14 Dec 2026 (owner's decision, roadmap items 35 and 42): the owner's MyAnimeList and Google Takeout hookups are removed.

They may come back later as opt-in connectors any listener can turn on (item 42); until then nothing reads them.
    python -m unittest tests.test_taste_connectors_gone -v
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
from tests.repofiles import present  # noqa: E402  (live installs: only tracked files count)


def read(name):
    return (ROOT / name).read_text(encoding="utf-8-sig")


class TasteConnectorsGone(unittest.TestCase):
    def test_features_no_longer_offered(self):
        from sonomill.core import users
        self.assertNotIn("anime", users.FEATURES)
        self.assertNotIn("takeout", users.FEATURES)
        self.assertNotIn("yt-takeout-candidates.tsv", users.PER_USER_STATE)
        listeners = read("dashboard/panels/listeners.py")
        self.assertNotIn('"anime"', listeners)
        self.assertNotIn('"takeout"', listeners)

    def test_old_feature_keys_in_users_json_are_ignored(self):
        from sonomill.core import users
        rec = users._normalise({"uid": "u2", "features": {"anime": True, "takeout": True, "mixes": True}}, False)
        self.assertNotIn("anime", rec["features"])
        self.assertNotIn("takeout", rec["features"])
        self.assertTrue(rec["features"]["mixes"])

    def test_recommend_has_no_mal_bonus(self):
        s = read("sonomill/discovery/recommend.py")
        self.assertNotIn("anime_signals", s)
        self.assertNotIn("anime_bonus", s)
        self.assertNotIn("ANIME_", s)

    def test_curator_has_no_anime_list(self):
        s = read("sonomill/discovery/curator.py")
        self.assertNotIn("gen_anime", s)
        self.assertIsNone(re.search(r'"anime"\s*:', s))

    def test_discovery_has_no_takeout_fallback(self):
        self.assertFalse(present(ROOT / "takeout_candidates.py"))
        s = read("sonomill/discovery/engine.py")
        self.assertNotIn("TAKEOUT_TSV", s)
        self.assertNotIn('"takeout"', s)

    def test_nightly_digest_no_longer_runs_the_anime_steps(self):
        s = read("run-digest.ps1")
        for step in ("anime-import", "anime-themes", "manga-import"):
            self.assertNotIn(step, s)
        self.assertIn("foreach ($x in @($c4,", s)

    def test_roadmap_keeps_the_door_open(self):
        s = read("docs/ROADMAP.md")
        self.assertIn("42. Taste connectors, opt-in", s)


if __name__ == "__main__":
    unittest.main()
