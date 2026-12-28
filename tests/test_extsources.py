r"""extsources.py (30 Nov 2026, section A): SoundCloud and Bandcamp sources.

Everything runs in temporary folders with a stub yt-dlp, a fake MusicBrainz and a fake bandcampsync: no network, no
library, no real config. Covered: link detection and secret-token scrubbing; the switches (defaults, config block, env
vars, bad values, the published example); Go+ preview rejection and the stream-copy switches; title / artist fields;
source tags and MBIDs on an MP3; MusicBrainz matching (confident, doubtful, cache, the shared gate); fetch end to end into
the quarantine (preview skipped, short file rejected, no second download); promote (dry run, apply, no overwrite);
bandcampsync purchases (off by default, arguments, tagging).
"""
import json, os, shutil, sys, tempfile, time, unittest, urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script, make_mp3, tags  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

STUB = r'''
import json, os, shutil, sys
plan = json.load(open(os.environ["STUB_PLAN"], encoding="utf-8"))
a = sys.argv[1:]
with open(os.environ["STUB_PLAN"] + ".calls", "a", encoding="utf-8") as f:
    f.write(json.dumps(a) + "\n")
if "-J" in a:
    if a[-1].startswith("ytsearch"):
        print(json.dumps({"entries": plan.get("search", [])})); sys.exit(0)
    print(json.dumps(plan["probe"])); sys.exit(0)
out = a[a.index("-o") + 1]
url = a[-1]
src = plan["files"].get(url)
if src:
    shutil.copy(src, out.replace("%(ext)s", "mp3"))
    sys.exit(0)
print("ERROR: stub has no file for " + url); sys.exit(1)
'''


def sc_info(ident, title, uploader, duration, formats, url=None):
    return {"id": ident, "title": title, "uploader": uploader, "duration": duration, "license": "cc-by",
            "webpage_url": url or "https://soundcloud.com/x/%s" % ident, "formats": formats}


PREVIEW = [{"format_id": "hls_mp3_128_preview", "acodec": "mp3", "abr": 128, "preference": -10}]
STREAMS = [{"format_id": "hls_aac_96k", "acodec": "mp4a", "abr": 96}, {"format_id": "hls_aac_160k", "acodec": "mp4a", "abr": 160}]
ORIGINAL = [{"format_id": "download", "vcodec": "none"}]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-ext-"))
        self.env = mock.patch.dict(os.environ, {"SONO_MB_CACHE": str(self.tmp / "mb.sqlite")})
        self.env.start()
        for k in list(os.environ):
            if k.startswith("SONO_SOURCES_"):
                os.environ.pop(k)
        self.es = load_script("sonomill/fetch/extsources.py", "extsources_under_test")
        self.es.CONFIG = self.tmp / "config.json"
        self.write({"quarantine": str(self.tmp / "incoming"), "promote_to": str(self.tmp / "lib" / "Sources")})
        self.es._sleep = lambda s: None
        self.calls = []
        self.answers = {}
        self.es._http_get = self.fake_http
        self.es._http_bytes = self.no_picture
        self.lines = []
        self.log = self.lines.append

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def no_picture(self, url, timeout=30):
        raise OSError("404 " + url)

    def write(self, block):
        self.es.CONFIG.write_text(json.dumps({"sources": block}), encoding="utf-8")

    def fake_http(self, url, ua):
        self.calls.append((url, ua))
        for needle, body in self.answers.items():
            if needle in url:
                return json.dumps(body)
        return json.dumps({"recordings": []})


