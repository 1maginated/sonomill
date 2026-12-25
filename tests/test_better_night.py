r"""Roadmap 55 step 3 (25 Dec 2026): better copies by themselves (sonomill/ops/better_night.py) and its card on Library > File check
(dashboard/panels/better_copies.py). Temp library, made-up listening, no ffmpeg.
    python -m unittest tests.test_better_night -v
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import sonopaths  # noqa: E402
from _fixtures import make_mp3  # noqa: E402
from sonomill.ops import better_copy as BC  # noqa: E402
from sonomill.ops import better_night as N  # noqa: E402
from sonomill.ops import health_fix as HF  # noqa: E402
from sonomill.ops import library_health as LH  # noqa: E402
from tests.test_better_copy_swap import Base, fake_convert, make_flac  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_better_copies_test", ROOT / "dashboard" / "panels" / "better_copies.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

MAIN = str(sonopaths.MAIN_NAME)
SAME = {"verdict": "same", "why": "The same recording from start to end.", "at": None, "match": 0.99}


class Sound:
    """Stands in for same_recording: answers by the better file's name, "same" when it has none."""

    def __init__(self, answers=(), doubts=()):
        self.answers, self.doubts, self.heard = dict(answers), dict(doubts), []

    def compare(self, old, new):
        self.heard.append((Path(old).name, Path(new).name))
        return dict(SAME, **({"verdict": self.answers[Path(new).name], "why": "Heard."} if Path(new).name in self.answers else {}))

    def real_quality(self, path, lossless, seconds):
        return {"doubt": self.doubts.get(Path(path).name, "")}


class Night(Base):
    def setUp(self):
        super().setUp()
        self.config = Path(self.t("nav/config.json"))
        for p in (mock.patch.object(N, "_config_file", lambda: self.config), mock.patch.object(sonopaths, "CONFIG_FILE", str(self.config)),
                  mock.patch.object(BC, "_busy", lambda: False)):
            p.start()
            self.addCleanup(p.stop)
        self.items, self.sound = [], Sound()

    def quality(self, path, reader=None):
        s = str(path).lower()
        big = "big" in Path(s).name
        return {"fmt": "FLAC", "lossless": True, "kbps": 900, "label": "FLAC, lossless"} if s.endswith(".flac") else \
            {"fmt": "MP3", "lossless": False, "kbps": 320 if big else 128, "label": "MP3, %d kbps" % (320 if big else 128)}

    def song(self, key, *better, seconds=2.0, folder=MAIN):
        old = "%s/%s.mp3" % (folder, key)
        (self.lib / folder).mkdir(parents=True, exist_ok=True)
        make_mp3(str(self.lib / old), {"TIT2": "Song " + key, "TPE1": "Artist"}, seconds=seconds)
        paths = [old]
        for name in better:
            rel = "Artist/Album/" + name
            (self.lib / rel).parent.mkdir(parents=True, exist_ok=True)
            make_flac(self.lib / rel, seconds) if rel.endswith(".flac") else make_mp3(str(self.lib / rel), {}, seconds=seconds)
            paths.append(rel)
        self.items.append({"kind": "same_song", "id": "same_song:" + key, "keys": [key], "paths": paths, "detail": "", "fix": "", "fix_text": ""})
        return old

    def report(self):
        items = [dict(i) for i in self.items]
        return {"at": 1, "files": 9, "ignored": 0, "ignored_items": [], "items": items, "counts": {}}

    def go(self, preview=False, **k):
        k.setdefault("held", lambda: None)
        k.setdefault("sleep", lambda s: None)
        swap = k.pop("swap", lambda *a, **b: BC.swap(*a, converter=fake_convert, busy=lambda: False, **b))
        return N.run(self.lib, self.music, self.dig, preview=preview, scan=self.report, sound=self.sound, swap=swap, **k)


