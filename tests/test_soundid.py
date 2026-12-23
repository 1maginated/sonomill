r"""Recognise songs by their sound (roadmap 48e step 1, sonomill/tags/soundid.py). Read-only report.

No fpcalc, no network, no mutagen: fpcalc, AcoustID and the tag reader are fakes. Covered: which songs need a look,
choosing AcoustID's surest recording (score, length, album), the report and its reasons, the per-file cache, the limit,
a refused key, and that nothing but the fingerprint and length is sent.
"""
import json, os, shutil, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sonomill.tags import soundid as sid  # noqa: E402

T0 = 1797552000


def rec(rid, title, artist, dur=200, groups=()):
    return {"id": rid, "title": title, "duration": dur, "artists": [{"name": artist}],
            "releasegroups": [dict(g) for g in groups]}


class NeedsIdTest(unittest.TestCase):
    def test_placeholders(self):
        for title, artist in [("", "A"), ("Song", ""), ("Track 01", "A"), ("Song", "Unknown Artist"), ("07", "A"),
                              ("untitled", "A"), ("my file", "A")]:
            self.assertTrue(sid.needs_id("/m/my file.mp3", {"title": title, "artist": artist}), (title, artist))
        self.assertFalse(sid.needs_id("/m/01 x.mp3", {"title": "Teardrop", "artist": "Massive Attack"}))
        self.assertFalse(sid.needs_id("/m/x.mp3", {"title": "Track 10 Blues", "artist": "Band"}))


class BestTest(unittest.TestCase):
    def test_surest_recording_with_album(self):
        results = [
            {"score": 0.6, "recordings": [rec("low", "Wrong", "Nobody")]},
            {"score": 0.97, "recordings": [
                rec("r-single", "Teardrop", "Massive Attack", 330, [{"title": "Teardrop", "type": "Single"}]),
                rec("r-album", "Teardrop", "Massive Attack", 331, [{"title": "Mezzanine", "type": "Album"},
                                                                   {"title": "Hits", "type": "Album", "secondarytypes": ["Compilation"]}]),
            ]},
        ]
        got = sid.best(results, 330.4)
        self.assertEqual(got, {"title": "Teardrop", "artist": "Massive Attack", "album": "Mezzanine", "recording": "r-album",
                               "score": 0.97})

    def test_too_unsure_or_wrong_length(self):
        self.assertIsNone(sid.best([{"score": 0.7, "recordings": [rec("x", "A", "B")]}], 200))
        self.assertIsNone(sid.best([{"score": 0.95, "recordings": [rec("x", "A", "B", 260)]}], 200))
        self.assertIsNone(sid.best([{"score": 0.95, "recordings": [{"id": "x", "title": "A", "artists": []}]}], 200))

    def test_joined_artists(self):
        r = {"id": "x", "title": "Song", "duration": 0,
             "artists": [{"name": "A", "joinphrase": " feat. "}, {"name": "B"}], "releasegroups": []}
        self.assertEqual(sid.best([{"score": 0.9, "recordings": [r]}], 200)["artist"], "A feat. B")


    def test_other_titles_for_the_same_sound(self):
        got = sid.best([{"score": 0.95, "recordings": [rec("a", "505", "Arctic Monkeys"), rec("b", "505 (Live)", "Arctic Monkeys"),
                                                       rec("c", "Red Right Hand", "Arctic Monkeys", 200, [{"title": "X", "type": "Album"}])]},
                        {"score": 0.5, "recordings": [rec("d", "Too unsure to count", "Nobody")]}], 200)
        self.assertEqual((got["title"], got["also"]), ("Red Right Hand", ["505"]))


class DoubtTest(unittest.TestCase):
    """22 Dec 2026: Recognise offered "Red Right Hand" for a file tagged "505" as if it were sure."""

    def doubt(self, title, artist, found_title, found_artist, path="/m/dQw4w9WgXcQ.mp3", **found):
        return sid.doubt(path, {"title": title, "artist": artist}, dict({"title": found_title, "artist": found_artist}, **found))

    def test_the_files_own_words_speak_against_it(self):
        self.assertIn('called "505"', self.doubt("505", "Arctic Monkeys", "Red Right Hand", "Arctic Monkeys"))
        self.assertIn("another artist", self.doubt("", "Arctic Monkeys", "Red Right Hand", "Nick Cave"))
        self.assertIn("another title", self.doubt("Arctic Monkeys - 505", "", "Red Right Hand", "Arctic Monkeys",
                                                  path="/m/Arctic Monkeys - 505.mp3"))
        self.assertIn('also knows this sound as "505"', self.doubt("", "", "Red Right Hand", "Arctic Monkeys", also=["505"]))

    def test_nothing_against_it(self):
        for args in (("505", "Arctic Monkeys", "505", "Arctic Monkeys"), ("Track 01", "", "Teardrop", "Massive Attack"),
                     ("01", "Massive Attack", "Teardrop", "Massive Attack"), ("dQw4w9WgXcQ", "", "Teardrop", "Massive Attack"),
                     ("7", "", "Teardrop", "Massive Attack"), ("", "Beyonce", "Halo", "Beyonc\u00e9 feat. Someone")):
            self.assertEqual(self.doubt(*args), "", args)
        self.assertEqual(self.doubt("Massive Attack - Teardrop", "", "Teardrop", "Massive Attack",
                                    path="/m/Massive Attack - Teardrop.mp3"), "")


