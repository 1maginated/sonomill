"""Versions linked to their originals (11 Dec 2026, the owner's tier proposal part 3): songid.version_links, families,
one_per_family and carry_likes, and their use in the daily mixes, Radio, recommendations and the taste layer.
    python -m unittest tests.test_version_links -v
"""
import importlib.util
import os
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonomill.tags import songid  # noqa: E402


def lib_of(rows):
    """rows: (stem, title, artist[, plays]) -> songid.Library."""
    return songid.Library([("id-" + r[0], r[1], r[2], r[0], r[3] if len(r) > 3 else 0, i, 200.0) for i, r in enumerate(rows)])


ROWS = [("orig1", "Do I Wanna Know?", "Arctic Monkeys", 12),
        ("slow1", "Do I Wanna Know? (Slowed + Reverb)", "Arctic Monkeys", 3),
        ("chan1", "Do I Wanna Know? (Slowed)", "Night Vibes", 0),        # uploader channel only (links by title, 11 Dec)
        ("ultra1", "Arctic Monkeys - Do I Wanna Know (ultra slowed)", "slowmo", 0),
        ("sped1", "Do I Wanna Know? (Sped Up)", "Arctic Monkeys", 1),
        ("remix1", "Do I Wanna Know? (Remix)", "Arctic Monkeys", 0),
        ("slowremix", "Do I Wanna Know? (Remix) [Slowed]", "Arctic Monkeys", 0),
        ("orig2", "Blackhole", "Some Artist", 4),
        ("night2", "Nightcore - Lonely Road", "NightcoreReality", 0),      # original not in the library
        ("bass3", "Lost Soul (Bass Boosted)", "Kid", 2),
        ("slowbass3", "Lost Soul (Bass Boosted + Slowed)", "Kid", 0)]


class VersionLinks(unittest.TestCase):
    def setUp(self):
        self.lib = lib_of(ROWS)
        self.links = songid.version_links(self.lib)

    def test_tempo_versions_link_to_the_plain_original(self):
        self.assertEqual(self.links["slow1"], "orig1")
        self.assertEqual(self.links["ultra1"], "orig1")
        self.assertEqual(self.links["sped1"], "orig1")

    def test_a_slowed_remix_links_to_the_remix(self):
        self.assertEqual(self.links["slowremix"], "remix1")

    def test_effects_may_stay_on_the_original(self):
        self.assertEqual(self.links["slowbass3"], "bass3")

    def test_a_version_under_an_uploader_channel_links_by_title(self):
        # 'Night Vibes' only ever uploads tempo versions, so it is a channel, not an artist: the title alone links it.
        self.assertEqual(self.links["chan1"], "orig1")

    def test_no_original_in_the_library_means_no_link(self):
        self.assertNotIn("night2", self.links)
        self.assertNotIn("orig1", self.links)
        self.assertNotIn("remix1", self.links)

    def test_families_join_linked_versions(self):
        fam = songid.families(self.lib, self.links)
        members = set(fam["slow1"][2])
        self.assertTrue({"orig1", "slow1", "ultra1", "sped1", "remix1", "slowremix"} <= members)
        self.assertEqual(fam["slow1"], fam["orig1"])
        self.assertEqual(fam["orig1"][1], 16)                    # plays of the whole family
        self.assertNotIn("orig2", fam)                           # a song alone has no family entry
        self.assertNotIn("night2", fam)


def lib_dur(rows):
    """rows: (stem, title, artist, seconds) -> songid.Library."""
    return songid.Library([("id-" + r[0], r[1], r[2], r[0], 0, i, r[3]) for i, r in enumerate(rows)])


class UploaderChannelLinks(unittest.TestCase):
    """A slowed, sped-up or nightcore copy whose only artist is the uploader's channel (11 Dec 2026)."""

    def test_channel_links_when_one_original_has_that_title(self):
        lib = lib_dur([("o", "Lost Soul", "Kid", 180), ("v", "Lost Soul (Slowed + Reverb)", "slowedwave", 220)])
        self.assertEqual(songid.version_links(lib), {"v": "o"})

    def test_two_originals_with_that_title_by_different_artists_do_not_link(self):
        lib = lib_dur([("y", "Monster", "YOASOBI", 200), ("f", "monster.", "fwsatoru", 150),
                       ("v", "Monster (Slowed)", "slowedwave", 240)])
        self.assertNotIn("v", songid.version_links(lib))

    def test_same_song_twice_still_links_to_one_of_them(self):
        lib = lib_dur([("a", "Lost Soul", "Kid", 180), ("b", "Lost Soul", "Kid", 181),
                       ("v", "Lost Soul (Slowed)", "slowedwave", 220)])
        self.assertIn(songid.version_links(lib)["v"], {"a", "b"})

    def test_an_artist_with_plain_songs_is_not_a_channel(self):
        lib = lib_dur([("o", "Lost Soul", "Kid", 180), ("p", "Other Song", "Band", 200),
                       ("v", "Lost Soul (Slowed)", "Band", 220)])
        self.assertNotIn("v", songid.version_links(lib))

    def test_title_words_must_match_exactly(self):
        lib = lib_dur([("o", "Lost Soul", "Kid", 180), ("v", "Lost Soul Tonight (Slowed)", "slowedwave", 220)])
        self.assertNotIn("v", songid.version_links(lib))

    def test_lengths_that_contradict_the_tempo_word_do_not_link(self):
        slow_but_shorter = lib_dur([("o", "Lost Soul", "Kid", 180), ("v", "Lost Soul (Slowed)", "slowedwave", 120)])
        self.assertNotIn("v", songid.version_links(slow_but_shorter))
        sped_but_longer = lib_dur([("o", "Lost Soul", "Kid", 180), ("v", "Lost Soul (Sped Up)", "spedwave", 240)])
        self.assertNotIn("v", songid.version_links(sped_but_longer))
        sped = lib_dur([("o", "Lost Soul", "Kid", 180), ("v", "Lost Soul (Sped Up)", "spedwave", 150)])
        self.assertEqual(songid.version_links(sped), {"v": "o"})


