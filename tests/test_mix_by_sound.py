r"""Roadmap 48i step 4 (22 Dec 2026): the parts of a video mix that no chapter names are recognised by their sound
(sonomill/tags/mixid.py) and count like named chapters (sonomill/listening/mixsongs.py).
    python -m unittest tests.test_mix_by_sound -v
"""
import importlib.util
import json
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _fixtures import TempCase  # noqa: E402
from sonomill.listening import mixsongs  # noqa: E402
from sonomill.tags import mixid, soundid  # noqa: E402

SILENCES = "silence_start: 180.5\nsilence_end: 182 | silence_duration: 1.5\nsilence_start: 400\nsilence_end: 403.5\n" \
           "silence_start: 430\nsilence_end: 431\nsilence_start: 640\n"


def answer(title, artist, seconds, score=0.95):
    return {"status": "ok", "results": [{"score": score, "recordings": [{"id": "r-" + title, "title": title, "duration": seconds,
                                                                        "artists": [{"name": artist}]}]}]}


class Tools:
    """ffmpeg and fpcalc stand-ins: silencedetect prints SILENCES, a cut writes a file, fpcalc prints a fingerprint of the cut."""
    def __init__(self):
        self.cuts, self.silence_runs = [], 0

    def __call__(self, cmd, **kw):
        if "-json" in cmd:
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({"duration": 120, "fingerprint": "FP%d" % len(self.cuts)}))
        if "null" in cmd:
            self.silence_runs += 1
            return types.SimpleNamespace(returncode=0, stderr=SILENCES)
        self.cuts.append((cmd[cmd.index("-ss") + 1], cmd[cmd.index("-t") + 1]))
        return types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")


class Parts(unittest.TestCase):
    def test_cut_at_the_silences(self):
        self.assertEqual(mixid.between_silences("x", 650, run=Tools()), [(0.0, 180.5), (182.0, 400.0), (403.5, 430.0), (431.0, 640.0)])

    def test_only_unnamed_parts_as_long_as_a_song(self):
        item = {"seconds": 3000, "chapters": [[0, "Intro"], [30, "A - One"], [230, "Track 2"], [450, "03"], [2000, "ID - ID"]]}
        self.assertEqual(mixid.unnamed_parts(item, "x", run=Tools()), [(230.0, 450.0)])          # 30 s, 1,550 s and 1,000 s are no songs
        self.assertEqual(mixid.unnamed_parts({"seconds": 650, "chapters": []}, "x", run=Tools()), [(0.0, 180.5), (182.0, 400.0), (431.0, 640.0)])

    def test_a_mix_with_no_silence_has_no_parts(self):
        quiet = lambda cmd, **kw: types.SimpleNamespace(returncode=0, stderr="")
        self.assertEqual(mixid.unnamed_parts({"seconds": 800, "chapters": []}, "x", run=quiet), [])


