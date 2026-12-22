"""Automations (roadmap 41f, 22 Dec 2026): the admin's "when this happens, do that" rules: what a rule may say, which songs and
job runs fire it, what it does and what happens when that fails, and the page's actions.
    python -m unittest tests.test_automations -v
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _fixtures import TempCase  # noqa: E402
from sonomill.ops import automations as A  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_automations_test", ROOT / "dashboard" / "panels" / "automations.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

NOW = 1_797_000_000.0
PHONK = {"when": {"type": "songs", "genre": "Phonk"}, "then": [{"type": "playlist", "name": "New phonk"}]}
FAIL = {"when": {"type": "job", "outcome": "failed", "job": ""}, "then": [{"type": "alert"}]}


def song(n, title="Song", artist="Artist", album="", genres=("Phonk",)):
    return {"id": "nd%s" % n, "title": title, "artist": artist, "album": album, "albumartist": "", "genres": list(genres)}


class Rules(unittest.TestCase):
    def bad(self, rule):
        return " ".join(A.check(rule)[1])

    def test_a_good_rule_is_cleaned(self):
        r, errors = A.check({"id": "../x", "extra": 1, "when": {"type": "songs", "artist": " A\nB ", "junk": 1, "albums": True},
                             "then": [{"type": "alert", "x": 1}, {"type": "alert"}, {"type": "shell"}]})
        self.assertEqual(errors, [])
        self.assertRegex(r["id"], r"^[a-f0-9]{8}$")
        self.assertEqual((r["on"], r["when"], r["then"]), (True, {"type": "songs", "artist": "A B", "albums": True}, [{"type": "alert"}]))

    def test_what_is_refused(self):
        self.assertIn("waits for", self.bad({"when": {}, "then": [{"type": "alert"}]}))
        self.assertIn("what the rule does", self.bad({"when": {"type": "songs"}, "then": []}))
        self.assertIn("name", self.bad({"when": {"type": "songs"}, "then": [{"type": "playlist"}]}))
        self.assertIn("Only new songs", self.bad({"when": {"type": "job"}, "then": [{"type": "playlist", "name": "x"}]}))
        self.assertIn("Only the library sync", self.bad({"when": {"type": "songs"}, "then": [{"type": "job", "job": "nightly-digest"}]}))
        self.assertIn("start itself", self.bad({"when": {"type": "job", "job": "backup"}, "then": [{"type": "job", "job": "backup"}]}))
        self.assertIn("one job", self.bad({"when": {"type": "job", "outcome": "finished"}, "then": [{"type": "alert"}]}))
        self.assertIn("isn't a rule", self.bad("x"))

    def test_sentences(self):
        self.assertEqual(A.describe(A.check(PHONK)[0]), "When new songs arrive and genre is Phonk, add them to “New phonk”.")
        self.assertEqual(A.describe(A.check(FAIL)[0]), "When any job fails, send a phone alert.")


class Base(TempCase):
    def setUp(self):
        super().setUp()
        self.cfg = Path(self.t("config.json"))
        self.cfg.write_text(json.dumps({"other": 1}), encoding="utf-8")
        for name, value in (("CONFIG", self.cfg), ("STATE", Path(self.t("digest", "automations-state.json")))):
            p = mock.patch.object(A, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.did, self.fail = [], None
        self.songs = {"old": song(0)}

    def do(self, action, item, st, now):
        if self.fail:
            raise self.fail
        self.did.append((action["type"], item["ids"] or item["text"]))
        return "done"

    def check(self, at=0, last=None):
        self.did = []
        A.run(now=NOW + at, songs=self.songs, last=last or {}, do=self.do)
        return self.did

    def add(self, rule):
        r, errors = A.save(rule)
        self.assertEqual(errors, [])
        return r


class Songs(Base):
    def test_saving_keeps_the_rest_of_the_settings(self):
        r = self.add(PHONK)
        d = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual((d["other"], len(d["automations"]["rules"])), (1, 1))
        self.add(dict(r, on=False))
        self.assertEqual([x["on"] for x in A.rules()], [False])
        self.assertEqual(A.save(remove="nope")[1], ["That rule isn't there any more."])
        A.save(remove=r["id"])
        self.assertEqual(A.rules(), [])

    def test_only_songs_that_arrive_later_count_and_only_once(self):
        self.add(PHONK)
        self.assertEqual(self.check(), [])
        self.songs.update(a=song(1), b=song(2, genres=["Pop"]))
        self.assertEqual(self.check(300), [("playlist", ["nd1"])])
        self.assertEqual(self.check(600), [])

    def test_a_song_without_a_genre_waits_for_one(self):
        self.add(PHONK)
        self.check()
        self.songs["a"] = song(1, genres=[])
        self.assertEqual(self.check(300), [])
        self.songs["a"] = song(1)
        self.assertEqual(self.check(7200), [("playlist", ["nd1"])])
        self.songs["b"] = song(2, genres=[])
        self.check(7500)
        self.songs["b"] = song(2)
        self.assertEqual(self.check(7500 + A.GENRE_WAIT_S), [])

    def test_words_and_whole_albums(self):
        self.add({"when": {"type": "songs", "artist": "beyonce"}, "then": [{"type": "alert"}]})
        self.add({"when": {"type": "songs", "albums": True}, "then": [{"type": "playlist", "name": "Albums"}]})
        self.check()
        self.songs.update({"n%d" % i: song(i, artist="Beyoncé", album="Whole") for i in range(1, 5)}, s=song(9, album="Single"))
        got = dict(self.check(300))
        self.assertEqual(got["playlist"], ["nd1", "nd2", "nd3", "nd4"])
        self.assertTrue(got["alert"])

    def test_an_empty_library_answer_changes_nothing(self):
        self.add(PHONK)
        self.check()
        keep, self.songs = self.songs, {}
        self.assertEqual(self.check(300), [])
        self.songs = keep
        self.assertEqual(self.check(600), [])

    def test_a_rule_switched_on_again_doesnt_fire_for_what_came_meanwhile(self):
        r = self.add(PHONK)
        self.check()
        self.add(dict(r, on=False))
        self.assertFalse(A.idle())
        self.check(300)
        self.assertTrue(A.idle())
        self.songs["a"] = song(1)
        self.add(dict(r, on=True))
        self.assertEqual(self.check(600), [])

    def test_a_failed_action_is_tried_again_for_a_day(self):
        self.add(PHONK)
        self.check()
        self.songs["a"] = song(1)
        self.fail = OSError("Navidrome is down")
        self.check(300)
        self.check(600)
        log = A.status()["log"]
        self.assertEqual((len(log), log[0]["ok"]), (1, False), "told once, not every five minutes")
        self.fail = None
        self.assertEqual(self.check(900), [("playlist", ["nd1"])])
        self.songs["b"] = song(2)
        self.fail = A.NotNow("no sign-in")
        self.check(1200)
        self.check(1200 + A.RETRY_S)
        self.assertEqual(A.status()["log"][0]["text"], "Given up after a day: no sign-in")
        self.assertEqual(A.status()["waiting"], 0)


class Jobs(Base):
    def last(self, t, ok, name="backup"):
        return {name: {"name": name, "t": t, "ok": ok, "error": None if ok else "disk full"}}

    def test_the_first_failure_after_a_good_run(self):
        self.add(FAIL)
        self.assertEqual(self.check(0, self.last("1", False)), [], "what happened before the rule isn't news")
        self.assertEqual(self.check(1, self.last("2", True)), [])
        did = self.check(2, self.last("3", False))
        self.assertEqual(len(did), 1)
        self.assertIn("failed: disk full", did[0][1])
        self.assertEqual(self.check(3, self.last("4", False)), [], "a job that keeps failing alerts once")

    def test_after_a_job_finishes(self):
        self.add({"when": {"type": "job", "job": "library-sync", "outcome": "finished"}, "then": [{"type": "job", "job": "backup"}]})
        self.check(0, self.last("1", True, "library-sync"))
        self.assertEqual(self.check(1, self.last("2", False, "library-sync")), [])
        self.assertEqual([a for a, _ in self.check(2, self.last("3", True, "library-sync"))], ["job"])

    def test_a_rule_starts_a_job_once_an_hour(self):
        st, item = {}, {"rule": "r", "ids": [], "text": ""}
        with mock.patch.object(A, "start_job") as start:
            for t in (0, 60, A.JOB_GAP_S + 1):
                A._do({"type": "job", "job": "backup"}, item, st, NOW + t)
        self.assertEqual(start.call_count, 2)

    def test_no_scheduler_no_start(self):
        with mock.patch.object(A, "builtin_scheduler", return_value=False), self.assertRaises(A.NotNow):
            A.start_job("backup")


class FakeND:
    def __init__(self, lists):
        self.lists, self.calls = lists, []

    def playlists(self):
        return [{"id": k, "name": v["name"], "owner": v.get("owner", "me")} for k, v in self.lists.items()]

    def songs(self, pid):
        return list(self.lists[pid]["songs"])

    def call(self, ep, **kw):
        self.calls.append((ep, kw))
        return {"playlist": {"id": "new"}} if ep == "createPlaylist" else {}


class Playlist(unittest.TestCase):
    def setUp(self):
        import users
        for name, value in (("nd_user_id", "u-me"), ("nd_user_name", "me")):
            p = mock.patch.object(users, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.api = mock.Mock()
        self.api.playlist.return_value = {"ownerId": "u-me"}

    def test_adds_only_what_is_missing(self):
        nd = FakeND({"p": {"name": "Mine", "songs": ["a"]}, "q": {"name": "Mine", "owner": "other", "songs": []}})
        self.assertEqual(A.add_to_playlist("Mine", ["a", "b"], nd, self.api), 1)
        self.assertEqual(nd.calls, [("updatePlaylist", {"playlistId": "p", "songIdToAdd": ["b"]})])

    def test_makes_it_and_hands_it_over(self):
        nd = FakeND({})
        self.api.playlist.return_value = {"ownerId": "service"}
        self.assertEqual(A.add_to_playlist("Mine", [str(i) for i in range(60)], nd, self.api), 60)
        self.assertEqual([c[0] for c in nd.calls], ["createPlaylist", "updatePlaylist"])
        self.api.set_owner.assert_called_once_with("new", "u-me", public=False)

    def test_smart_and_synced_lists_are_left_alone(self):
        nd = FakeND({"p": {"name": "Mine", "songs": []}})
        for info in ({"rules": {"all": []}}, {"path": "x.m3u", "sync": True}):
            self.api.playlist.return_value = info
            with self.assertRaises(A.NotNow):
                A.add_to_playlist("Mine", ["a"], nd, self.api)
        self.assertEqual(nd.calls, [])


class Alert(unittest.TestCase):
    def test_text_names_a_few_songs(self):
        self.assertEqual(A._songs_text([song(1, "One")]), "1 new song: Artist - One")
        self.assertTrue(A._songs_text([song(i) for i in range(8)]).endswith("and 3 more"))

    def test_no_address(self):
        from sonomill.ops import health_alerts
        with mock.patch.object(health_alerts, "targets", return_value={}), self.assertRaises(A.NotNow):
            A.send_alert("x", "ok")


class _Confirm(Exception):
    pass


class Ctx:
    def __init__(self):
        self.logged = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, msg):
        self.logged.append(msg)


class Page(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(A, "choices", return_value={"genres": [], "playlists": [], "jobs": [], "start": []})
        p.start()
        self.addCleanup(p.stop)

    def test_save_switch_remove(self):
        ctx = Ctx()
        with self.assertRaises(_Confirm) as c:
            P.act("save", {"rule": PHONK}, ctx)
        self.assertIn("add them to “New phonk”", str(c.exception))
        self.assertEqual(A.rules(), [])
        code, d = P.act("save", {"rule": PHONK, "confirmed": True}, ctx)
        self.assertEqual((code, len(d["data"]["rules"])), (200, 1))
        rid = d["data"]["rules"][0]["id"]
        self.assertEqual(P.act("switch", {"id": rid, "on": False}, ctx)[1]["data"]["rules"][0]["on"], False)
        self.assertEqual(P.act("switch", {"id": rid, "on": "x"}, ctx)[0], 400)
        with self.assertRaises(_Confirm):
            P.act("remove", {"id": rid}, ctx)
        self.assertEqual(P.act("remove", {"id": rid, "confirmed": True}, ctx)[1]["data"]["rules"], [])
        self.assertEqual(P.act("remove", {"id": rid}, ctx)[0], 404)
        self.assertEqual(P.act("save", {"rule": {}}, ctx)[0], 400)
        self.assertEqual(P.act("nope", {}, ctx)[0], 400)
        self.assertEqual(len(ctx.logged), 3)

    def test_a_rule_that_fails_shows_as_an_alert(self):
        self.add(PHONK)
        self.check()
        self.songs["a"] = song(1)
        self.fail = A.NotNow("no sign-in")
        self.check(300)
        d = P.get()
        self.assertEqual(d["status"], "warn")
        self.assertIn("no sign-in", d["alerts"][0]["text"])


if __name__ == "__main__":
    unittest.main()