class OnePerFamily(unittest.TestCase):
    def test_first_member_wins_and_order_stays(self):
        fam = songid.families(lib_of(ROWS))
        items = ["FULL PLAYLIST V2/slow1.mp3", "FULL PLAYLIST V2/orig2.mp3", "FULL PLAYLIST V2/orig1.mp3",
                 "FULL PLAYLIST V2/sped1.mp3", "FULL PLAYLIST V2/night2.mp3", "other.mp3"]
        self.assertEqual(songid.one_per_family(items, fam),
                         ["FULL PLAYLIST V2/slow1.mp3", "FULL PLAYLIST V2/orig2.mp3", "FULL PLAYLIST V2/night2.mp3", "other.mp3"])

    def test_key_function_and_empty_map(self):
        rows = [{"id": "a"}, {"id": "b"}]
        self.assertEqual(songid.one_per_family(rows, {}, key=lambda r: r["id"]), rows)
        fam = {"a": (("x",), 1, ["a", "b"]), "b": (("x",), 1, ["a", "b"])}
        self.assertEqual(songid.one_per_family(rows, fam, key=lambda r: r["id"]), [{"id": "a"}])


class CarryLikes(unittest.TestCase):
    links = {"slow1": "orig1", "sped1": "orig1", "night2": "orig2"}

    def test_a_liked_version_counts_for_its_original(self):
        self.assertEqual(songid.carry_likes({"slow1": 100.0}, self.links), {"slow1": 100.0, "orig1": 100.0})
        self.assertEqual(songid.carry_likes({"slow1", "x"}, self.links), {"slow1", "orig1", "x"})

    def test_an_original_keeps_its_own_star(self):
        self.assertEqual(songid.carry_likes({"slow1": 100.0, "orig1": 5.0}, self.links)["orig1"], 5.0)

    def test_a_liked_original_does_not_like_its_versions(self):
        self.assertEqual(songid.carry_likes({"orig1": 5.0}, self.links), {"orig1": 5.0})


class DailyMixesOnePerSong(unittest.TestCase):
    """daily-mixes.py pick_tracks: one version of a song per mix."""

    def load(self):
        try:
            import mutagen  # noqa: F401
        except ImportError:
            self.skipTest("mutagen not installed")
        spec = importlib.util.spec_from_file_location("daily_mixes_for_links", ROOT / "sonomill" / "mixes" / "daily.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_pick_tracks_keeps_one_version_per_family(self):
        dm = self.load()
        fam = {s: (("f",), 0, ["a", "b", "c"]) for s in ("a", "b", "c")}
        pool = ["FULL PLAYLIST V2/%s.mp3" % s for s in ("a", "b", "c", "d", "e", "f")]
        state = {"mixes": {}, "history": {}}
        tracks, _t, new = dm.pick_tracks("Daily - Test", pool, 6, 3, date(2026, 12, 11), state, False, "Daily - Test",
                                         families=fam)
        self.assertTrue(new)
        stems = [Path(t).stem for t in tracks]
        self.assertEqual(len([s for s in stems if s in "abc"]), 1)
        self.assertEqual(sorted(s for s in stems if s not in "abc"), ["d", "e", "f"])

    def test_no_family_data_is_the_old_draw(self):
        dm = self.load()
        pool = ["FULL PLAYLIST V2/%s.mp3" % s for s in "abcdef"]
        a = dm.pick_tracks("Daily - Test", pool, 6, 3, date(2026, 12, 11), {"mixes": {}, "history": {}}, False, "T",
                           families={})[0]
        self.assertEqual(sorted(a), sorted(pool))


class TasteLikes(unittest.TestCase):
    def test_gather_events_gets_a_like_for_the_original(self):
        from sonomill.listening import taste
        stars = songid.carry_likes({"slow1": 1000.0}, {"slow1": "orig1"})
        ev, counts = taste.gather_events([], [], [], [], [], stars, set(), 2000.0)
        likes = sorted(e.track_id if hasattr(e, "track_id") else e[0] for e in ev if getattr(e, "kind", None) == "like")
        self.assertEqual(likes, ["orig1", "slow1"])


if __name__ == "__main__":
    unittest.main()
