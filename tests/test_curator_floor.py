r"""curator.py: the minimum slate follows the playlist limit, and two generators survive songs missing from the song list.

Item 36c (14 Dec 2026). Curated playlists failed every night from 30 Nov with "only 1 lists qualified":
  - the owner's playlist limit (playlist_cap 30, minus fixed and adopted lists) left room for one brain list, and main()
    refused fewer than three for the owner, so the slate was never saved;
  - gen_session and gen_late looked up C["songs"][sid]["bpm"] for every neighbour of the sound index, and a song that is in
    the sound index but not in the curator's song list (removed from Navidrome, not yet re-embedded) raised KeyError, so
    "Locked in" and "After dark" were never made.
Nothing real is read: the curator's context C is filled by hand and mixlist.stems is patched.
    python -m unittest tests.test_curator_floor -v
"""
import os, sys, time, unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.discovery import curator  # noqa: E402

NOW = 1_765_700_000.0   # a fixed time; the hours below are taken in curator.TZ


def _vec(i, n):
    v = np.zeros(n)
    v[0] = 1.0
    v[1 + i % (n - 1)] = 0.05 * (1 + i % 7)
    return v / np.linalg.norm(v)


def fill_context(extra_ids=("ghost1", "ghost2", "ghost3")):
    """30 known songs with plays in two long late-night sessions, plus sound-index ids the song list doesn't have."""
    known = ["s%02d" % i for i in range(30)]
    ids = known + list(extra_ids)
    dim = 12
    matrix = np.array([_vec(i, dim) for i in range(len(ids))])
    songs = {s: {"title": "Song %s" % s, "artist": "Artist %d" % (i % 10), "bpm": 100 + i} for i, s in enumerate(known)}
    rows = {s: {"id": s, "title": songs[s]["title"], "artist": songs[s]["artist"], "score": 1.0 - i / 100.0,
                "skip_penalty": 0.0, "plays": 1} for i, s in enumerate(known)}
    for g in extra_ids:   # scored by recommend (it reads the sound index too) but unknown to the curator's song list
        rows[g] = {"id": g, "title": "Ghost", "artist": "Ghost", "score": 0.99, "skip_penalty": 0.0, "plays": 0}
    plays = []
    from datetime import datetime, timedelta
    # two sessions of 12 plays each, 2 and 3 days ago, starting at 23:00 local time, 3 minutes apart
    for day in (2, 3):
        start = datetime.fromtimestamp(NOW, curator.TZ).replace(hour=23, minute=0, second=0, microsecond=0) - timedelta(days=day)
        for k in range(12):
            plays.append((start.timestamp() + k * 180, known[(day * 12 + k) % 30]))
    plays.sort()
    curator.C.clear()
    curator.C.update(now=NOW, songs=songs, plays=plays, rows=rows, ids=ids, index={s: i for i, s in enumerate(ids)},
                     matrix=matrix)
    return known


class MissingSongs(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch("sonomill.mixes.video_mixes.stems", return_value=set())
        self.p.start()
        self.known = fill_context()

    def tearDown(self):
        self.p.stop()
        curator.C.clear()

    def test_session_list_is_made_when_the_sound_index_has_unknown_songs(self):
        out = curator.gen_session()
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["type"], "session")
        self.assertTrue(out[0]["songs"])

    def test_late_list_is_made_when_the_sound_index_has_unknown_songs(self):
        out = curator.gen_late()
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["type"], "late")
        self.assertTrue(out[0]["songs"])

    def test_an_unknown_song_counts_as_a_song_with_no_bpm(self):
        self.assertEqual(curator.bpm("ghost1"), 0)
        self.assertEqual(curator.bpm("s05"), 105)

    def test_song_label_falls_back_when_a_song_is_unknown(self):
        curator.C["rows"]["ghost1"] = {"id": "ghost1", "title": "", "artist": ""}
        self.assertEqual(curator.song_label("ghost1"), ("ghost1", ""))


class Floor(unittest.TestCase):
    def test_owner_floor_is_three_when_there_is_room(self):
        self.assertEqual(curator.min_lists(True, 10), 3)
        self.assertEqual(curator.min_lists(True, 3), 3)

    def test_owner_floor_follows_a_smaller_limit(self):
        self.assertEqual(curator.min_lists(True, 1), 1)
        self.assertEqual(curator.min_lists(True, 2), 2)

    def test_floor_never_drops_below_one(self):
        self.assertEqual(curator.min_lists(True, 0), 1)

    def test_listeners_floor_is_one(self):
        self.assertEqual(curator.min_lists(False, 10), 1)

    def test_message_names_the_limit(self):
        msg = curator.too_few_message(1, 3, {"cap": 30, "fixed": 25, "adopted": 2, "brain_slots": 3}, 3)
        self.assertIn("only 1 list qualified", msg)
        self.assertIn("3 needed", msg)
        self.assertIn("playlist limit 30", msg)
        self.assertIn("room for 3", msg)
        self.assertIn("previous slate was kept", msg)


class MainFloor(unittest.TestCase):
    """main() saves a one-list slate when the limit only has room for one (the failure from 30 Nov to 14 Dec)."""

    def _run(self, n_lists, limit, slots):
        doc = {"slate": [{"name": "L%d" % i, "slot": "staple"} for i in range(n_lists)], "errors": [],
               "naming": {"notes": []}, "vetoes": [], "slots": slots}

        def fake_build(**_k):
            curator.C["limit"] = limit
            return doc
        with mock.patch.object(sys, "argv", ["curator.py", "--no-llm"]), \
             mock.patch.object(curator, "build", side_effect=fake_build), \
             mock.patch.object(curator, "save") as save, \
             mock.patch.object(curator.brainreg, "load", return_value={"freeze": False}), \
             mock.patch.object(curator.brainreg, "after_build", return_value=[]), \
             mock.patch.object(curator._users, "current", return_value=curator._users.OWNER_UID), \
             mock.patch("builtins.print"):
            try:
                curator.main()
            except SystemExit as e:
                return save, str(e)
            return save, None

    def tearDown(self):
        curator.C.clear()

    def test_one_list_is_saved_when_the_limit_has_room_for_one(self):
        save, err = self._run(1, 1, {"cap": 30, "fixed": 27, "adopted": 2, "brain_slots": 1})
        self.assertIsNone(err)
        save.assert_called_once()

    def test_too_few_lists_still_keep_the_old_slate_and_say_why(self):
        save, err = self._run(1, 5, {"cap": 30, "fixed": 23, "adopted": 2, "brain_slots": 5})
        save.assert_not_called()
        self.assertIn("only 1 list qualified", err)
        self.assertIn("playlist limit 30", err)


if __name__ == "__main__":
    unittest.main()