class LinksAndSwitches(Base):
    def test_detect(self):
        d = self.es.detect
        self.assertEqual(d("https://soundcloud.com/a/b"), "soundcloud")
        self.assertEqual(d("https://m.soundcloud.com/a/b"), "soundcloud")
        self.assertEqual(d("https://on.soundcloud.com/xyz"), "soundcloud")
        self.assertEqual(d("https://artist.bandcamp.com/album/x"), "bandcamp")
        self.assertIsNone(d("https://www.youtube.com/watch?v=abc"))
        self.assertIsNone(d("https://notsoundcloud.com/a"))
        self.assertIsNone(d("not a link"))

    def test_public_url_drops_secret_token(self):
        self.assertEqual(self.es.public_url("https://soundcloud.com/u/track/s-8Pjrp"), "https://soundcloud.com/u/track")
        self.assertEqual(self.es.public_url("https://api.soundcloud.com/tracks/1?secret_token=s-1"),
                         "https://api.soundcloud.com/tracks/1")

    def test_defaults_when_block_absent(self):
        self.es.CONFIG.write_text("{}", encoding="utf-8")
        c = self.es.settings()
        self.assertTrue(c["soundcloud"] and c["bandcamp"] and c["musicbrainz_match"])
        self.assertTrue(c["soundcloud_allow_streams"] and c["bandcamp_allow_streams"])     # like YouTube (owner, 30 Nov)
        self.assertFalse(c["bandcamp_purchases"])

    def test_config_block_and_env_override(self):
        self.write({"soundcloud": False, "audio_format": "keep"})
        self.assertFalse(self.es.settings()["soundcloud"])
        self.assertEqual(self.es.settings()["audio_format"], "keep")
        with mock.patch.dict(os.environ, {"SONO_SOURCES_SOUNDCLOUD": "on"}):
            self.assertTrue(self.es.settings()["soundcloud"])

    def test_bad_values_fall_back(self):
        self.write({"soundcloud": "maybe", "audio_format": "wav", "unknown": 1})
        c = self.es.settings()
        self.assertTrue(c["soundcloud"])
        self.assertEqual(c["audio_format"], "mp3")
        self.es.CONFIG.write_text("{broken", encoding="utf-8")
        self.assertEqual(self.es.settings(), self.es.SOURCE_DEFAULTS)

    def test_switched_off_source_fetches_nothing(self):
        self.write({"bandcamp": False, "quarantine": str(self.tmp / "incoming")})
        with mock.patch.object(self.es, "probe") as p:
            self.assertEqual(self.es.fetch("https://a.bandcamp.com/track/x", log=self.log), 3)
            p.assert_not_called()

    def test_example_config_lists_every_switch(self):
        p = ROOT / "config.example.json"
        if not p.exists():
            p = ROOT / "docs" / "public" / "config.example.json"
        ex = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(set(self.es.SOURCE_DEFAULTS), {k for k in ex["sources"] if not k.startswith("_")})


class Guards(Base):
    def cfg(self, **kw):
        c = dict(self.es.SOURCE_DEFAULTS); c.update(kw); return c

    def test_preview_only_is_rejected_even_with_streams_on(self):
        v = self.es.check_entry("soundcloud", sc_info("1", "t", "u", 200, PREVIEW), self.cfg(), allow_streams=True)
        self.assertFalse(v["ok"]); self.assertEqual(v["kind"], "preview")

    def test_preview_never_chosen_among_streams(self):
        v = self.es.check_entry("soundcloud", sc_info("1", "t", "u", 200, PREVIEW + STREAMS), self.cfg(soundcloud_allow_streams=True))
        self.assertTrue(v["ok"])
        self.assertNotIn("preview", v["format"])
        self.assertEqual(v["format"].split("/")[0], "hls_aac_160k")

    def test_stream_copy_by_default_and_switch_off(self):
        v = self.es.check_entry("soundcloud", sc_info("1", "t", "u", 200, STREAMS), self.cfg())
        self.assertTrue(v["ok"]); self.assertEqual(v["kind"], "stream")
        v = self.es.check_entry("soundcloud", sc_info("1", "t", "u", 200, STREAMS), self.cfg(soundcloud_allow_streams=False))
        self.assertFalse(v["ok"]); self.assertIn("soundcloud_allow_streams", v["why"])
        v = self.es.check_entry("soundcloud", sc_info("1", "t", "u", 200, STREAMS), self.cfg(soundcloud_allow_streams=False),
                                allow_streams=True)
        self.assertTrue(v["ok"])

    def test_original_file_preferred(self):
        v = self.es.check_entry("soundcloud", sc_info("1", "t", "u", 200, STREAMS + ORIGINAL), self.cfg())
        self.assertEqual((v["ok"], v["format"], v["kind"]), (True, "download", "original"))

    def test_bandcamp_free_vs_stream(self):
        free = {"id": "1", "formats": [{"format_id": "mp3-128", "acodec": "mp3"}, {"format_id": "flac", "acodec": "flac"}]}
        stream = {"id": "2", "formats": [{"format_id": "mp3-128", "acodec": "mp3"}]}
        self.assertEqual(self.es.check_entry("bandcamp", free, self.cfg())["kind"], "free")
        self.assertTrue(self.es.check_entry("bandcamp", stream, self.cfg())["ok"])
        off = self.cfg(bandcamp_allow_streams=False)
        self.assertFalse(self.es.check_entry("bandcamp", stream, off)["ok"])
        self.assertTrue(self.es.check_entry("bandcamp", stream, off, allow_streams=True)["ok"])
        self.assertFalse(self.es.check_entry("bandcamp", {"id": "3", "formats": []}, self.cfg())["ok"])

    def test_too_short(self):
        ts = self.es.too_short
        self.assertTrue(ts(30.0, 215.0))            # a Go+ snippet that slipped through
        self.assertTrue(ts(60.0, 200.0))
        self.assertFalse(ts(198.5, 200.0))
        self.assertFalse(ts(9.9, 9.85))             # a genuinely short track
        self.assertFalse(ts(30.0, None))

    def test_fields(self):
        bc = {"title": "Ann - Ann - Song", "artist": "Ann", "track": "Ann - Song", "album": None, "uploader": "Ann"}
        f = self.es.fields_for("bandcamp", bc)
        self.assertEqual((f["artist"], f["title"], f["album"], f["original_title"]), ("Ann", "Song", "Song", "Ann - Ann - Song"))
        sc = {"title": "Bea - Night Drive (Official Audio)", "uploader": "Some Label"}
        f = self.es.fields_for("soundcloud", sc)
        self.assertEqual((f["artist"], f["title"], f["uploader"]), ("Bea", "Night Drive", "Some Label"))
        f = self.es.fields_for("soundcloud", {"title": "Ann - Night Rain (Creative Commons/Royalty Free + Download In Description)",
                                              "uploader": "Ann"})
        self.assertEqual((f["artist"], f["title"]), ("Ann", "Night Rain"))
        self.assertIn("Creative Commons", f["original_title"])                  # the raw title stays in the hidden tag
        self.assertEqual(self.es.clean_title("Song | BUY = FREE DOWNLOAD"), "Song")
        self.assertEqual(self.es.clean_title("Night Drive (Biology Remix)"), "Night Drive (Biology Remix)")
        f = self.es.fields_for("soundcloud", {"title": "Night Drive", "uploader": "Bea"})
        self.assertEqual((f["artist"], f["title"]), ("Bea", "Night Drive"))