class TheRun(Night):
    def test_a_preview_changes_nothing(self):
        old = self.song("aaaaaaaaaaa", "one.flac")
        before = (self.lib / old).read_bytes()
        st = self.go(preview=True)
        self.assertEqual([(r["old"], r["verdict"], r["from"], r["to"]) for r in st["rows"]], [(old, "same", "MP3, 128 kbps", "MP3, 320 kbps")])
        self.assertEqual((self.lib / old).read_bytes(), before)
        self.assertEqual(N.nights(self.dig), [])
        self.assertTrue(N.fresh(N.state(self.dig)))
        self.assertNotIn("running", N.state(self.dig))
        self.assertFalse((self.dig / N.LOCK).exists())

    def test_a_night_swaps_and_both_undos_put_it_back(self):
        olds = [self.song(k * 11, k + ".flac") for k in "abc"]
        before = [(self.lib / o).read_bytes() for o in olds]
        st = self.go()
        self.assertEqual((st["swapped"], st["rows"]), (3, []))
        self.assertTrue(all((self.lib / o).read_bytes() != b for o, b in zip(olds, before)))
        self.assertTrue(all((self.lib / "Artist/Album" / (k + ".flac")).is_file() for k in "abc"))
        night = N.nights(self.dig)[0]
        self.assertEqual((night["swapped"], len(night["songs"])), (3, 3))
        self.assertEqual(HF.recent(self.dig), [])                      # its own list, not Recent fixes
        self.assertEqual(json.loads((self.dig / "library-health.json").read_text(encoding="utf-8"))["counts"]["same_song"], 0)

        one = next(s for s in night["songs"] if s["old"] == olds[0])
        self.assertTrue(HF.undo(one["run"], self.lib, self.dig)["ok"])
        self.assertEqual((self.lib / olds[0]).read_bytes(), before[0])
        self.assertEqual(N.nights(self.dig)[0]["swapped"], 2)
        self.assertEqual(N.undo_night(night["night"], self.lib, self.dig), {"back": 2, "left": []})
        self.assertEqual([(self.lib / o).read_bytes() for o in olds], before)
        self.assertEqual((N.nights(self.dig)[0]["swapped"], self.go()["swapped"]), (0, 0))      # and it never does these again

    def test_the_limit(self):
        for k in "abcde":
            self.song(k * 11, k + ".flac")
        st = self.go(per_night=2)
        self.assertEqual((st["swapped"], len(N.ready(st))), (2, 3))
        self.assertEqual(self.go(per_night=2)["swapped"], 2)
        self.assertEqual(self.go(per_night=2)["swapped"], 1)
        self.assertEqual(self.go(per_night=2)["swapped"], 0)           # swapped songs aren't swapped again

    def test_only_what_sounds_the_same_and_is_really_better(self):
        for k, v in (("a", "unsure"), ("b", "different"), ("c", None)):
            self.song(k * 11, k + ".flac")
            if v:
                self.sound.answers[k + ".flac"] = v
        self.sound.doubts["c.flac"] = "It stops at 16 kHz."
        st = self.go()
        self.assertEqual(st["swapped"], 0)
        self.assertEqual({r["old"][-5]: r["verdict"] for r in st["rows"]}, {"a": "unsure", "b": "different", "c": "doubt"})

    def test_a_clean_version_first_and_the_right_one_second(self):
        old = self.song("aaaaaaaaaaa", "1 clean.flac", "2 explicit.flac")
        self.sound.answers["1 clean.flac"] = "unsure"
        st = self.go(preview=True)
        self.assertEqual((st["rows"][0]["old"], st["rows"][0]["new"], st["rows"][0]["verdict"]), (old, "Artist/Album/2 explicit.flac", "same"))

    def test_the_owners_own_files_are_never_replaced(self):
        self.song("own", "a.flac", folder="My music")                  # both files are the owner's
        self.assertEqual(self.go()["rows"], [])
        self.items = [dict(self.items[0], paths=[MAIN + "/x.flac", "My music/own.mp3"])]        # Sonomill's file is the better one
        make_flac(self.lib / (MAIN) / "x.flac", 2.0) if (self.lib / MAIN).is_dir() else None
        self.assertEqual(self.go()["rows"], [])

    def test_a_close_bitrate_is_left_alone(self):
        self.song("aaaaaaaaaaa", "small.mp3")
        self.assertEqual(self.go(preview=True)["rows"], [])
        self.song("bbbbbbbbbbb", "big.mp3")
        self.assertEqual(len(self.go(preview=True)["rows"]), 1)

    def test_a_pair_is_listened_to_once_until_the_sound_changes(self):
        old = self.song("aaaaaaaaaaa", "a.flac")
        self.go(preview=True)
        from mutagen.id3 import ID3, TXXX
        t = ID3(str(self.lib / old))
        t.add(TXXX(encoding=3, desc="REPLAYGAIN_TRACK_GAIN", text=["-3 dB"]))
        t.save()                                                       # a job wrote a tag: the same sound
        self.go(preview=True)
        self.assertEqual(len(self.sound.heard), 1)
        make_mp3(str(self.lib / old), {}, seconds=2.5)
        self.go(preview=True)
        self.assertEqual(len(self.sound.heard), 2)

    def test_out_of_time_carries_on_the_next_night(self):
        for k in "abc":
            self.song(k * 11, k + ".flac")
        now = [1000.0]

        def tick():
            now[0] += 20
            return now[0]
        st = self.go(preview=True, budget=70, clock=tick)
        self.assertGreater(st["left"], 0)
        self.assertFalse(N.fresh(st, clock=lambda: now[0]))
        heard = len(self.sound.heard)
        st = self.go(preview=True)
        self.assertEqual((st["left"], len(st["rows"]), len(self.sound.heard)), (0, 3, 3))
        self.assertLess(heard, 3)

    def test_storage_guard_tag_jobs_and_the_switch_stop_it(self):
        self.song("aaaaaaaaaaa", "a.flac")
        self.assertIn("drive is full", self.go(held=lambda: "the drive is full")["note"])
        with mock.patch.object(BC, "_busy", lambda: True):
            self.assertIn("writing tags", self.go()["note"])
        self.assertIn("switched off", self.go(still_on=lambda: False)["note"])
        self.assertEqual(N.nights(self.dig), [])
        self.assertEqual(self.go()["swapped"], 1)

    def test_a_swap_that_fails_is_listed_and_the_others_go_on(self):
        self.song("aaaaaaaaaaa", "a.flac")
        self.song("bbbbbbbbbbb", "b.flac")

        def swap(item, *a, **k):
            if item["better"].endswith("a.flac"):
                raise ValueError("ffmpeg isn't installed.")
            return BC.swap(item, *a, converter=fake_convert, busy=lambda: False, **k)
        st = self.go(swap=swap)
        self.assertEqual((st["swapped"], [(r["verdict"], r["why"]) for r in st["rows"]]), (1, [("blocked", "ffmpeg isn't installed.")]))

    def test_one_run_at_a_time_and_a_crash_leaves_no_lock(self):
        lock = N._lock(self.dig)
        with self.assertRaises(N.Busy):
            self.go()
        lock.unlink()
        with mock.patch.object(self, "report", side_effect=RuntimeError("x")), self.assertRaises(RuntimeError):
            self.go()
        self.assertFalse((self.dig / N.LOCK).exists())
        self.assertNotIn("running", N.state(self.dig))

    def test_a_run_that_was_stopped_does_not_block_the_next(self):
        (self.dig / N.LOCK).write_text("4194999", encoding="utf-8")         # no such process
        self.song("aaaaaaaaaaa", "a.flac")
        self.assertEqual(self.go()["swapped"], 1)

    def test_a_slow_scan_still_leaves_time_to_listen(self):
        self.song("aaaaaaaaaaa", "a.flac")
        now = [0.0]
        report = self.report

        def slow():
            now[0] += 9000
            return report()
        with mock.patch.object(self, "report", slow):
            self.assertEqual(self.go(clock=lambda: now[0])["swapped"], 1)

    def test_the_message_goes_out_only_when_something_was_swapped(self):
        from sonomill.ops import health_alerts as A
        with mock.patch.object(A, "send") as send, mock.patch.object(A, "allowed", lambda *a: True), mock.patch.object(A, "targets", dict):
            N.tell(0)
            send.assert_not_called()
            N.tell(1)
            self.assertIn("1 song plays", send.call_args.args[2])

    def test_undone_pairs_outlive_their_record(self):
        old = self.song("aaaaaaaaaaa", "a.flac")
        self.go()
        N.undo_night(N.nights(self.dig)[0]["night"], self.lib, self.dig)
        for f in HF.runs_dir(self.dig).glob("*.json"):
            f.unlink()
        self.assertEqual(BC.undone_pairs(self.dig), {(old.lower(), "artist/album/a.flac")})
        self.assertEqual(self.go()["rows"], [])

    def test_a_song_somebody_put_back_stays_even_with_another_better_file(self):
        self.song("aaaaaaaaaaa", "a.flac", "b.flac")
        self.go()
        self.assertEqual(N.nights(self.dig)[0]["songs"][0]["title"], "Song aaaaaaaaaaa")
        N.undo_night(N.nights(self.dig)[0]["night"], self.lib, self.dig)
        self.assertEqual(self.go()["rows"], [])