class Scan(TempCase):
    def setUp(self):
        super().setUp()
        self.lib, self.dig = Path(self.t("lib")), Path(self.t("digest"))
        self.lib.mkdir()
        self.dig.mkdir()
        for n in ("a.mp3", "b.mp3"):
            (self.lib / n).write_bytes(b"x")
        self.items = {"a": {"title": "Named mix", "seconds": 700, "path": "a.mp3", "chapters": [[0, "Xen - One"], [200, "Track 2"], [410, "Yell - Three"]]},
                      "b": {"title": "Plain mix", "seconds": 650, "path": "b.mp3", "chapters": []},
                      "c": {"title": "Gone", "seconds": 650, "path": "gone.mp3", "chapters": []},
                      "d": {"title": "Older file", "seconds": 650, "chapters": []}}
        self.tools, self.asked = Tools(), []
        for p in (mock.patch.object(soundid, "user_key", return_value="mine"), mock.patch.object(mixid, "_ffmpeg", return_value="ffmpeg")):
            p.start()
            self.addCleanup(p.stop)

    def post(self, url, form):
        self.asked.append((form["duration"], form["user"]))
        return {210: answer("Two", "Xan", 208), 180: answer("First", "Yon", 181), 218: answer("Wrong length", "Zed", 300)}.get(
            form["duration"], {"status": "ok", "results": []})

    def scan(self, **kw):
        kw = {"items": self.items, "exe": "fpcalc", "key": "k", "run": self.tools, "post": self.post, "sleep": lambda s: None,
              "now": 1000, "log": lambda *_: None, **kw}
        return mixid.scan(self.lib, self.dig, **kw)

    def names(self, d):
        return {k: [(p["start"], p.get("title") or p.get("none")) for p in v["parts"]] for k, v in d["items"].items()}

    def test_names_what_acoustid_knows_with_the_parts_own_length(self):
        d = self.scan()
        self.assertEqual(self.names(d), {"a": [(200.0, "Two")], "b": [(0.0, "First"), (182.0, "no_match"), (431.0, "no_match")]})
        self.assertEqual(self.asked, [(210, "mine"), (180, "mine"), (218, "mine"), (209, "mine")])
        self.assertEqual(self.tools.cuts[0], ("200.00", "120.00"))
        self.assertEqual(json.loads((self.dig / "mix-found.json").read_text(encoding="utf-8")), d)

    def test_a_part_is_asked_about_once_and_again_after_90_days(self):
        self.scan()
        n = len(self.asked)
        self.scan(now=2000)
        self.assertEqual((len(self.asked), self.tools.silence_runs), (n, 1))
        self.scan(now=1000 + mixid.AGAIN_S)
        self.assertEqual(len(self.asked), n + 2)                      # the two unknown ones; the names stay
        (self.lib / "a.mp3").write_bytes(b"another file")
        self.scan(now=1001 + mixid.AGAIN_S)
        self.assertEqual(self.asked[-1], (210, "mine"))

    def test_the_limit_and_what_is_left_comes_next_time(self):
        self.scan(limit=2)
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(self.names(self.scan(now=1001))["b"], [(0.0, "First"), (182.0, "no_match"), (431.0, "no_match")])
        self.assertEqual(len(self.asked), 4)

    def test_problems_are_said_and_keep_what_was_found(self):
        self.scan()
        self.assertEqual(self.scan(exe="")["problem"], soundid.NO_HELPER)
        self.assertEqual(self.scan(key="")["problem"], soundid.NO_KEY)
        refuse = lambda url, form: {"status": "error", "error": {"code": 21, "message": "user key"}}
        d = self.scan(now=1000 + mixid.AGAIN_S, post=refuse)
        self.assertEqual(d["problem"], soundid.NO_USER_KEY)
        self.assertEqual(self.names(d)["a"], [(200.0, "Two")])
        self.assertEqual(self.names(d)["b"][1], (182.0, "no_match"))

        def missing(cmd, **kw):
            raise FileNotFoundError(cmd[0])
        self.assertEqual(self.scan(now=5000 + mixid.AGAIN_S, run=missing)["problem"], mixid.NO_FFMPEG)
        self.assertEqual(self.names(mixid.load(self.dig))["a"], [(200.0, "Two")])

    def test_a_failed_lookup_is_tried_again(self):
        def down(url, form):
            raise OSError("no net")
        d = self.scan(post=down)
        self.assertEqual(self.names(d)["a"], [(200.0, None)])
        self.assertEqual(self.names(self.scan(now=1001))["a"], [(200.0, "Two")])

    def test_what_was_found_counts_like_a_chapter(self):
        self.scan()
        (self.dig / "mix-chapters.json").write_text(json.dumps({"items": self.items}), encoding="utf-8")
        self.assertEqual(mixsongs.heard_names(self.dig / "mix-chapters.json")["a"], [[200.0, 410.0, "Xan", "Two"]])
        a = dict(self.items["a"], found=[[200.0, 410.0, "Xan", "Two"], [100.0, 180.0, "No", "Overlap"]])
        self.assertEqual(mixsongs.segments(a), [(0.0, 200.0, "Xen", "One"), (200.0, 410.0, "Xan", "Two"), (410.0, 700.0, "Yell", "Three")])
        self.assertEqual(mixsongs.segments(dict(self.items["b"], found=[[0.0, 180.5, "Yon", "First"]])), [(0.0, 180.5, "Yon", "First")])

    def test_the_report_for_the_page(self):
        self.scan()
        r = mixid.report(self.dig, items={k: self.items[k] for k in ("a", "b")})
        self.assertEqual(r["ready"], 2)
        self.assertEqual(mixid.report(self.dig, items={"d": self.items["d"]})["ready"], 0)      # until the next nightly mix-detect
        self.assertEqual((r["mixes"], r["parts"], r["named"], r["at"], r["problem"]), (2, 4, 2, 1000, ""))
        self.assertEqual(r["items"], [{"title": "Named mix", "songs": [{"start": 200.0, "artist": "Xan", "title": "Two"}]},
                                      {"title": "Plain mix", "songs": [{"start": 0.0, "artist": "Yon", "title": "First"}]}])
        self.assertEqual(mixid.report(self.dig, items={})["items"], [])      # a file marked as talk since is no longer shown


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class RealFfmpeg(TempCase):
    def test_silences_and_a_cut(self):
        f = self.t("mix.wav")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=440:d=70", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=3",
                        "-f", "lavfi", "-i", "sine=660:d=80", "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1", f], check=True, timeout=60)
        (a, b), (c, d) = mixid.unnamed_parts({"seconds": 153, "chapters": []}, f)
        for got, want in ((a, 0), (b, 70), (c, 73), (d, 153)):
            self.assertAlmostEqual(got, want, delta=0.3)
        seen = []

        def fpcalc(cmd, **kw):
            if "-json" not in cmd:
                return subprocess.run(cmd, **kw)
            import wave
            with wave.open(cmd[-1]) as w:
                seen.append((w.getnchannels(), w.getframerate(), round(w.getnframes() / w.getframerate())))
            return types.SimpleNamespace(stdout='{"duration": 80, "fingerprint": "F"}')
        self.assertEqual(mixid.part_fingerprint(f, c, d - c, "fpcalc", run=fpcalc), "F")
        self.assertEqual(seen, [(1, 11025, 80)])


class Page(TempCase):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("panel_sound_id_mixes", ROOT / "dashboard" / "panels" / "sound_id.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)
        p = mock.patch.object(self.P, "_digest", return_value=Path(self.t("digest")))
        p.start()
        self.addCleanup(p.stop)

    def test_the_button_starts_the_mix_scan_and_one_job_runs_at_a_time(self):
        ctx = types.SimpleNamespace(log=lambda *_: None)
        proc = types.SimpleNamespace(poll=lambda: None)
        with mock.patch.object(self.P.subprocess, "Popen", return_value=proc) as popen:
            self.assertEqual(self.P.act("mixes", {}, ctx)[0], 200)
            self.assertEqual(popen.call_args[0][0][1:], ["-m", "sonomill.tags.mixid", "scan"])
            self.assertEqual(self.P.act("scan", {}, ctx)[0], 409)
            self.assertEqual(self.P.act("mixes", {}, ctx)[0], 409)
        with mock.patch.object(mixid, "report", return_value={"mixes": 1, "at": None, "problem": "", "parts": 0, "named": 0, "items": []}):
            d = self.P.get()["data"]
        self.assertEqual((d["job"], d["mixes"]["mixes"]), ("mixes", 1))


if __name__ == "__main__":
    unittest.main()
