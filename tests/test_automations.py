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
        self.did.append((action["type"], item["keys"] if action["type"] == "tag" else item["ids"] or item["text"]))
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

    def test_a_song_that_arrives_as_music_gets_its_real_genre_later(self):
        self.add(PHONK)
        pop = self.add({"when": {"type": "songs", "genre": "Pop"}, "then": [{"type": "alert"}]})
        self.check()
        self.songs["a"] = song(1, genres=["Music"])           # what yt-dlp puts in every YouTube song
        self.assertEqual(self.check(300), [])
        self.songs["a"] = song(1)
        self.assertEqual(self.check(7200), [("playlist", ["nd1"])])
        self.songs["a"] = song(1, genres=["Phonk", "Trap"])
        self.assertEqual(self.check(7500), [], "each rule takes a song once")
        self.songs["a"] = song(1, genres=["Phonk", "Pop"])
        self.assertEqual([a for a, _ in self.check(7800)], ["alert"])
        self.assertEqual(A._state()["waiting"]["a"]["done"][-1], pop["id"])

    def test_waiting_songs_noted_by_the_first_version(self):
        self.add(PHONK)
        self.check()
        st = A._state()
        st["songs"], st["waiting"] = ["a", "old"], {"a": NOW}
        A._write_state(st)
        self.songs["a"] = song(1)
        self.assertEqual(self.check(300), [("playlist", ["nd1"])])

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


TAG = {"when": {"type": "songs", "artist": "Artist"}, "then": [{"type": "tag", "name": "study"}]}


class Tags(Base):
    """Step 2: an activity tag as the action, through activity_tags.tag_songs, with a way back."""
    def setUp(self):
        super().setUp()
        from sonomill.tags import activity_tags
        self.cfg.write_text(json.dumps({"activity_tags": [{"name": "Study"}, {"name": "Gym"}]}), encoding="utf-8")
        self.calls, self.answer = [], {"changed": 1, "alone": 0}

        def tag_songs(name, keys, on=True, cfg=None):
            if isinstance(self.answer, Exception):
                raise self.answer
            self.calls.append((name, list(keys), on))
            return self.answer
        p = mock.patch.object(activity_tags, "tag_songs", side_effect=tag_songs)
        p.start()
        self.addCleanup(p.stop)

    def go(self, at=0):
        A.run(now=NOW + at, songs=self.songs, last={})
        return A.status()["log"]

    def test_the_rule(self):
        r, errors = A.check(TAG)
        self.assertEqual(errors, [])
        self.assertEqual(A.describe(r), "When new songs arrive and artist has “Artist”, tag them “study”.")
        self.assertEqual(A.tag_gone(r), "")
        self.assertIn("no activity tag “Run”", A.tag_gone(dict(r, then=[{"type": "tag", "name": "Run"}])))
        self.assertIn("Gym", A.tag_gone(dict(r, then=[{"type": "tag", "name": "Gym"}])), "the genre tagger still manages it")
        self.assertIn("Pick an activity tag", A.check(dict(TAG, then=[{"type": "tag"}]))[1][0])
        self.assertIn("Only new songs", A.check({"when": {"type": "job"}, "then": [{"type": "tag", "name": "x"}]})[1][0])

    def test_new_songs_are_tagged_and_it_can_be_taken_back(self):
        r = self.add(TAG)
        self.go()
        self.songs["a"] = song(1)
        self.assertEqual(self.go(300)[0]["text"], "1 song tagged “study”")
        self.assertEqual(self.calls, [("study", ["a"], True)], "by song key, not Navidrome's id")
        self.assertEqual(A.untag(r["id"]), (1, "study"))
        self.assertEqual(self.calls[-1], ("study", ["a"], False))
        self.assertIn("taken off", A.status()["log"][0]["text"])
        self.assertIsNone(A.untag(r["id"]), "only once")

    def test_songs_it_may_not_write_into_and_a_tag_that_is_gone(self):
        self.add(TAG)
        self.go()
        self.songs["a"], self.answer = song(1), {"changed": 0, "alone": 1}
        self.assertIn("1 left alone", self.go(300)[0]["text"])
        self.songs["b"], self.answer = song(2), LookupError("study")
        self.cfg.write_text(json.dumps(dict(json.loads(self.cfg.read_text(encoding="utf-8")), activity_tags=[])), encoding="utf-8")
        self.assertIn("no activity tag “study”", self.go(600)[0]["text"])
        self.assertEqual(len(A.rules()), 1, "the rule stays on the page")

    def test_the_page(self):
        ctx, bad = Ctx(), dict(TAG, then=[{"type": "tag", "name": "Run"}])
        self.assertIn("no activity tag", P.act("save", {"rule": bad, "confirmed": True}, ctx)[1]["error"])
        r = self.add(TAG)
        self.go()
        self.assertEqual(P.act("untag", {"id": r["id"], "confirmed": True}, ctx)[0], 404)
        self.songs["a"] = song(1)
        self.go(300)
        self.assertEqual(P.get()["data"]["rules"][0]["tagged"]["tag"], "study")
        with self.assertRaises(_Confirm) as c:
            P.act("untag", {"id": r["id"]}, ctx)
        self.assertIn("Take “study” off", str(c.exception))
        self.answer = RuntimeError("the tag jobs are running")
        self.assertEqual(P.act("untag", {"id": r["id"], "confirmed": True}, ctx)[0], 409)
        self.answer = {"changed": 1, "alone": 0}
        with mock.patch.object(A, "choices", return_value={}):
            code, d = P.act("untag", {"id": r["id"], "confirmed": True}, ctx)
        self.assertEqual((code, d["data"]["rules"][0]["tagged"]), (200, None))


