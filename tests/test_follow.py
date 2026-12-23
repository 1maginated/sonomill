"""follow.py (roadmap 53 step 1): follow an artist by MusicBrainz id and list their new releases.

A fake MusicBrainz answers from a dict; nothing touches the network or a real library.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.ops import follow  # noqa: E402

A1 = "11111111-1111-1111-1111-111111111111"
A2 = "22222222-2222-2222-2222-222222222222"
DAY = 86400
T0 = 1797552000          # 2026-12-18 00:00 UTC


def rg(i, title, date, ptype="Album", sec=()):
    return {"id": "rg-%s" % i, "title": title, "first-release-date": date, "primary-type": ptype,
            "secondary-types": list(sec)}


class FakeMB:
    def __init__(self):
        self.artists = []          # search answer
        self.groups = {}           # mbid -> list of release groups
        self.calls = []
        self.down = False

    def __call__(self, path, params, max_age=None):
        self.calls.append((path, dict(params), max_age))
        if self.down:
            return {"_error": "URLError"}
        if path == "artist":
            return {"artists": self.artists}
        if path.startswith("artist/"):
            mbid = path.split("/", 1)[1]
            return {"id": mbid, "name": "By Id"} if mbid == A2 else {}
        if path == "release-group":
            allg = self.groups.get(params["artist"], [])
            off, lim = params["offset"], params["limit"]
            return {"release-groups": allg[off:off + lim], "release-group-count": len(allg)}
        return {}


class FollowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-follow-"))
        self.digest = self.tmp / "digest"
        self.lib = self.tmp / "lib"
        self.digest.mkdir()
        self.lib.mkdir()
        self.mb = FakeMB()
        self.now = T0
        self.clock = lambda: self.now

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add(self, name="Nova", **kw):
        return follow.add(name, digest=self.digest, mb=self.mb, clock=self.clock, **kw)

    def check(self):
        return follow.check(digest=self.digest, lib=self.lib, mb=self.mb, clock=self.clock)

    def test_add_by_name_picks_the_one_exact_match(self):
        self.mb.artists = [{"id": A1, "name": "Nova", "score": 100, "country": "GB", "type": "Person"},
                           {"id": A2, "name": "Nova Sound", "score": 90}]
        e = self.add()
        self.assertEqual(e["id"], A1)
        self.assertEqual(e["since"], "2026-12-18")
        self.assertEqual(e["about"], "Person, GB")
        self.assertEqual([a["id"] for a in follow.load(self.digest)["artists"]], [A1])
        self.add()                                             # second time: no duplicate
        self.assertEqual(len(follow.load(self.digest)["artists"]), 1)

    def test_namesakes_need_an_id(self):
        self.mb.artists = [{"id": A1, "name": "Nova", "score": 100, "disambiguation": "UK rapper"},
                           {"id": A2, "name": "Nova", "score": 98, "disambiguation": "Swedish band"}]
        with self.assertRaises(ValueError) as cm:
            self.add()
        self.assertIn("UK rapper", str(cm.exception))
        self.assertIn(A2, str(cm.exception))
        self.assertEqual(self.add(mbid=A2)["id"], A2)

    def test_add_by_id_alone_asks_for_the_name(self):
        e = follow.add("", mbid=A2, digest=self.digest, mb=self.mb, clock=self.clock)
        self.assertEqual(e["name"], "By Id")
        with self.assertRaises(ValueError):
            follow.add("", mbid="not-an-id", digest=self.digest, mb=self.mb, clock=self.clock)

    def test_no_such_artist(self):
        self.mb.artists = [{"id": A1, "name": "Novak", "score": 80}]
        with self.assertRaises(ValueError):
            self.add()

    def test_check_lists_only_new_own_releases(self):
        self.add(mbid=A1, since="2026-12-01")
        self.mb.groups[A1] = [
            rg(1, "Old Album", "2019-05-01"),
            rg(2, "Winter", "2026-12-10"),
            rg(3, "Winter (Live)", "2026-12-11", sec=["Live"]),
            rg(4, "Greatest", "2026-12-12", sec=["Compilation"]),
            rg(5, "Snow", "2026-12-15", ptype="Single"),
            rg(6, "Bootleg", "2026-12-15", ptype="Other"),
            rg(7, "Soon", "2027-02-01", ptype="EP"),
            rg(8, "Undated", ""),
        ]
        rep = self.check()
        self.assertEqual([i["title"] for i in rep["items"]], ["Soon", "Snow", "Winter"])
        self.assertTrue(rep["items"][0]["upcoming"])
        self.assertFalse(rep["items"][2]["upcoming"])
        self.assertEqual(rep["checked"], 1)
        self.assertEqual(json.loads(follow.report_path(self.digest).read_text())["items"], rep["items"])
        # every call asked for answers no older than a day
        self.assertTrue(all(c[2] == DAY for c in self.mb.calls if c[0] == "release-group"))

    def test_second_check_adds_nothing_twice_and_sees_a_late_date(self):
        self.add(mbid=A1, since="2026-12-01")
        self.mb.groups[A1] = [rg(2, "Winter", "2026-12-10"), rg(8, "Undated", "")]
        self.check()
        self.mb.groups[A1][1]["first-release-date"] = "2026-12-20"
        self.now = T0 + 3 * DAY
        rep = self.check()
        self.assertEqual([i["title"] for i in rep["items"]], ["Undated", "Winter"])
        self.assertEqual(rep["items"][0]["found"], "2026-12-21")

    def test_upcoming_flips_when_the_day_comes(self):
        self.add(mbid=A1)
        self.mb.groups[A1] = [rg(7, "Soon", "2026-12-25")]
        self.assertTrue(self.check()["items"][0]["upcoming"])
        self.now = T0 + 10 * DAY
        self.assertFalse(self.check()["items"][0]["upcoming"])

    def test_already_in_the_library(self):
        (self.lib / "Nova" / "Winter").mkdir(parents=True)
        (self.lib / "Nova" / "Winter (Deluxe)").mkdir()
        self.add(mbid=A1, name="Nova", since="2026-12-01")
        self.mb.groups[A1] = [rg(2, "Winter", "2026-12-10"), rg(5, "Snow", "2026-12-15", ptype="Single")]
        have = {i["title"]: i["have"] for i in self.check()["items"]}
        self.assertEqual(have, {"Winter": True, "Snow": False})

    def test_pages_through_a_long_list(self):
        self.add(mbid=A1, since="2000-01-01")
        self.mb.groups[A1] = [rg(i, "A%d" % i, "2010-01-%02d" % (i % 28 + 1)) for i in range(250)]
        rep = self.check()
        self.assertEqual(len(rep["items"]), 250)
        self.assertEqual([c[1]["offset"] for c in self.mb.calls if c[0] == "release-group"], [0, 100, 200])

    def test_musicbrainz_down_keeps_the_old_list(self):
        self.add(mbid=A1, since="2026-12-01")
        self.mb.groups[A1] = [rg(2, "Winter", "2026-12-10")]
        self.check()
        self.mb.down = True
        rep = self.check()
        self.assertEqual(rep["failed"], [follow.load(self.digest)["artists"][0]["name"]])
        self.assertEqual([i["title"] for i in rep["items"]], ["Winter"])
        self.assertEqual(rep["checked"], 0)

    def test_remove_by_name_or_id(self):
        self.add(mbid=A1, name="Nova")
        self.add(mbid=A2, name="Other")
        self.assertTrue(follow.remove("nova", self.digest))
        self.assertTrue(follow.remove(A2, self.digest))
        self.assertFalse(follow.remove("nova", self.digest))
        self.assertEqual(follow.load(self.digest)["artists"], [])

    def test_bad_files_read_as_empty(self):
        follow.follows_path(self.digest).write_text("[1,2]", encoding="utf-8")
        self.assertEqual(follow.load(self.digest), {"artists": []})
        follow.follows_path(self.digest).write_text(json.dumps({"artists": [{"id": "x"}, "y"]}), encoding="utf-8")
        self.assertEqual(follow.load(self.digest), {"artists": []})

    def test_fold(self):
        self.assertEqual(follow.fold("Beyoncé & Jay"), "beyonce and jay")
        self.assertEqual(follow.fold("AC/DC"), "ac dc")


class MbGetMaxAgeTest(unittest.TestCase):
    """extsources.mb_get's new max_age: a shorter keep refetches; the 30-day default still uses the cache."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-mbage-"))
        self.old = os.environ.get("SONO_MB_CACHE")
        os.environ["SONO_MB_CACHE"] = str(self.tmp / "mb.sqlite")
        from sonomill.fetch import extsources
        self.es = extsources
        self.saved = (extsources._http_get, extsources._clock, extsources._sleep)
        self.now = 1_000_000.0
        extsources._clock = lambda: self.now
        extsources._sleep = lambda s: None
        self.hits = 0

        def fake(url, ua):
            self.hits += 1
            return json.dumps({"n": self.hits})
        extsources._http_get = fake

    def tearDown(self):
        self.es._http_get, self.es._clock, self.es._sleep = self.saved
        if self.old is None:
            os.environ.pop("SONO_MB_CACHE", None)
        else:
            os.environ["SONO_MB_CACHE"] = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_max_age(self):
        cfg = {"musicbrainz_contact": "test@example.invalid"}
        self.assertEqual(self.es.mb_get("release-group", {"artist": "x"}, cfg)["n"], 1)
        self.now += 2 * DAY
        self.assertEqual(self.es.mb_get("release-group", {"artist": "x"}, cfg)["n"], 1)
        self.assertEqual(self.es.mb_get("release-group", {"artist": "x"}, cfg, max_age=DAY)["n"], 2)

    def test_a_search_that_found_nothing_is_asked_again_soon(self):
        cfg = {"musicbrainz_contact": "test@example.invalid"}
        answers = [{"count": 0, "artists": []}, {"count": 1, "artists": ["x"]}]
        self.es._http_get = lambda url, ua: json.dumps(answers.pop(0))
        self.assertEqual(self.es.mb_get("artist", {"query": "x"}, cfg)["count"], 0)
        self.now += 60
        self.assertEqual(self.es.mb_get("artist", {"query": "x"}, cfg)["count"], 0)       # still believed
        self.now += 3600
        self.assertEqual(self.es.mb_get("artist", {"query": "x"}, cfg)["count"], 1)       # asked again
        self.now += 20 * DAY
        self.assertEqual(self.es.mb_get("artist", {"query": "x"}, cfg)["count"], 1)       # a real answer keeps