class Tags(Base):
    def test_source_tags_and_mbids_on_mp3(self):
        p = make_mp3(str(self.tmp / "sc-1.mp3"), {"TIT2": "old"})
        self.es.write_tags(p, {"title": "Song", "artist": "Ann", "album": "Song"},
                           {"SONOMILL_SOURCE": "soundcloud", "SONOMILL_SOURCE_URL": "https://soundcloud.com/a/song",
                            "SONOMILL_LICENSE": ""},
                           {"recording": "rec-1", "artist": "art-1", "release": "rel-1", "release_group": "rg-1"})
        text, _pics = tags(p)
        self.assertEqual(text["TIT2"], ["Song"]); self.assertEqual(text["TPE1"], ["Ann"])
        self.assertEqual(text["TXXX:SONOMILL_SOURCE"], ["soundcloud"])
        self.assertNotIn("TXXX:SONOMILL_LICENSE", text)                 # empty values are not written
        self.assertEqual(text["TXXX:MusicBrainz Album Id"], ["rel-1"])
        self.assertEqual(text["TXXX:MusicBrainz Track Id"], ["rec-1"])
        from mutagen.id3 import ID3
        self.assertEqual(ID3(p).getall("UFID:http://musicbrainz.org")[0].data, b"rec-1")
        self.assertEqual(self.es.read_basic(p)["source"], "soundcloud")


def mb_rec(title, artist, length_ms, score=100):
    return {"id": "rec-" + title, "title": title, "score": score, "length": length_ms,
            "artist-credit": [{"name": artist, "artist": {"id": "art-" + artist, "name": artist}}],
            "releases": [{"id": "rel-b", "title": "B", "status": "Bootleg", "date": "2001"},
                         {"id": "rel-a", "title": "A", "status": "Official", "date": "2010",
                          "release-group": {"id": "rg-a"}}]}