class NothingLost(Base):
    """1 Jan 2027: songs, runs and rules that were dropped without a word (Codex's list, P16 to P26)."""
    LIST = [{"type": "playlist", "name": "New"}]

    def albums(self, *numbers, artist="A"):
        self.songs.update({"n%d" % n: song(n, album="LP", artist=artist) for n in numbers})

    def test_an_album_that_arrives_in_parts_is_whole(self):
        self.add({"when": {"type": "songs", "albums": True}, "then": self.LIST})
        self.check(0)
        self.albums(1, 2)
        self.assertEqual(self.check(300), [])
        self.albums(3, 4)
        self.assertEqual([sorted(ids) for _a, ids in self.check(600)], [["nd1", "nd2", "nd3", "nd4"]])
        self.albums(5)
        self.assertEqual([ids for _a, ids in self.check(900)], [["nd5"]], "the four are not given again")

    def test_a_corrected_artist_counts_and_only_once(self):
        self.add({"when": {"type": "songs", "artist": "Kordhell"}, "then": self.LIST})
        self.check(0)
        self.songs["new"] = song(1, artist="Some Channel")
        self.assertEqual(self.check(300), [])
        self.songs["new"] = song(1, artist="Kordhell")
        self.assertEqual(self.check(600), [("playlist", ["nd1"])])
        self.songs["new"] = song(1, artist="Kordhell", title="Murder in My Mind")
        self.assertEqual(self.check(900), [])

    def test_a_rule_made_now_leaves_the_last_days_alone(self):
        self.add(PHONK)
        self.check(0)
        self.songs["new"] = song(1)
        self.check(300)
        self.add({"when": {"type": "songs"}, "then": [{"type": "alert"}]})
        self.songs["new"] = song(1, title="Better title")
        self.assertEqual(self.check(600), [])
        self.songs["next"] = song(2)
        self.assertEqual([a for a, _ in self.check(900)], ["playlist", "alert"])

    def test_songs_noted_before_this_version_are_not_given_twice(self):
        r = self.add({"when": {"type": "songs"}, "then": self.LIST})
        self.songs["new"] = song(1)
        A.STATE.parent.mkdir(parents=True, exist_ok=True)
        A._write_state({"songs": ["new", "old"], "waiting": {"new": {"since": NOW - 60, "genres": ["Phonk"], "done": []}}})
        self.assertEqual(self.check(0), [])
        self.songs["new"] = song(1, title="Better title")
        self.assertEqual(self.check(300), [])
        self.assertIn(r["id"], A._state()["waiting"]["new"]["done"])

    def test_the_first_song_of_an_empty_library_is_new(self):
        self.add(PHONK)
        for empty, got in ((False, []), (True, ["playlist"])):
            with self.subTest(empty=empty), mock.patch.object(A, "nothing_yet", return_value=empty), \
                    mock.patch.object(A, "library_songs", side_effect=[{}, {"first": song(1)}]):
                A.STATE.unlink(missing_ok=True)
                self.did = []
                A.run(now=NOW, last={}, do=self.do)
                A.run(now=NOW + 300, last={}, do=self.do)
                self.assertEqual([a for a, _ in self.did], got)

    def test_more_songs_than_one_check_adds(self):
        self.add(PHONK)
        self.check(0)
        self.songs.update({"n%d" % n: song(n) for n in range(1200)})
        got = [len(ids) for at in (300, 600, 900, 1200) for _a, ids in self.check(at)]
        self.assertEqual(got, [1200, 700, 200], "each check adds the first 500 it is handed")

    def test_songs_wait_however_many_alerts_do(self):
        self.add(dict(PHONK, then=PHONK["then"] + [{"type": "alert"}]))
        self.check(0)
        self.fail = A.NotNow("no")
        for n in range(A.TODO_MAX + 5):
            self.songs["n%d" % n] = song(n)
            self.check(n + 1)
        left = A._state()["todo"]
        self.assertEqual([sum(1 for t in left if t["action"]["type"] == k) for k in ("playlist", "alert")], [A.TODO_MAX + 5, A.TODO_MAX + 5])

    def test_old_job_alerts_make_room_and_say_so(self):
        self.add(FAIL)
        self.check(0)
        A._write_state(dict(A._state(), todo=[{"rule": A.rules()[0]["id"], "ids": [], "text": str(n), "action": {"type": "alert"}, "since": NOW}
                                              for n in range(A.TODO_MAX + 3)]))
        self.fail = A.NotNow("no")
        self.check(1)
        left = A._state()["todo"]
        self.assertEqual((len(left), left[0]["text"]), (A.TODO_MAX, "3"))
        self.assertIn("Given up on 3 older ones", A.status()["log"][0]["text"])

    def test_settings_that_cant_be_read_forget_nothing(self):
        self.add(PHONK)
        self.check(0)
        before = A._state()
        good = self.cfg.read_text(encoding="utf-8")
        self.cfg.write_text("{ half", encoding="utf-8")
        with self.assertRaises(A.Unreadable):
            self.check(300)
        with self.assertRaises(A.Unreadable):
            A.idle()
        self.assertEqual(A._state(), before)
        self.cfg.write_text(good, encoding="utf-8")
        self.songs["new"] = song(1)
        self.assertEqual(self.check(600), [("playlist", ["nd1"])])


