r"""More or less like this on a mix (14 Dec 2026, roadmap item 28b): the vote is saved per listener and mix, its songs
become fading "pick" events in the taste layer, and only Sonomill's own mixes take a vote.
    python -m unittest tests.test_mix_feedback -v
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from sonoweb import mixfeedback as F, playlistweb as P  # noqa: E402
import test_mix_tracklist as T  # noqa: E402

USER = dict(T.USER, uid="u7")


class DbBase(T.Base):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"SONO_REQ_DB": str(Path(self.tmp.name) / "requests.db")})
        env.start()
        self.addCleanup(env.stop)
        self.s = {"user": dict(USER)}
        s = mock.patch.object(P, "_sound_data", lambda: True)
        s.start(); self.addCleanup(s.stop)
        m = mock.patch.object(P, "_taste_on", lambda: True)
        m.start()
        self.addCleanup(m.stop)


class Store(DbBase):
    def test_no_database_means_no_vote_and_no_events(self):
        self.assertEqual(F.vote_of(USER, "d1"), "")
        self.assertEqual(F.taste_events("u7"), [])
        self.assertFalse(Path(os.environ["SONO_REQ_DB"]).exists())   # reads never create it

    def test_more_then_less_replaces(self):
        F.record(USER, "d1", "Daily Mix 1", "more", ["s1", "s2", "s2"], now=1000.0)
        self.assertEqual(F.vote_of(USER, "d1"), "more")
        ev = F.taste_events("u7", now=1000.0)
        self.assertEqual(sorted(e[0] for e in ev), ["s1", "s2"])
        self.assertTrue(all(e[2] == F.WEIGHT and e[3] == F.HALF_LIFE_DAYS for e in ev))
        F.record(USER, "d1", "Daily Mix 1", "less", ["s1"], now=2000.0)
        ev = F.taste_events("u7", now=2000.0)
        self.assertEqual([(e[0], e[2]) for e in ev], [("s1", -F.WEIGHT)])

    def test_none_takes_it_back(self):
        F.record(USER, "d1", "Daily Mix 1", "more", ["s1"])
        F.record(USER, "d1", "Daily Mix 1", "none", [])
        self.assertEqual(F.vote_of(USER, "d1"), "")
        self.assertEqual(F.taste_events("u7"), [])

    def test_votes_fade_out(self):
        F.record(USER, "d1", "Daily Mix 1", "more", ["s1"], now=0.0)
        self.assertEqual(F.taste_events("u7", now=F.HALF_LIFE_DAYS * 86400 * 7), [])

    def test_other_listeners_votes_stay_apart(self):
        F.record(USER, "d1", "Daily Mix 1", "more", ["s1"])
        self.assertEqual(F.taste_events("someone-else"), [])

    def test_bad_vote(self):
        with self.assertRaises(ValueError):
            F.record(USER, "d1", "x", "love", ["s1"])


class Endpoint(DbBase):
    def test_more_on_a_daily_mix(self):
        r = P.feedback(self.s, {"playlist": "d1", "vote": "more"}, T.Err)
        self.assertEqual(r["vote"], "more")
        self.assertIn("Daily Mix 1", r["message"])
        self.assertEqual(sorted(e[0] for e in F.taste_events("u7")), ["s1", "s2", "s3"])
        self.assertEqual(P.tracks(self.s, "d1", T.Err)["vote"], "more")

    def test_none(self):
        P.feedback(self.s, {"playlist": "d1", "vote": "less"}, T.Err)
        r = P.feedback(self.s, {"playlist": "d1", "vote": "none"}, T.Err)
        self.assertEqual(r["vote"], "")
        self.assertEqual(F.taste_events("u7"), [])

    def test_own_playlist_refused(self):
        with self.assertRaises(T.Err) as e:
            P.feedback(self.s, {"playlist": "p1", "vote": "more"}, T.Err)
        self.assertEqual(e.exception.code, 400)
        self.assertEqual(P.tracks(self.s, "p1", T.Err)["vote"], "")

    def test_someone_elses_mix_refused(self):
        with self.assertRaises(T.Err) as e:
            P.feedback(self.s, {"playlist": "x9", "vote": "more"}, T.Err)
        self.assertEqual(e.exception.code, 404)

    def test_bad_input(self):
        for body in ({"playlist": "d1", "vote": "love"}, {"playlist": "", "vote": "more"}, {"playlist": "../x", "vote": "less"}):
            with self.assertRaises(T.Err) as e:
                P.feedback(self.s, body, T.Err)
            self.assertEqual(e.exception.code, 400)

    def test_login_without_taste(self):
        self.s = {"user": dict(T.USER)}
        with self.assertRaises(T.Err) as e:
            P.feedback(self.s, {"playlist": "d1", "vote": "more"}, T.Err)
        self.assertEqual(e.exception.code, 400)

    def test_taste_switched_off_says_so(self):
        with mock.patch.object(P, "_taste_on", lambda: False):
            r = P.feedback(self.s, {"playlist": "d1", "vote": "more"}, T.Err)
        self.assertIn("switches on taste learning", r["message"])

    def test_no_sound_data_says_so(self):
        """A new install can't use a vote yet, so it doesn't promise that the next mixes change."""
        with mock.patch.object(P, "_sound_data", lambda: False):
            r = P.feedback(self.s, {"playlist": "d1", "vote": "more"}, T.Err)
            self.assertIn("can't steer your mixes yet", r["message"])
            self.assertNotIn("can't", P.feedback(self.s, {"playlist": "d1", "vote": "none"}, T.Err)["message"])


class TasteGlue(DbBase):
    def test_votes_become_pick_events_for_library_songs(self):
        from sonomill.listening import taste
        F.record(USER, "d1", "Daily Mix 1", "less", ["nd1", "nd2", "nd9"], now=time.time())
        ev = taste.mix_events("u7", time.time(), {"v1": object(), "v2": object()}, {"nd1": "v1", "nd2": "v2", "nd9": "v9"})
        self.assertEqual(sorted(e.track_id for e in ev), ["v1", "v2"])
        self.assertTrue(all(e.kind == "pick" and e.weight == -F.WEIGHT for e in ev))

    def test_glue_never_raises(self):
        from sonomill.listening import taste
        with mock.patch.object(F, "taste_events", side_effect=RuntimeError("boom")):
            self.assertEqual(taste.mix_events("u7", 0.0, {}, {}), [])


if __name__ == "__main__":
    unittest.main()