class Settings(Night):
    def test_off_until_switched_on(self):
        self.assertEqual(N.settings(), {"on": False, "per_night": 10})
        self.config.write_text(json.dumps({"extras": {"other": True}, "keep": 1}), encoding="utf-8")
        N.save(on=True)
        N.save(per_night=25)
        self.assertEqual(N.settings(), {"on": True, "per_night": 25})
        d = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual((d["keep"], d["extras"]["other"]), (1, True))
        for bad in (0, 51, True, "5"):
            with self.assertRaises(ValueError):
                N.save(per_night=bad)

    def test_the_nightly_command_does_nothing_while_off(self):
        with mock.patch.object(N, "run", side_effect=AssertionError("ran")), mock.patch("builtins.print"):
            self.assertEqual(N.main([]), 0)

    def test_both_night_runs_have_the_step_before_replaygain(self):
        steps = [s for j in json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))["jobs"] if j["name"] == "nightly-digest" for s in j["steps"]]
        names = [s["name"] for s in steps]
        self.assertLess(names.index("better-copies"), names.index("replaygain"))
        s = steps[names.index("better-copies")]
        self.assertEqual((s["when"], s["writes"], s["soft"]), ("extras.better_copies", ["library"], True))
        ps = (ROOT / "run-digest.ps1").read_text(encoding="utf-8")
        self.assertLess(ps.index("sonomill.ops.better_night"), ps.index("sonomill.audio.replaygain_scan --nightly"))