class Jobs(Base):
    def test_a_failure_between_two_checks_is_seen(self):
        self.add(FAIL)
        rows = [{"name": "backup", "t": str(n), "ok": ok, "error": None if ok else "disk full"} for n, ok in ((1, True), (2, False), (3, True))]
        self.check(0, {"backup": rows[:1]})
        self.assertEqual(len(self.check(300, {"backup": rows})), 1)
        self.assertEqual(self.check(600, {"backup": rows}), [])

    def test_the_schedulers_own_names(self):
        bad = A.check({"when": {"type": "job", "job": "scheduler backup", "outcome": "any"}, "then": [{"type": "job", "job": "backup"}]})[1]
        self.assertIn("start itself again", " ".join(bad))
        self.add({"when": {"type": "job", "job": "backup"}, "then": [{"type": "alert"}]})
        self.check(0, self.last("1", True, "scheduler backup"))
        row = self.last("2", False, "scheduler backup")
        row["scheduler backup"]["error"] = "in the step backup"
        self.assertRegex(self.check(300, row)[0][1], "failed in the step backup$")

    def test_a_job_that_is_switched_off_is_not_asked_for(self):
        from sonomill.ops import scheduler
        from sonomill.settings import schedule
        with mock.patch.object(A, "builtin_scheduler", return_value=True), mock.patch.object(scheduler, "request_run") as ask, \
                mock.patch.object(schedule, "merged", return_value=[({"name": "backup", "title": "Backup", "enabled": False}, {})]):
            with self.assertRaisesRegex(A.NotNow, "Backup is switched off"):
                A.start_job("backup")
            ask.assert_not_called()
            A.start_job("library-sync")
            ask.assert_called_once_with("library-sync")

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
        from sonomill.core import users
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

    def test_a_form_left_open_cant_bring_a_rule_back(self):
        r = self.add(PHONK)
        A.save(remove=r["id"])
        code, d = P.act("save", {"rule": r, "confirmed": True}, Ctx())
        self.assertEqual((code, A.rules()), (400, []))
        self.assertIn("removed meanwhile", d["error"])

    def test_take_off_only_the_batch_that_was_shown(self):
        r = self.add({"when": {"type": "songs"}, "then": [{"type": "playlist", "name": "x"}]})
        A.STATE.parent.mkdir(parents=True, exist_ok=True)
        A._write_state({"log": [{"at": 20, "rule": r["id"], "text": "2 songs tagged", "ok": True, "tagged": {"tag": "Study", "keys": ["b"]}}]})
        with mock.patch("sonomill.tags.activity_tags.tag_songs", return_value={"changed": 1, "alone": 0}) as tag:
            self.assertEqual(P.act("untag", {"id": r["id"], "at": 10, "confirmed": True}, Ctx())[0], 409)
            self.assertIsNone(A.untag(r["id"], 10))
            tag.assert_not_called()
            self.assertEqual(P.act("untag", {"id": r["id"], "at": 20, "confirmed": True}, Ctx())[0], 200)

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
