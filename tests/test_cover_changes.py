r"""Covers that go into the songs by themselves, and one list of every change (roadmap 89, 24 Dec 2026):
sonomill/covers/changes.py, its four writers, and Library > Cover review > In songs. Temporary folders and made-up pictures
only; nothing online, no ComfyUI.
    python -m unittest tests.test_cover_changes -v
"""
import hashlib, importlib.util, io, json, os, re, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import ai_review as V  # noqa: E402
from sonomill.covers import changes as C  # noqa: E402
from sonomill.covers import panel as PN  # noqa: E402
from sonomill.covers import router as R  # noqa: E402
from sonomill.covers import settings as S  # noqa: E402
from sonomill.ops import cover_lookup as CL  # noqa: E402
from tests.test_cover_review_v2 import apic, jpeg, mp3_with_cover  # noqa: E402
from tests.test_cover_seams import BOX, old_start, scene  # noqa: E402

CLEAN = scene()                               # a cover that runs on past the thumbnail in its middle
THUMB = CLEAN.crop(BOX)                       # that thumbnail, 16:9
LINED = old_start(THUMB)                      # the thumbnail on a blurred copy of itself: plain lines


def png(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.cov, self.lib, self.dig = t / "covers", t / "lib", t / "digest"
        (self.lib / "Main").mkdir(parents=True)
        (t / "config.json").write_text("{}", encoding="utf-8")
        for p in (mock.patch.object(S, "CONFIG", t / "config.json"), mock.patch.object(C, "_digest", return_value=self.dig),
                  mock.patch.object(C, "_lib", side_effect=lambda lib=None: Path(lib or self.lib)),
                  mock.patch.object(PN, "words", return_value=[]),              # no text detector
                  mock.patch.object(R, "text_check", return_value={}), mock.patch.object(R, "face_cut", return_value=None),
                  mock.patch("sonomill.core.ndread.connect", side_effect=OSError("no Navidrome here"))):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(S.load, True)
        S._cache["v"] = None
        V._MP3.update(t=0.0, lib=None, map={})
        C._names.update(t=0.0, rel={}, stem={}, ids=None, tried=0.0, why="")
        C._writes[0] = 0
        self.old = jpeg(300, 300, (200, 10, 10), noise=False)

    def song(self, vid, thumb=THUMB, cover=True):
        p = self.lib / "Main" / (vid + ".mp3")
        mp3_with_cover(p, self.old)
        if not cover:
            CL._remove_picture(p)
        if thumb is not None:
            R.save_original(vid, png(thumb), ".png", covers=self.cov)
        V._MP3["t"] = 0.0
        return p

    def queue(self, vid, ago=7200):
        with mock.patch("time.time", return_value=time.time() - ago):
            R.queue_ai(vid, {"method": "ai_outpaint", "shape": "wide", "why": "test"}, covers=self.cov)

    def painted(self, vid, img=CLEAN, ago=3600, **state):
        """A cover the AI job painted some time ago, waiting for review."""
        self.queue(vid)
        (self.cov / "ai-out").mkdir(parents=True, exist_ok=True)
        img.save(self.cov / "ai-out" / (vid + ".png"))
        A.update_state(self.cov, {vid: dict({"status": "review", "t": int(time.time() - ago), "method": "ai_outpaint"}, **state)})

    def list(self):
        return {i["id"]: i for i in C.items(self.cov, self.lib, self.dig)}

    def lines(self):
        return [json.loads(x) for x in (self.cov / C.FILE).read_text(encoding="utf-8").splitlines()]


class WritersTest(Base):
    def test_a_new_song_leaves_a_line_and_its_old_cover(self):
        for method, how in (("centre_crop", "crop"), ("blur_fill", "fill")):
            mp3 = self.song(how)
            S.save({"preset": "custom", "shapes": {"wide": method}})
            R.apply_new_cover(how, mp3, covers=self.cov, log=lambda *_: None)
            row = self.lines()[-1]
            self.assertEqual((row["id"], row["how"], row["method"]), (how, how, method))
            self.assertEqual(row["sha"], hashlib.sha1(apic(mp3)).hexdigest())
            self.assertEqual((self.cov / "backup" / (how + ".jpg")).read_bytes(), self.old)
            self.assertEqual(self.list()[how]["act"], "undo")

    def test_official_art_too(self):
        mp3, art = self.song("off1"), jpeg(500, 500, (1, 2, 3))
        S.save({"official_art": "all_matches"})
        with mock.patch.object(R, "_official_art", return_value=art):
            self.assertEqual(R.apply_new_cover("off1", mp3, covers=self.cov, log=lambda *_: None)["method"], "official_art")
        self.assertEqual((apic(mp3), self.list()["off1"]["how"]), (art, "official"))
        C.undo("off1", self.cov, self.lib)
        self.assertEqual(apic(mp3), self.old)

    def test_redo_and_an_ai_cover_each_leave_one_line(self):
        self.song("s1")
        R.redo(self.lib, self.cov, apply=True, log=lambda *_: None)
        self.assertEqual([r["how"] for r in self.lines()], ["crop"])
        self.painted("s1")
        self.assertEqual(V.decide(["s1"], "approve", self.cov, self.lib)["done"], ["s1"])
        self.assertEqual([r["how"] for r in self.lines()], ["crop", "ai"])
        self.assertEqual(list(self.list()), ["s1"])                            # one card a song: what is in it now
        self.assertEqual((self.cov / "backup" / "s1.jpg").read_bytes(), self.old)       # still the first one

    def test_a_redo_over_an_ai_cover(self):
        mp3 = self.song("s1")
        self.painted("s1")
        V.decide(["s1"], "approve", self.cov, self.lib)
        S.save({"preset": "custom", "shapes": {"wide": "centre_crop"}})
        R.redo(self.lib, self.cov, apply=True, log=lambda *_: None)
        self.assertEqual(self.list()["s1"]["how"], "crop")
        self.assertEqual(A.load_state(self.cov)["s1"]["status"], "replaced")
        self.assertEqual(A.queue(self.cov), [])                                 # not painted again by itself
        C.undo("s1", self.cov, self.lib)
        self.assertEqual(apic(mp3), self.old)
        self.assertTrue(self.list()["s1"]["undone"])

    def test_a_song_that_cant_be_written_looks_unchanged(self):
        mp3 = self.song("s1")
        with mock.patch("sonomill.fetch.extsources.embed_cover", side_effect=PermissionError("in use")):
            with self.assertRaises(PermissionError):
                C.write("s1", mp3, b"x", "crop", "centre_crop", self.cov)
        self.assertEqual((self.list(), (self.cov / "backup" / "s1.jpg").exists()), ({}, False))

    def test_the_list_stays_small_and_survives_a_torn_line(self):
        self.song("s1")
        with mock.patch.object(C, "MB", 2000):
            for n in range(40):
                C._note(self.cov, {"id": "s1", "how": "crop", "t": n})
                C._note(self.cov, {"id": "s2", "how": "fill", "t": n})
        self.assertLess((self.cov / C.FILE).stat().st_size, 2100)
        self.assertEqual({k: v["t"] for k, v in C.load(self.cov).items()}, {"s1": 39, "s2": 39})
        with open(self.cov / C.FILE, "a", encoding="utf-8") as f:
            f.write('{"id": "s3", "how": "cr')
        C._note(self.cov, {"id": "s4", "how": "crop", "t": 1})
        self.assertEqual(sorted(C.load(self.cov)), ["s1", "s2", "s4"])


class UndoTest(Base):
    def test_a_crop_comes_out_and_goes_back_in_exactly(self):
        mp3 = self.song("s1")
        R.redo(self.lib, self.cov, apply=True, log=lambda *_: None)
        new = apic(mp3)
        self.assertNotEqual(new, self.old)
        C.undo("s1", self.cov, self.lib)
        self.assertEqual(apic(mp3), self.old)
        it = self.list()["s1"]
        self.assertEqual((it["undone"], it["act"]), (True, "again"))
        with self.assertRaises(ValueError):
            C.undo("s1", self.cov, self.lib)
        C.again("s1", self.cov, self.lib)
        self.assertEqual(apic(mp3), new)
        self.assertEqual(self.list()["s1"]["act"], "undo")
        self.assertFalse((self.cov / "undone" / "s1.jpg").exists())

    def test_an_ai_cover_stays_out_until_someone_picks_it(self):
        mp3 = self.song("s1")
        self.painted("s1")
        V.decide(["s1"], "approve", self.cov, self.lib)
        new = apic(mp3)
        self.assertEqual(V.undo("s1", self.cov, self.lib), (True, "The old cover is back in the song."))
        self.assertEqual(apic(mp3), self.old)
        S.save({"hold_ai_for_review": False})
        self.assertEqual(A.queue(self.cov), [])                                 # the night job has nothing to paint
        self.assertEqual(A.adopt_outside(self.cov, lib=self.lib), [])
        self.assertEqual(A.approve("all", self.cov, self.lib, log=lambda *_: None), 0)
        self.assertEqual(V.older(V.items(self.cov), time.time() + 9)["n"], 0)    # nor does "Use the good ones" take it
        self.assertEqual(apic(mp3), self.old)
        C.again("s1", self.cov, self.lib)
        self.assertEqual(apic(mp3), new)
        self.assertEqual(A.load_state(self.cov)["s1"]["status"], "applied")
        self.assertNotIn("undone", A.load_state(self.cov)["s1"])

    def test_a_song_without_a_picture_gets_none_back(self):
        mp3 = self.song("s1", cover=False)
        R.redo(self.lib, self.cov, apply=True, log=lambda *_: None)
        self.assertTrue(apic(mp3))
        self.assertTrue(self.list()["s1"]["bare"])
        C.undo("s1", self.cov, self.lib)
        self.assertIsNone(V._now_cover(mp3))
        C.again("s1", self.cov, self.lib)
        self.assertTrue(apic(mp3))
        C.undo("s1", self.cov, self.lib)                                        # and once more, still without one
        self.assertIsNone(V._now_cover(mp3))

    def test_a_picture_someone_put_in_since_is_left_alone(self):
        mp3, mine = self.song("s1"), jpeg(400, 400, (9, 200, 9))
        R.redo(self.lib, self.cov, apply=True, log=lambda *_: None)
        mp3_with_cover(mp3, mine)
        with self.assertRaisesRegex(ValueError, "changed since"):
            C.undo("s1", self.cov, self.lib)
        with self.assertRaisesRegex(ValueError, "changed since"):
            C.plain_crop("s1", self.cov, self.lib)
        self.assertEqual(apic(mp3), mine)

    def test_covers_from_before_the_list(self):
        self.song("was"), self.song("redone"), self.song("review")
        self.painted("was", status="applied")
        self.painted("review")
        (self.cov / "backup").mkdir()
        for vid in ("was", "redone", "review", "deleted"):
            (self.cov / "backup" / (vid + ".jpg")).write_bytes(self.old)
        got = self.list()
        # an AI cover from its state, a Redo from its old picture; not one that is back in review, nor a song that is gone
        self.assertEqual({k: v["how"] for k, v in got.items()}, {"was": "ai", "redone": "earlier"})
        for vid in got:
            self.assertEqual(got[vid]["act"], "undo")
            C.undo(vid, self.cov, self.lib)
            self.assertEqual(apic(self.lib / "Main" / (vid + ".mp3")), self.old)

    def test_the_old_picture_is_gone(self):
        mp3 = self.song("s1")
        S.save({"preset": "custom", "shapes": {"wide": "blur_fill"}})
        R.redo(self.lib, self.cov, apply=True, log=lambda *_: None)
        filled = apic(mp3)
        (self.cov / "backup" / "s1.jpg").unlink()
        self.assertEqual(self.list()["s1"]["act"], "crop")
        with self.assertRaisesRegex(ValueError, "no backup"):
            C.undo("s1", self.cov, self.lib)
        C.plain_crop("s1", self.cov, self.lib)
        self.assertEqual((self.list()["s1"]["method"], self.list()["s1"]["act"]), ("centre_crop", "undo"))
        C.undo("s1", self.cov, self.lib)                                        # back to what it was a moment ago
        self.assertEqual(apic(mp3), filled)
        next(self.cov.joinpath("orig").glob("s1.*")).unlink()
        (self.cov / "undone" / "s1.jpg").unlink()
        self.assertEqual(self.list()["s1"]["act"], "")

    def test_the_limit_takes_the_oldest_crops_and_never_an_ai_one(self):
        (self.cov / "backup").mkdir(parents=True)
        for n, vid in enumerate(("ai1", "crop1", "crop2", "crop3", "stray")):
            p = self.cov / "backup" / (vid + ".jpg")
            p.write_bytes(b"x" * 1000)
            os.utime(p, (1000 + n, 1000 + n))
            if vid != "stray":
                C._note(self.cov, {"id": vid, "how": "crop", "t": n})
        A.update_state(self.cov, {"ai1": {"status": "review", "t": 1}})
        self.assertEqual(C.trim(self.cov, 5000), 0)
        self.assertEqual(C.trim(self.cov, 1500), 2)
        self.assertEqual(sorted(p.stem for p in (self.cov / "backup").iterdir()), ["ai1", "crop3", "stray"])


class FoundTest(Base):
    def test_a_found_cover_joins_the_list_and_keeps_its_own_undo(self):
        mp3, art = self.song("f1", thumb=None, cover=False), jpeg(500, 500, (4, 4, 90))
        rel = "Main/f1.mp3"
        CL._save(self.dig, "key1", rel, {"status": "found", "release_title": "Left on Mars"}, art)
        run = CL.use("key1", rel, self.lib, self.dig)["run"]
        it = self.list()[run]
        self.assertEqual((it["how"], it["act"], it["bare"]), ("found", "undo", True))
        self.assertTrue(V.thumb(run, "now", 256, self.cov, lib=self.lib))
        C.undo(run, self.cov, self.lib)
        self.assertIsNone(CL._picture(mp3))
        self.assertEqual(self.list()[run]["act"], "again")
        self.assertTrue(V.thumb(run, "found", 256, self.cov, lib=self.lib))
        new = C.again(run, self.cov, self.lib)
        self.assertEqual(apic(mp3), art)
        self.assertEqual([k for k in self.list()], [new])                       # one card, not one for each time


class SwitchTest(Base):
    def out(self, vid, img, made):
        (self.cov / "out").mkdir(parents=True, exist_ok=True)
        p = self.cov / "out" / (vid + ".png")
        img.save(p)
        os.utime(p, (made, made))

    def test_only_new_and_clean_pictures_of_another_painter_go_in(self):
        songs = {v: self.song(v) for v in ("clean", "lined", "older")}
        S.save({"hold_ai_for_review": False})
        since = S.load(True)["ai_unheld_since"]
        for vid, img, made in (("clean", CLEAN, since + 5), ("lined", LINED, since + 5), ("older", CLEAN, since - 60)):
            self.queue(vid)
            self.out(vid, img, made)
        logs = []
        self.assertEqual(sorted(A.adopt_outside(self.cov, logs.append, self.lib)), ["clean", "lined", "older"])
        st = A.load_state(self.cov)
        self.assertEqual({v: st[v]["status"] for v in songs}, {"clean": "applied", "lined": "review", "older": "review"})
        self.assertEqual([v for v in songs if apic(songs[v]) != self.old], ["clean"])
        self.assertEqual(self.list()["clean"]["act"], "undo")
        self.assertEqual({i["id"]: i.get("flag", {}).get("issue") for i in V.items(self.cov)}["lined"], "seam")
        self.assertEqual(len(logs), 2)

    def test_with_the_switch_on_everything_waits(self):
        mp3 = self.song("clean")
        self.queue("clean")
        self.out("clean", CLEAN, time.time())
        A.adopt_outside(self.cov, lib=self.lib)
        self.assertEqual((A.load_state(self.cov)["clean"]["status"], apic(mp3)), ("review", self.old))

    def test_the_page_writes_a_few_and_leaves_the_rest(self):
        S.save({"hold_ai_for_review": False})
        for n in range(3):
            self.song("c%d" % n)
            self.queue("c%d" % n)
            self.out("c%d" % n, CLEAN, time.time() + 5)
        self.assertEqual(len(A.adopt_outside(self.cov, lib=self.lib, most=2)), 2)
        self.assertEqual(len(A.adopt_outside(self.cov, lib=self.lib, most=2)), 1)

    def test_off_before_the_time_was_noted_counts_from_the_first_look(self):
        S.CONFIG.write_text(json.dumps({"cover_processing": {"hold_ai_for_review": False}}), encoding="utf-8")
        S.load(True)
        mp3 = self.song("clean")
        self.queue("clean")
        self.out("clean", CLEAN, time.time() - 600)
        A.adopt_outside(self.cov, lib=self.lib)
        self.assertEqual((A.load_state(self.cov)["clean"]["status"], apic(mp3)), ("review", self.old))
        self.assertGreater(S.load(True)["ai_unheld_since"], 0)

    def test_switching_off_changes_no_song_and_the_old_ones_are_looked_at_again(self):
        songs = {v: self.song(v) for v in ("good", "bad", "mine", "lost")}
        for vid in songs:
            self.painted(vid, LINED if vid == "bad" else CLEAN)
        next(self.cov.joinpath("orig").glob("lost.*")).unlink()                 # nothing to measure it against
        # the check that was used until 23 Dec 2026 found nothing on any of them
        V.update_notes(self.cov, {v: {"check": {"v": 1, "t": int(time.time()), "issues": []}} for v in songs})
        V.set_flag(["mine"], "odd_faces", self.cov)
        S.save({"hold_ai_for_review": False})
        since = S.load(True)["ai_unheld_since"]
        A.run(self.cov, log=lambda *_: None, lib=self.lib)
        self.assertTrue(all(apic(p) == self.old for p in songs.values()))
        old = V.older(V.items(self.cov), since)
        self.assertEqual((old["n"], sorted(old["todo"]), old["ok"]), (3, ["bad", "good", "lost"], []))   # "mine" was judged by hand
        self.assertEqual(V.measure(old["todo"], self.cov), {"done": 3})
        old = V.older(V.items(self.cov), since)
        self.assertEqual((old["todo"], old["ok"], sorted(old["held"])), ([], ["good"], ["bad", "lost"]))
        self.assertTrue(all(apic(p) == self.old for p in songs.values()))        # measuring writes nothing
        V.decide(old["ok"], "approve", self.cov, self.lib)
        self.assertEqual([v for v in songs if apic(songs[v]) != self.old], ["good"])
        V.set_flag(["bad"], None, self.cov)                                     # a person says it is fine after all
        self.assertEqual(V.older(V.items(self.cov), since)["ok"], ["bad"])


class PageTest(Base):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("panel_cover_review_89", ROOT / "dashboard" / "panels" / "cover_review_ai.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)
        real = V.mp3_index
        for p in (mock.patch.object(self.P, "_covers", return_value=self.cov),
                  mock.patch.object(V, "mp3_index", side_effect=lambda lib=None, fresh=False: real(lib or self.lib, fresh))):
            p.start()
            self.addCleanup(p.stop)
        self.ctx = mock.Mock()
        for vid, method in (("s1", "centre_crop"), ("s2", "blur_fill")):
            mp3 = self.song(vid)
            S.save({"preset": "custom", "shapes": {"wide": method}})
            R.apply_new_cover(vid, mp3, covers=self.cov, log=lambda *_: None)
        self.song("s3")
        self.painted("s3", status="applied")
        (self.cov / "backup" / "s3.jpg").write_bytes(self.old)
        self.names = {"s1": ("Night Harbour", "Kaito Mori"), "s2": ("Paper Lanterns", "The Low Tides"), "s3": ("Tin Roof", "June Ellery")}
        C._names.update(t=time.time(), stem=self.names, rel={}, ids=set(self.names))

    def ask(self, action="list", **body):
        return self.P.act(action, dict({"status": "applied"} if action == "list" else {}, **body), self.ctx)

    def test_filters_search_and_counts(self):
        code, r = self.ask()
        self.assertEqual((code, r["total"], r["counts"]["status"]["applied"]), (200, 3, 3))
        self.assertEqual({i["id"]: i["title"] for i in r["items"]}, {k: v[0] for k, v in self.names.items()})
        for how, ids in (("ai", ["s3"]), ("cropped", ["s1", "s2"]), ("official", []), ("found", []), ("", ["s1", "s2", "s3"])):
            self.assertEqual(sorted(i["id"] for i in self.ask(how=how)[1]["items"]), ids, how)
        self.assertEqual([i["id"] for i in self.ask(q="low  tides")[1]["items"]], ["s2"])
        self.assertEqual([i["id"] for i in self.ask(q="night kaito")[1]["items"]], [])
        self.assertEqual([i["id"] for i in self.ask(q="HARBOUR KAITO")[1]["items"]], ["s1"])

    def test_undo_and_again_answer_with_the_card(self):
        code, r = self.ask("undo", ids=["s1"])
        self.assertEqual((code, r["item"]["act"], r["item"]["title"]), (200, "again", "Night Harbour"))
        self.assertEqual(r["counts"]["songs"], {"in": 2, "undone": 1, "by": {"ai": 1, "cropped": 2, "official": 0, "found": 0}})
        self.assertEqual(self.ask("undo", ids=["s1"])[0], 409)
        self.assertEqual(self.ask("again", ids=["s1"])[1]["item"]["act"], "undo")
        self.assertEqual(self.ask("undo", ids=["s2"], brief=True)[1].keys(), {"ok", "message"})
        self.assertEqual(self.ask("crop", ids=["nope"])[0], 409)
        self.assertEqual(self.ask("undo")[0], 400)

    def test_a_crop_on_a_song_whose_ai_cover_was_skipped(self):
        self.painted("s1", status="rejected")
        self.assertEqual(self.ask("undo", ids=["s1"], song=True)[1]["item"]["act"], "again")       # the crop comes out
        self.assertEqual(apic(self.lib / "Main" / "s1.mp3"), self.old)
        self.assertEqual(A.load_state(self.cov)["s1"]["status"], "rejected")
        self.assertEqual(self.ask("undo", ids=["s1"])[0], 200)                                  # on the Skipped tab: back to Ready
        self.assertEqual(A.load_state(self.cov)["s1"]["status"], "review")

    def test_names_from_the_file_without_navidrome(self):
        from sonomill.tags import formats
        formats.write_names(self.lib / "Main" / "s1.mp3", {"title": "From the file", "artist": "Someone"})
        C._names.update(stem={})
        self.assertEqual({i["id"]: i["title"] for i in self.ask()[1]["items"]}["s1"], "From the file")
        self.assertEqual([i["id"] for i in self.ask(q="someone")[1]["items"]], ["s1"])

    def test_the_row_about_older_covers(self):
        self.song("w1")
        self.painted("w1")
        wants = {"n": 1, "todo": ["w1"], "ok": [], "held": []}
        self.assertEqual(self.ask()[1]["older"], dict(wants, auto=False))       # "Use all" is there while new ones wait for a yes too
        S.save({"hold_ai_for_review": False})
        self.assertEqual(self.ask()[1]["older"], dict(wants, auto=True))
        code, r = self.ask("measure", ids=["w1"])
        self.assertEqual((code, r["older"]), (200, {"n": 1, "todo": [], "ok": ["w1"], "held": [], "auto": True}))
        self.assertEqual(self.ask("measure")[0], 400)
        with mock.patch("sonomill.covers.vision.model_name", return_value=""):
            self.assertEqual(self.P.get()["data"]["older"]["ok"], ["w1"])
        self.painted("w2")                                                      # made since the switch: not one of the older ones
        V.decide(["w1"], "approve", self.cov, self.lib)
        self.assertIsNone(self.ask()[1]["older"])

    def test_use_all_covers_everything_that_waits_but_what_an_admin_flagged(self):
        for vid, img in (("w1", CLEAN), ("w2", LINED), ("w3", CLEAN)):
            self.song(vid)
            self.painted(vid, img)
        r = self.ask("flag", ids=["w3"], issue="odd_faces")[1]
        self.assertEqual((r["counts"]["status"]["review"], r["counts"]["status"]["flagged"], r["older"]["n"]), (2, 1, 2))
        r = self.ask("measure", ids=r["older"]["todo"])[1]["older"]
        self.assertEqual((r["todo"], r["ok"], r["held"], r["auto"]), ([], ["w1"], ["w2"], False))
        self.assertEqual(self.ask(status="flagged")[1]["all_ids"], ["w3"])
        self.assertEqual(sorted(self.ask(status="review")[1]["all_ids"]), ["w1", "w2"])
        r = self.ask("flag", ids=["w3"], issue=None, undo=True)[1]              # Undo on the page
        self.assertEqual((r["counts"]["status"].get("flagged", 0), r["older"]["n"]), (0, 3))

    def test_pictures_of_covers_the_ai_never_saw(self):
        for which in ("backup", "now", "orig"):
            self.assertTrue(V.thumb("s1", which, 256, self.cov, lib=self.lib), which)
        C.undo("s1", self.cov, self.lib)
        self.assertTrue(V.thumb("s1", "undone", 256, self.cov, lib=self.lib))

    def test_the_page_script(self):
        js = (ROOT / "dashboard/static/app/js/pages/coverreview.js").read_text(encoding="utf-8")
        for name in ("HOW", "TOOK"):                                            # its words in the song, and taken out
            words = js.split("const %s = {" % name)[1].split("};")[0]
            self.assertEqual(set(re.findall(r"(\w+): '", words)), {"ai", "crop", "fill", "official", "found", "earlier"}, name)
        self.assertEqual(set(re.findall(r"\['(\w*)', '[^']*'\]", js.split("const HOWS = ")[1].split("\n")[0])), {"", *C.GROUPS})


if __name__ == "__main__":
    unittest.main()