class MusicBrainz(Base):
    def cfg(self):
        return dict(self.es.SOURCE_DEFAULTS)

    def test_confident_match(self):
        self.answers["recording"] = {"recordings": [mb_rec("Song", "Ann", 200000)]}
        m = self.es.mb_match("Song", "Ann", 201.5, self.cfg())
        self.assertEqual(m["status"], "matched")
        self.assertEqual((m["recording"], m["release"], m["release_group"]), ("rec-Song", "rel-a", "rg-a"))
        self.assertTrue(self.calls[0][1].startswith("Sonomill/"))

    def test_wrong_length_or_artist_goes_to_review(self):
        self.answers["recording"] = {"recordings": [mb_rec("Song", "Ann", 320000), mb_rec("Song", "Other", 200000)]}
        m = self.es.mb_match("Song", "Ann", 200, self.cfg())
        self.assertEqual(m["status"], "review"); self.assertEqual(len(m["candidates"]), 2)

    def test_cache_saves_a_second_call(self):
        self.answers["recording"] = {"recordings": [mb_rec("Song", "Ann", 200000)]}
        self.es.mb_match("Song", "Ann", 200, self.cfg())
        self.es.mb_match("Song", "Ann", 200, self.cfg())
        self.assertEqual(len(self.calls), 1)

    def test_gate_spaces_calls(self):
        waits, now = [], [1000.0]
        self.es._clock = lambda: now[0]
        self.es._sleep = lambda s: (waits.append(s), now.__setitem__(0, now[0] + s))
        self.es.mb_get("recording", {"query": "a"}, self.cfg())
        self.es.mb_get("recording", {"query": "b"}, self.cfg())
        self.assertEqual(len(waits), 1)
        self.assertAlmostEqual(waits[0], self.es.MB_INTERVAL, places=3)

    def test_someone_waiting_gets_shorter_waits(self):
        waits, now = [], [1000.0]
        self.es._clock = lambda: now[0]
        self.es._sleep = lambda s: (waits.append(s), now.__setitem__(0, now[0] + s))

        def busy(url, ua):
            raise OSError("503")
        self.es._http_get = busy
        self.assertIn("_error", self.es.mb_get("artist", {"query": "a"}, self.cfg(), waits=self.es.MB_WAITS_SOON))
        self.assertEqual([w for w in waits if w in self.es.MB_WAITS_SOON], [1.5, 2.5])
        self.assertLess(sum(waits), 5)
        self.assertGreaterEqual(min(self.es.MB_WAITS_SOON), self.es.MB_INTERVAL)      # never faster than MusicBrainz allows
        waits.clear()
        self.es.mb_get("artist", {"query": "b"}, self.cfg())
        self.assertEqual([w for w in waits if w in self.es.MB_WAITS], [3, 6])

    def refusing(self, times, after="1"):
        """MusicBrainz as it answered the owner's server on 28 Dec 2026: 503 at once, then an answer. -> the waits, seconds"""
        self.t0 = getattr(self, "t0", 0) + 1000.0                      # each time later than the last, as a real clock
        waits, now, left = [], [self.t0], [times]
        self.es._clock = lambda: now[0]
        self.es._sleep = lambda s: (waits.append(s), now.__setitem__(0, now[0] + s))

        def get(url, ua):
            if left[0]:
                left[0] -= 1
                raise urllib.error.HTTPError(url, 503, "busy", {"Retry-After": after} if after else {}, None)
            return '{"count": 1, "artists": [{"id": "a"}]}'
        self.es._http_get = get
        return waits

    def test_a_busy_musicbrainz_is_asked_more_often(self):
        self.refusing(4)
        self.assertEqual(self.es.mb_get("artist", {"query": "a"}, self.cfg())["count"], 1)
        waits = self.refusing(99)
        self.assertEqual(self.es.mb_get("artist", {"query": "b"}, self.cfg()), {"_error": "HTTPError", "_busy": True})
        self.assertLess(sum(waits), 13)
        waits = self.refusing(99)
        self.es.mb_get("artist", {"query": "c"}, self.cfg(), waits=self.es.MB_WAITS_SOON)         # somebody waits at the page
        self.assertLess(sum(waits), 6)

    def test_it_waits_as_long_as_musicbrainz_asks(self):
        waits = self.refusing(1, after="7")
        self.es.mb_get("artist", {"query": "a"}, self.cfg())
        self.assertIn(7, waits)
        waits = self.refusing(1, after="300")                                                      # not in this run
        self.assertTrue(self.es.mb_get("artist", {"query": "b"}, self.cfg())["_busy"])
        self.assertLess(sum(waits), 2)
        self.refusing(1, after="")
        self.assertEqual(self.es.mb_get("artist", {"query": "c"}, self.cfg())["count"], 1)

    def test_network_error_is_reported_not_raised(self):
        def boom(url, ua):
            raise OSError("down")
        self.es._http_get = boom
        self.assertEqual(self.es.mb_match("Song", "Ann", 200, self.cfg())["status"], "error")