class FakeRun:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        name = Path(cmd[-1]).name
        out = "" if "broken" in name else json.dumps({"duration": 200.2, "fingerprint": "FP-" + name})

        class R:
            stdout = out
        return R()


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-sid-"))
        self.lib, self.digest = self.tmp / "lib", self.tmp / "digest"
        self.tags = {"Track 01.mp3": {"title": "Track 01", "artist": ""}, "known.flac": {"title": "Teardrop", "artist": "MA"},
                     "mystery.m4a": {"title": "", "artist": ""}, "broken.mp3": {"title": "", "artist": ""},
                     "nomatch.ogg": {"title": "untitled", "artist": "x"}}
        self.files = []
        for name in self.tags:
            p = self.lib / "Own" / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"audio")
            self.files.append(p)
        self.posts = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def post(self, url, form):
        self.posts.append(form)
        if form["fingerprint"] == "FP-nomatch.ogg":
            return {"status": "ok", "results": []}
        title = "Found " + form["fingerprint"][3:]
        return {"status": "ok", "results": [{"score": 0.93, "recordings": [rec("rid", title, "Artist", 201,
                                                                              [{"title": "LP", "type": "Album"}])]}]}

    def scan(self, **kw):
        args = dict(exe="fpcalc", key="KEY", files=self.files, read=lambda p: self.tags[p.name], run=FakeRun(),
                    post=self.post, sleep=lambda s: None, now=T0, log=lambda *a: None)
        args.update(kw)
        return sid.scan(self.lib, self.digest, **args)

    def test_report(self):
        rep = self.scan()
        self.assertEqual(rep["checked"], 4)
        self.assertEqual(rep["suggested"], 2)
        self.assertEqual(rep["skipped"], {"tags_fine": 1, "unreadable": 0, "no_fingerprint": 1, "no_match": 1, "waiting": 0,
                                          "dismissed": 0})
        self.assertEqual([i["path"] for i in rep["items"]], ["Own/mystery.m4a", "Own/Track 01.mp3"])
        self.assertEqual(rep["items"][1]["found"]["title"], "Found Track 01.mp3")
        self.assertEqual(rep["items"][1]["now"], {"title": "Track 01", "artist": ""})
        on_disk = json.loads((self.digest / "sound-id.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["suggested"], 2)
        for form in self.posts:                               # only the fingerprint and length leave the server
            self.assertEqual(set(form), {"client", "duration", "fingerprint", "meta", "format"})
            self.assertEqual(form["duration"], 200)

    def test_cache_and_limit(self):
        rep = self.scan(limit=2)
        self.assertEqual((rep["checked"], rep["skipped"]["waiting"]), (2, 2))
        n = len(self.posts)
        rep = self.scan(limit=10)
        self.assertEqual(rep["checked"], 2)                   # the first two came from the cache
        self.assertEqual(rep["suggested"], 2)
        rep = self.scan()
        self.assertEqual(rep["checked"], 0)
        self.assertGreater(len(self.posts), n)
        os.utime(self.files[0], (T0 + 99, T0 + 99))           # a changed file is looked at again
        self.assertEqual(self.scan()["checked"], 1)

    def test_missing_tools(self):
        self.assertIn("fpcalc", self.scan(exe="")["problem"])
        rep = self.scan(key="")
        self.assertIn("AcoustID key", rep["problem"])
        self.assertEqual((rep["checked"], self.posts), (0, []))

    def test_refused_key_stops(self):
        rep = self.scan(post=lambda u, f: {"status": "error", "error": {"code": 4, "message": "invalid API key"}})
        self.assertIn("refused the key", rep["problem"])
        self.assertEqual(rep["suggested"], 0)

    def test_failed_lookup_waits(self):
        def down(u, f):
            raise OSError("offline")
        rep = self.scan(post=down)
        self.assertEqual(rep["skipped"]["waiting"], 3)
        self.assertFalse((self.digest / "sound-id-cache.json").exists() and
                         any("found" in v for v in json.loads((self.digest / "sound-id-cache.json").read_text()).values()))


if __name__ == "__main__":
    unittest.main()