class Asked(Exception):
    pass


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        if not body.get("confirmed"):
            raise Asked(sentence)

    def log(self, m):
        self.logs.append(m)


class Card(Night):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(P.c, "DIGEST", str(self.dig)), mock.patch.object(P.c, "LIB", str(self.lib)),
                  mock.patch.object(P, "_look", lambda ctx: self.looks.append(1))):
            p.start()
            self.addCleanup(p.stop)
        self.looks, self.ctx = [], Ctx()

    def test_switching_on_without_a_list_makes_the_list_first(self):
        code, r = P.act("switch", {"on": True, "confirmed": True}, self.ctx)
        self.assertEqual((code, self.looks, N.settings()["on"]), (200, [1], False))
        self.assertIn("Nothing is changed", r["message"])

    def test_switching_on_asks_and_says_how_many(self):
        self.song("aaaaaaaaaaa", "a.flac")
        self.go(preview=True)
        with self.assertRaises(Asked) as e:
            P.act("switch", {"on": True}, self.ctx)
        self.assertIn("1 song is ready now", str(e.exception))
        self.assertFalse(N.settings()["on"])
        P.act("switch", {"on": True, "confirmed": True}, self.ctx)
        self.assertTrue(N.settings()["on"])
        self.assertEqual(P.act("switch", {"on": False}, self.ctx)[0], 200)      # off never asks
        self.assertFalse(N.settings()["on"])

    def test_the_card_and_its_undos(self):
        old = self.song("aaaaaaaaaaa", "a.flac")
        other = self.song("bbbbbbbbbbb", "b.flac")
        before = (self.lib / old).read_bytes()
        self.go()
        d = P.get()["data"]
        self.assertEqual((d["on"], d["total"], d["nights"][0]["swapped"]), (False, 0, 2))
        run = next(s["run"] for s in d["nights"][0]["songs"] if s["old"] == old)
        with self.assertRaises(Asked):
            P.act("undo", {"run": run}, self.ctx)
        self.assertEqual(P.act("undo", {"run": run, "confirmed": True}, self.ctx)[0], 200)
        self.assertEqual((self.lib / old).read_bytes(), before)
        self.assertEqual(P.act("undo", {"run": run, "confirmed": True}, self.ctx)[0], 404)
        night = d["nights"][0]["night"]
        with self.assertRaises(Asked) as e:
            P.act("undo_night", {"night": night}, self.ctx)
        self.assertIn("1 song back", str(e.exception))
        P.act("undo_night", {"night": night, "confirmed": True}, self.ctx)
        P._undo["t"].join(20)
        self.assertEqual(P.get()["data"]["undo_note"], "1 old file is back.")
        self.assertEqual({s["old"]: s["status"] for s in P.get()["data"]["nights"][0]["songs"]}, {old: "undone", other: "undone"})
        self.assertEqual(P.act("undo_night", {"night": night, "confirmed": True}, self.ctx)[0], 404)

    def test_the_limit(self):
        self.assertEqual(P.act("limit", {"n": 25}, self.ctx)[0], 200)
        self.assertEqual(P.get()["data"]["per_night"], 25)
        self.assertEqual(P.act("limit", {"n": 1000}, self.ctx)[0], 400)
        self.assertEqual(P.act("limit", {}, self.ctx)[0], 400)


if __name__ == "__main__":
    unittest.main()