class FetchAndPromote(Base):
    def setUp(self):
        super().setUp()
        stub = self.tmp / "stub" / "yt_dlp_stub.py"
        stub.parent.mkdir()
        stub.write_text(STUB, encoding="utf-8")
        self.es.YTDLP = str(stub)
        self.full = make_mp3(str(self.tmp / "full.mp3"), seconds=6)
        self.cut = make_mp3(str(self.tmp / "cut.mp3"), seconds=1)
        self.plan = self.tmp / "plan.json"
        good = sc_info("11", "Ann - Song", "Ann", 6.0, STREAMS + ORIGINAL, url="https://soundcloud.com/ann/song/s-abc")
        prev = sc_info("12", "Ann - Teaser", "Ann", 180.0, PREVIEW)
        short = sc_info("13", "Ann - Long", "Ann", 200.0, ORIGINAL)
        self.plan.write_text(json.dumps({"probe": {"_type": "playlist", "entries": [good, prev, short]},
                                         "files": {"https://soundcloud.com/ann/song/s-abc": self.full,
                                                   "https://soundcloud.com/x/13": self.cut}}), encoding="utf-8")
        os.environ["STUB_PLAN"] = str(self.plan)
        self.lists = []
        self.es.playlists = lambda **k: self.lists.append(k) or 0
        self.answers["recording"] = {"recordings": [mb_rec("Song", "Ann", 6000)]}
        self.q = self.tmp / "incoming"

    def test_fetch_end_to_end(self):
        self.assertEqual(self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log), 0)
        self.assertTrue((self.q / "sc-11.mp3").exists())
        text, _ = tags(str(self.q / "sc-11.mp3"))
        self.assertEqual(text["TXXX:SONOMILL_SOURCE"], ["soundcloud"])
        self.assertEqual(text["TXXX:SONOMILL_SOURCE_URL"], ["https://soundcloud.com/ann/song"])   # no secret token
        self.assertEqual(text["TXXX:SONOMILL_ORIGINAL_TITLE"], ["Ann - Song"])
        self.assertEqual(text["TXXX:MusicBrainz Track Id"], ["rec-Song"])
        rec = json.loads((self.q / "sc-11.source.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["musicbrainz"]["status"], "matched")
        self.assertFalse(list(self.q.glob("sc-12.*")))                        # the preview was never downloaded
        self.assertTrue((self.q / "rejected" / "sc-13.mp3").exists())          # 1 s file for a 200 s page
        reasons = [json.loads(l)["key"] for l in (self.q / "rejected.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(sorted(reasons), ["sc-12", "sc-13"])
        calls = [json.loads(l) for l in Path(str(self.plan) + ".calls").read_text(encoding="utf-8").splitlines()]
        dl = [c for c in calls if "-J" not in c]
        self.assertTrue(all("--download-archive" in c and "-x" in c for c in dl))
        self.assertEqual(dl[0][dl[0].index("-f") + 1], "download")
        # a second run downloads nothing again
        n = len(calls)
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        calls = Path(str(self.plan) + ".calls").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len([c for c in calls[n:] if "-J" not in json.loads(c)]), 1)   # only the rejected short one retries

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.es.fetch("https://soundcloud.com/ann/sets/x", dry=True, log=self.log), 0)
        self.assertFalse(self.q.exists())
        self.assertTrue(any("would download" in l for l in self.lines))

    def test_promote_dry_run_then_apply(self):
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        dest = self.tmp / "lib" / "Sources" / "SoundCloud" / "sc-11.mp3"
        self.es.promote("all", apply=False, log=self.log)
        self.assertFalse(dest.exists())
        self.es.promote("sc-11", apply=True, log=self.log)
        self.assertTrue(dest.exists())
        self.assertTrue((self.q / "promoted" / "sc-11.source.json").exists())
        self.assertEqual(len(self.lists), 1)                                   # lists refreshed after a real move
        self.assertEqual(self.es.waiting(), [])
        self.lines.clear()
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        self.assertTrue(any("sc-11: already" in l for l in self.lines))

    def test_promote_never_overwrites(self):
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        dest = self.tmp / "lib" / "Sources" / "SoundCloud" / "sc-11.mp3"
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"keep me")
        self.es.promote("sc-11", apply=True, log=self.log)
        self.assertEqual(dest.read_bytes(), b"keep me")
        self.assertTrue((self.q / "sc-11.mp3").exists())


class AutoPromote(FetchAndPromote):
    """The nightly promote step (promote auto): off by default, waits auto_promote_hours, "matched" needs MusicBrainz."""
    def dest(self):
        return self.tmp / "lib" / "Sources" / "SoundCloud" / "sc-11.mp3"

    def cfg(self, **kw):
        blk = {"quarantine": str(self.q), "promote_to": str(self.tmp / "lib" / "Sources")}
        blk.update(kw)
        self.write(blk)

    def test_off_by_default_moves_nothing(self):
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        self.assertEqual(self.es.settings()["auto_promote"], "off")
        self.es.promote_auto(apply=True, log=self.log, now=time.time() + 7 * 86400)
        self.assertFalse(self.dest().exists())
        self.assertEqual(len(self.es.waiting()), 1)

    def test_matched_after_the_wait(self):
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        self.cfg(auto_promote="matched", auto_promote_hours=24)          # a number in config.json works too
        self.es.promote_auto(apply=True, log=self.log, now=time.time() + 3600)
        self.assertFalse(self.dest().exists())
        self.assertTrue(any("waits" in l for l in self.lines))
        self.es.promote_auto(apply=True, log=self.log, now=time.time() + 25 * 3600)
        self.assertTrue(self.dest().exists())
        self.assertEqual(len(self.lists), 1)                                   # lists refreshed once
        self.assertEqual(self.es.waiting(), [])

    def test_matched_mode_keeps_a_doubtful_song(self):
        self.answers["recording"] = {"recordings": []}
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        self.cfg(auto_promote="matched", auto_promote_hours="0")
        self.es.promote_auto(apply=True, log=self.log)
        self.assertFalse(self.dest().exists())
        self.cfg(auto_promote="all", auto_promote_hours="0")
        self.es.promote_auto(apply=True, log=self.log)
        self.assertTrue(self.dest().exists())

    def test_dry_run_and_bad_mode(self):
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        self.cfg(auto_promote="yes please", auto_promote_hours="0")
        self.assertEqual(self.es.settings()["auto_promote"], "off")
        self.cfg(auto_promote="all", auto_promote_hours="0")
        self.es.promote_auto(apply=False, log=self.log)
        self.assertFalse(self.dest().exists())
        self.assertEqual(self.es.main(["promote", "auto", "--apply"]), 0)
        self.assertTrue(self.dest().exists())

    def test_reject_is_never_fetched_again(self):
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        self.assertEqual(self.es.reject("sc-11", log=self.log), 0)
        self.assertEqual(self.es.waiting(), [])
        self.assertTrue((self.q / "rejected" / "sc-11.mp3").exists())
        self.assertEqual(self.es.reject("sc-11", log=self.log), 1)
        self.lines.clear()
        self.es.fetch("https://soundcloud.com/ann/sets/x", log=self.log)
        self.assertTrue(any("sc-11: already" in l for l in self.lines))
        self.assertEqual(self.es.waiting(), [])


class Purchases(Base):
    def test_off_by_default(self):
        ran = []
        self.assertEqual(self.es.purchases(log=self.log, run=ran.append), 3)
        self.assertEqual(ran, [])

    def test_runs_bandcampsync_and_tags_new_files(self):
        self.write({"quarantine": str(self.tmp / "incoming"), "bandcamp_purchases": True,
                    "bandcampsync": "bandcampsync", "bandcamp_cookies": str(self.tmp / "cookies.txt"),
                    "musicbrainz_match": False})
        dest = self.tmp / "incoming" / "bandcamp-purchases"
        seen = []

        def run(cmd):
            seen.append(cmd)
            album = dest / "Ann" / "Album"
            album.mkdir(parents=True)
            make_mp3(str(album / "01 Song.mp3"), {"TIT2": "Song", "TPE1": "Ann"})
            (album / "bandcamp_item_id.txt").write_text("98765", encoding="utf-8")
            return mock.Mock(returncode=0)
        self.assertEqual(self.es.purchases(log=self.log, run=run), 0)
        cmd = seen[0]
        self.assertEqual(cmd[cmd.index("--directory") + 1], str(dest))
        self.assertEqual(cmd[cmd.index("--cookies") + 1], str(self.tmp / "cookies.txt"))
        text, _ = tags(str(dest / "Ann" / "Album" / "01 Song.mp3"))
        self.assertEqual(text["TXXX:SONOMILL_SOURCE"], ["bandcamp-purchase"])
        self.assertEqual(text["TXXX:SONOMILL_SOURCE_ID"], ["98765"])
        self.assertEqual(text["TIT2"], ["Song"])                       # the file's own tags are kept
        self.assertEqual(self.es.tag_purchases(dest, self.es.settings(), log=self.log), 0)   # nothing left to tag
        self.assertFalse(any("cookies.txt" in l for l in self.lines))


class Playlists(Base):
    def setUp(self):
        super().setUp()
        self.lib = self.tmp / "lib"
        self.p = mock.patch.object(self.es.sonopaths, "LIB", self.lib)
        self.p.start()
        self.pn = mock.patch.multiple(self.es.sonopaths, MAIN_NAME="FULL PLAYLIST V2", MAIN_PREFIX="FULL PLAYLIST V2/")
        self.pn.start()
        self.addCleanup(self.pn.stop)
        full = self.lib / "FULL PLAYLIST V2"
        full.mkdir(parents=True)
        for i in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd"):
            (full / (i + ".mp3")).write_bytes(b"x")
        (self.lib / "FULL PLAYLIST V2.m3u8").write_text(
            "#EXTM3U\nFULL PLAYLIST V2/aaaaaaaaaaa.mp3\nFULL PLAYLIST V2/bbbbbbbbbbb.mp3\nFULL PLAYLIST V2/gone0000000.mp3\n",
            encoding="utf-8")
        (self.lib / "YouTube - Extra.m3u8").write_text("#EXTM3U\nFULL PLAYLIST V2/bbbbbbbbbbb.mp3\nFULL PLAYLIST V2/ccccccccccc.mp3\n",
                                                       encoding="utf-8")
        self.gym = self.tmp / "gym-ids.txt"
        self.gym.write_text("ddddddddddd\n", encoding="utf-8")
        sc = self.lib / "Sources" / "SoundCloud"
        sc.mkdir(parents=True)
        (sc / "sc-1.mp3").write_bytes(b"x"); (sc / "sc-2.mp3").write_bytes(b"x")
        prom = self.tmp / "incoming" / "promoted"
        prom.mkdir(parents=True)
        for k, t in (("sc-1", 100), ("sc-2", 200)):
            (prom / (k + ".source.json")).write_text(json.dumps({"file": k + ".mp3", "promoted": t}), encoding="utf-8")
        lst = self.lib / "_playlists" / "u2"
        lst.mkdir(parents=True)
        (lst / "Original.m3u8").write_text("#EXTM3U\n../../FULL PLAYLIST V2/aaaaaaaaaaa.mp3\n", encoding="utf-8")
        (lst / "Daily - Calm.m3u8").write_text("#EXTM3U\n../../FULL PLAYLIST V2/ccccccccccc.mp3\n", encoding="utf-8")
        import re as _re
        owner = {"uid": "u1", "sources": [{"id": "main", "role": "main"}, {"id": "p2", "role": "extra", "name": "Extra"}]}
        other = {"uid": "u2", "sources": [{"id": "main", "name": "Original"}]}
        empty = {"uid": "u3", "sources": [{"id": "main", "name": "Nothing yet"}]}
        self.users = mock.Mock(OWNER_UID="u1", OWNER_FOLDERS=("FULL PLAYLIST V2/", "Discovery Trial/", "Sources/"),
                               all=lambda: [owner, other, empty], dir=lambda uid: Path("/x") / uid)
        self.sources = mock.Mock(OWNER_GYM_IDS=self.gym, ID_RE=_re.compile(r"^[A-Za-z0-9_-]{11}$"),
                                 owner_lists=lambda: [self.lib / "FULL PLAYLIST V2.m3u8"],
                                 owner_extras=lambda: [s for s in owner["sources"] if s.get("role") == "extra"],
                                 list_name=lambda uid, s: "YouTube - " + s["name"],
                                 mirror_name=lambda uid, n, *args: ("YouTube - " + n) if uid == "u1" else n)

    def tearDown(self):
        self.p.stop()
        super().tearDown()

    def run_lists(self, dry=False):
        return self.es.playlists(dry=dry, log=self.log, mods=(self.users, self.sources))

    def body(self, path):
        return [l for l in Path(path).read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]

    def test_platform_list_newest_first(self):
        self.run_lists()
        self.assertEqual(self.body(self.lib / "SoundCloud.m3u8"), ["Sources/SoundCloud/sc-2.mp3", "Sources/SoundCloud/sc-1.mp3"])
        self.assertFalse((self.lib / "Bandcamp.m3u8").exists())                 # no Bandcamp songs: no empty list

    def test_owner_merged_list_has_every_platform_once(self):
        self.run_lists()
        self.assertEqual(self.body(self.lib / "All my music.m3u8"), [
            "FULL PLAYLIST V2/aaaaaaaaaaa.mp3", "FULL PLAYLIST V2/bbbbbbbbbbb.mp3", "FULL PLAYLIST V2/ddddddddddd.mp3",
            "FULL PLAYLIST V2/ccccccccccc.mp3", "Sources/SoundCloud/sc-2.mp3", "Sources/SoundCloud/sc-1.mp3"])

    def test_gym_song_kept_from_discovery_is_in_the_merged_list(self):
        trial = self.lib / "Discovery Trial"
        trial.mkdir()
        for i in ("eeeeeeeeeee", "ddddddddddd"):                                # d is in the main folder too: listed once, from there
            (trial / (i + ".mp3")).write_bytes(b"x")
        self.gym.write_text("ddddddddddd\neeeeeeeeeee\nfffffffffff\n", encoding="utf-8")      # f was never downloaded
        self.run_lists()
        body = self.body(self.lib / "All my music.m3u8")
        self.assertIn("Discovery Trial/eeeeeeeeeee.mp3", body)
        self.assertEqual([l for l in body if "ddddddddddd" in l], ["FULL PLAYLIST V2/ddddddddddd.mp3"])
        self.assertFalse([l for l in body if "fffffffffff" in l])

    def test_listener_merged_list_uses_only_their_sources(self):
        self.run_lists()
        self.assertEqual(self.body(self.lib / "_playlists" / "u2" / "All my music.m3u8"), ["../../FULL PLAYLIST V2/aaaaaaaaaaa.mp3"])
        self.assertFalse((self.lib / "_playlists" / "u3" / "All my music.m3u8").exists())

    def test_dry_run_writes_nothing_and_rerun_is_quiet(self):
        self.assertGreater(self.run_lists(dry=True), 0)
        self.assertFalse((self.lib / "All my music.m3u8").exists())
        self.assertEqual(self.run_lists(), 3)
        self.assertEqual(self.run_lists(), 0)                                   # unchanged lists are not rewritten

    def test_shrink_guard(self):
        big = ["FULL PLAYLIST V2/x%010d.mp3" % i for i in range(40)]
        for r in big:
            (self.lib / r).write_bytes(b"x")
        target = self.lib / "All my music.m3u8"
        self.assertTrue(self.es.write_list(target, "All my music", big, log=self.log))
        self.assertFalse(self.es.write_list(target, "All my music", big[:5], log=self.log))
        self.assertEqual(len(self.body(target)), 40)


class FallbackAndCovers(Base):
    def setUp(self):
        super().setUp()
        stub = self.tmp / "stub" / "yt_dlp_stub.py"
        stub.parent.mkdir()
        stub.write_text(STUB, encoding="utf-8")
        self.es.YTDLP = str(stub)
        self.es.playlists = lambda **k: 0
        self.full = make_mp3(str(self.tmp / "full.mp3"), seconds=84)
        locked = sc_info("21", "SERVER CRASHED", "Camie", 84.2, [])
        locked.update(artist="Camie", track="SERVER CRASHED", album="INDUSTRY STANDARD", genres=["HipHop/Rap"],
                      release_date="20260828", thumbnails=[{"url": "https://i1.sndcdn.com/artworks-x-t500x500.jpg", "width": 500},
                                                           {"url": "https://a1.sndcdn.com/images/default_avatar_large.png"}])
        self.search = [
            {"id": "edit0000001", "title": "SERVER CRASHED (AMV edit 4K)", "channel": "fan", "duration": 84},
            {"id": "short000001", "title": "Camie - SERVER CRASHED", "channel": "someone", "duration": 77},
            {"id": "plain000001", "title": "Camie - SERVER CRASHED", "channel": "uploads", "duration": 85},
            {"id": "topic000001", "title": "SERVER CRASHED", "channel": "Camie - Topic", "duration": 84}]
        self.plan = self.tmp / "plan.json"
        self.plan.write_text(json.dumps({"probe": {"_type": "playlist", "entries": [locked]}, "search": self.search,
                                         "files": {"https://www.youtube.com/watch?v=topic000001": self.full}}), encoding="utf-8")
        os.environ["STUB_PLAN"] = str(self.plan)
        self.imgs = {}
        self.es._http_bytes = lambda url, timeout=30: self.imgs[url]

    def png(self, side):
        import io
        from PIL import Image
        b = io.BytesIO(); Image.new("RGB", (side, side), (9, 9, 9)).save(b, "PNG"); return b.getvalue()

    def test_locked_track_comes_from_matching_youtube_upload(self):
        self.imgs["https://i1.sndcdn.com/artworks-x-t500x500.jpg"] = self.png(500)
        self.assertEqual(self.es.fetch("https://soundcloud.com/camie/sets/x", log=self.log), 0)
        q = self.tmp / "incoming"
        text, pics = tags(str(q / "sc-21.mp3"))
        self.assertEqual(text["TXXX:SONOMILL_AUDIO_FROM"], ["youtube:topic000001"])
        self.assertEqual(text["TXXX:SONOMILL_SOURCE"], ["soundcloud"])
        self.assertEqual((text["TPE1"], text["TIT2"], text["TALB"]), (["Camie"], ["SERVER CRASHED"], ["INDUSTRY STANDARD"]))
        self.assertEqual(text["TCON"], ["HipHop/Rap"]); self.assertEqual(text["TDRC"], ["2026"])
        self.assertEqual(len(pics), 1)
        rec = json.loads((q / "sc-21.source.json").read_text(encoding="utf-8"))
        self.assertEqual((rec["kind"], rec["cover"]["source"], rec["cover"]["px"]), ("youtube-fallback", "platform", 500))

    def test_match_is_strict(self):
        f = {"title": "SERVER CRASHED", "artist": "Camie", "original_title": "SERVER CRASHED"}
        self.assertEqual(self.es.youtube_match(f, 84.2, {})["id"], "topic000001")
        self.plan.write_text(json.dumps({"probe": {}, "search": self.search[:2]}), encoding="utf-8")
        self.assertIsNone(self.es.youtube_match(f, 84.2, {}))          # a fan edit and a shorter cut are never taken

    def test_fallback_switch_off(self):
        self.write({"quarantine": str(self.tmp / "incoming"), "youtube_fallback": False})
        self.es.fetch("https://soundcloud.com/camie/sets/x", log=self.log)
        self.assertFalse((self.tmp / "incoming" / "sc-21.mp3").exists())
        self.assertTrue(any("DRM" in l for l in self.lines))

    def test_small_art_uses_cover_art_archive_after_a_match(self):
        p = make_mp3(str(self.tmp / "s.mp3"))
        info = {"thumbnails": [{"url": "https://x/artworks-a-original.jpg"}]}
        self.imgs["https://x/artworks-a-original.jpg"] = self.png(100)
        self.imgs["https://coverartarchive.org/release/rel-1/front-500"] = self.png(500)
        c = self.es.add_cover(p, info, {"status": "matched", "release": "rel-1"})
        self.assertEqual((c["source"], c["px"]), ("coverartarchive", 500))
        c = self.es.add_cover(p, info, {"status": "review"})
        self.assertEqual((c["source"], c["px"]), ("platform-small", 100))   # small art beats no art
        self.assertEqual(self.es.add_cover(p, {"thumbnails": [{"url": "https://a1/default_avatar_large.png"}]}, None)["source"], "none")


if __name__ == "__main__":
    unittest.main()