class FindTest(unittest.TestCase):
    """Roadmap 70 (22 Dec 2026): "MusicBrainz found no artist called Kendrick Lamar" was a look-up that had failed."""
    KL = {"id": "381086ea-f511-4aba-bdf9-71c753dc5077", "name": "Kendrick Lamar", "score": 100, "country": "US"}

    def mb(self, *answers):
        self.asked = []
        left = list(answers)

        def ask(path, params, max_age=None):
            self.asked.append(params["query"])
            return left.pop(0)
        return ask

    def test_a_failed_look_up_is_never_no_artist(self):
        for bad in ({"_error": "HTTPError"}, None):
            with self.assertRaises(follow.NoAnswer) as e:
                follow.find("Kendrick Lamar", self.mb(bad))
            self.assertIn("try again", str(e.exception))
        with self.assertRaises(follow.NoAnswer):                                         # the second question failed
            follow.find("Kendrick Lamar", self.mb({"count": 0, "artists": []}, {"_error": "HTTPError"}))

    def test_other_names_and_close_spellings(self):
        self.assertEqual(follow.find("Kendrick Lamar", self.mb({"artists": [self.KL]}))[0]["name"], "Kendrick Lamar")
        self.assertEqual(self.asked, ['artist:"Kendrick Lamar" OR alias:"Kendrick Lamar"'])
        hits = follow.find("Kendrik  Lamar", self.mb({"count": 0, "artists": []}, {"artists": [self.KL]}))
        self.assertEqual((hits[0]["name"], self.asked[1]), ("Kendrick Lamar", "kendrik~ AND lamar~"))
        self.assertEqual(follow.find("Nobody At All", self.mb({"artists": []}, {"artists": []})), [])

    def test_quotes_cannot_change_the_question(self):
        follow.find('a" OR artist:"b\\', self.mb({"artists": [self.KL]}))
        self.assertEqual(self.asked[0].count('"'), 4)
        self.assertNotIn("\\", self.asked[0])


if __name__ == "__main__":
    unittest.main()
