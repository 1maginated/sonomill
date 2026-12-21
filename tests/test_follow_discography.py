r"""Library > Following, "Fill in a discography" (roadmap 53 step 4b, 21 Dec 2026): a followed artist's studio albums
are counted on MusicBrainz, the admin confirms, and the ones not in the library go to Lidarr or the request queue
(sonomill/ops/discography.py). MusicBrainz, the search, the queue and Lidarr are stand-ins.
    python -m unittest tests.test_follow_discography -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.ops import discography as D, follow, release_get  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_follow_disco_test", ROOT / "dashboard" / "panels" / "follow_artists.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

A1 = "11111111-1111-1111-1111-111111111111"
A2 = "22222222-2222-2222-2222-222222222222"
T0 = 1797552000                    # 2026-12-18
OWNER = {"id": "nd1", "username": "milo", "uid": "u1", "is_admin": True}


def rg(n, title, date, primary="Album", secondary=()):
    return {"id": "%s-0000-0000-0000-000000000000" % (str(n) * 8), "title": title, "first-release-date": date,
            "primary-type": primary, "secondary-types": list(secondary)}


GROUPS = [rg(1, "First Light", "2015-03-01"), rg(2, "Second Wind", "2018-06-01"), rg(3, "Live at Home", "2019-01-01",
          secondary=("Live",)), rg(4, "Greatest", "2020-01-01", secondary=("Compilation",)), rg(5, "A Single", "2021-01-01", "Single"),
          rg(6, "Third Way", "2022-09-09"), rg(7, "Someday", "2027-05-01"), rg(8, "No Date", "")]
RG = {g["title"]: g["id"] for g in GROUPS}


def mb(path, params, max_age=None):
    if path == "release-group":
        return {"release-groups": GROUPS, "release-group-count": len(GROUPS)}
    if path == "release":
        t = next(g["title"] for g in GROUPS if g["id"] == params["release-group"])
        return {"releases": [{"status": "Official", "date": "2015", "artist-credit": [{"name": "Nova"}],
                              "media": [{"tracks": [{"title": t + " Song", "length": 200000, "recording": {"id": "r" + t}}]}]}]}
    raise AssertionError(path)


def search(q, n):
    if "Second Wind" in q:
        return []
    return [{"source": "ytm", "ext_id": "AAAAAAAAAAA", "artist": "Nova", "title": q.split("Nova ", 1)[-1], "duration": 200}]


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.d = Path(self.td.name) / "digest"
        self.lib = Path(self.td.name) / "music"
        self.d.mkdir()
        (self.lib / "Nova" / "Third Way").mkdir(parents=True)          # one album already on disk
        (self.d / "follows.json").write_text(json.dumps({"artists": [
            {"id": A1, "name": "Nova", "about": "", "since": "2026-12-18", "added": "2026-12-18",
             "types": ["Album", "EP", "Single"], "seen": []}]}), encoding="utf-8")
        self.filed = []

    def submit(self, user, it):
        self.filed.append(it["title"])
        return True, {"state": "queued"}

    def fill(self, **kw):
        kw.setdefault("lidarr", None)
        return D.fill(A1, digest=self.d, lib=self.lib, mb=mb, search=search, submit=self.submit, user=OWNER,
                      clock=lambda: T0, log=lambda m: None, **kw)


class Count(Base):
    def test_studio_albums_that_are_out_oldest_first(self):
        al = D.albums(A1, mb, clock=lambda: T0)
        self.assertEqual([a["title"] for a in al], ["First Light", "Second Wind", "Third Way"])

    def test_plan_counts_the_library_and_fetches_nothing(self):
        p = D.plan(A1, self.d, self.lib, mb, clock=lambda: T0)
        self.assertEqual((p["count"], p["have"], p["got"], p["todo"], p["more"]), (3, 1, 0, 2, 0))
        self.assertEqual(self.filed, [])
        self.assertFalse(D.state_path(self.d).exists())
        s = D.sentence(p)
        self.assertIn("MusicBrainz lists 3 studio albums by Nova (1 seems to be in your library)", s)
        self.assertIn("Get the other 2 albums?", s)
        self.assertIn("request queue", s)
        self.assertIn("Lidarr", D.sentence(p, lidarr_on=True))

    def test_not_followed_or_musicbrainz_down(self):
        with self.assertRaises(ValueError):
            D.plan(A2, self.d, self.lib, mb)
        with self.assertRaises(ValueError):
            D.plan(A1, self.d, self.lib, lambda *a, **k: None)

    def test_a_cap_per_fill(self):
        with mock.patch.object(D, "MAX_ALBUMS", 1):
            p = D.plan(A1, self.d, self.lib, mb, clock=lambda: T0)
        self.assertEqual((p["todo"], p["more"]), (1, 1))
        self.assertIn("1 more are left", D.sentence(p))


class Fill(Base):
    def test_requests_the_albums_not_had_and_remembers(self):
        res = self.fill()
        self.assertEqual(self.filed, ["First Light Song"])                # Second Wind: nothing found yet
        self.assertEqual((res["albums"], res["requested"], res["songs"], res["missed"]), (2, 1, 1, ["Second Wind"]))
        self.assertIn("1 of 2 albums requested (1 songs)", res["msg"])
        st = D.load_state(self.d)[A1]["albums"]
        self.assertEqual(st[RG["First Light"]]["requested"], 1)
        self.assertEqual(st[RG["Second Wind"]]["requested"], 0)
        self.assertEqual(D.summary(self.d)[A1]["albums"], 1)
        self.filed.clear()
        self.fill()                                                      # a second fill: only what found nothing
        self.assertEqual(self.filed, [])                                 # (still nothing for Second Wind)
        p = D.plan(A1, self.d, self.lib, mb, clock=lambda: T0)
        self.assertEqual((p["got"], p["todo"]), (1, 1))

    def test_lidarr_on_sends_the_albums_there(self):
        sent = []
        res = self.fill(lidarr=lambda r: sent.append(r) or "Lidarr is looking for it.")
        self.assertEqual(sent, [RG["First Light"], RG["Second Wind"]])
        self.assertEqual(self.filed, [])
        self.assertIn("2 of 2 albums sent to Lidarr", res["msg"])
        self.assertEqual(D.plan(A1, self.d, self.lib, mb, clock=lambda: T0)["todo"], 0)

    def test_lidarr_down_stops_and_keeps_nothing_false(self):
        def down(r):
            raise OSError("refused")
        res = self.fill(lidarr=down)
        self.assertEqual(res["requested"], 0)
        self.assertEqual(D.plan(A1, self.d, self.lib, mb, clock=lambda: T0)["todo"], 2)

    def test_existing_get_still_marks_the_list(self):
        (self.d / "new-releases.json").write_text(json.dumps({"items": [
            {"rg": RG["First Light"], "artist": "Nova", "artist_id": A1, "title": "First Light", "upcoming": False}]}),
            encoding="utf-8")
        res = release_get.get(RG["First Light"], digest=self.d, mb=mb, search=search, submit=self.submit, user=OWNER,
                              clock=lambda: T0, log=lambda m: None)
        self.assertEqual(res["requested"], 1)
        self.assertEqual(follow.load_report(self.d)["items"][0]["get"]["at"], T0)
        res = release_get.get(RG["First Light"], digest=self.d, mb=lambda *a, **k: None, search=search,
                              submit=self.submit, user=OWNER, clock=lambda: T0 + 5, log=lambda m: None)
        self.assertFalse(res["ok"])
        self.assertEqual(follow.load_report(self.d)["items"][0]["get"]["at"], T0)   # MusicBrainz down: not marked


class Cli(unittest.TestCase):
    def test_commands(self):
        p = {"name": "Nova", "count": 1, "have": 0, "got": 0, "todo": 1, "more": 0}
        with mock.patch.object(D, "plan", return_value=p), mock.patch.object(D, "fill", return_value={"msg": "ok"}) as f:
            self.assertEqual(D.main(["count", A1]), 0)
            self.assertEqual(D.main(["get", A1]), 0)
        f.assert_called_once_with(A1)
        self.assertEqual(D.main(["get", "nope"]), 2)


class Confirm(Exception):
    pass


Confirm.__name__ = "_Confirm"


class Ctx:
    def __init__(self):
        self.logs, self.asked = [], []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            self.asked.append(sentence)
            raise Confirm(sentence)

    def log(self, m):
        self.logs.append(m)


class FakeProc:
    def __init__(self, *a, **k):
        self.args, self.done = a[0], False

    def poll(self):
        return 0 if self.done else None


class Panel(Base):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(P.c, "DIGEST", self.d), mock.patch.object(P.subprocess, "Popen", FakeProc),
                  mock.patch.object(follow, "_lib", lambda: self.lib), mock.patch.object(follow, "_mb_default", mb),
                  mock.patch("sonomill.ops.lidarr.switch_on", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        P._job.update(p=None, t=0.0, rg="", disco="")
        self.addCleanup(P._job.update, p=None, t=0.0, rg="", disco="")

    def test_counts_asks_then_runs_in_the_background(self):
        ctx = Ctx()
        self.assertEqual(P.act("discography", {"id": "x"}, ctx)[0], 400)
        real = D.plan
        with mock.patch.object(D, "plan", side_effect=lambda m, d: real(m, d, self.lib, mb, clock=lambda: T0)):
            with self.assertRaises(Confirm):
                P.act("discography", {"id": A1}, ctx)
            self.assertIn("Get the other 2 albums?", ctx.asked[0])
            self.assertIsNone(P._job["p"])                              # nothing started before the yes
            code, r = P.act("discography", {"id": A1, "confirmed": True}, ctx)
        self.assertEqual(code, 200, r)
        self.assertEqual(P._job["p"].args[1:], ["-m", "sonomill.ops.discography", "get", A1])
        data = P.get()["data"]
        self.assertEqual(data["filling"], A1)
        self.assertEqual(P.act("discography", {"id": A1, "confirmed": True}, ctx)[0], 409)
        P._job["p"].done = True
        self.assertEqual(P.get()["data"]["filling"], "")

    def test_nothing_to_get_says_so_without_asking(self):
        ctx = Ctx()
        none = {"name": "Nova", "albums": [], "count": 3, "have": 3, "got": 0, "todo": 0, "more": 0}
        with mock.patch.object(D, "plan", return_value=none):
            code, r = P.act("discography", {"id": A1}, ctx)
        self.assertEqual(code, 200)
        self.assertIn("Nothing to get", r["message"])
        self.assertEqual(ctx.asked, [])

    def test_page_has_the_section(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "following.js").read_text(encoding="utf-8")
        self.assertIn("data-disco-form", js)
        self.assertIn("needs_confirm", js)


if __name__ == "__main__":
    unittest.main()
