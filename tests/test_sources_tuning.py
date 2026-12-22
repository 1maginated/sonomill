r"""SoundCloud / Bandcamp songs in the rest of Sonomill (30 Nov 2026, section A tuning + Discovery).

Temporary folders, fakes and a stub yt-dlp only: no network, library, database or real config. Covered: the extsources
helpers other scripts use (key test, library path, sidecar); avatar art counts as a weak cover and the second-look
`covers` command (dry run, apply, never worse); SoundCloud related tracks and the YouTube-match fallback (switches,
audio_from reuse); radio.py writes a Sources song's real path and counts its plays; nsp-pool.py replaces an older pool
clause instead of wrapping twice; genre-tagger.py treats the page's own genre as a hint; discovery.py step 2a (platform
picks labelled, the Mix fallback labelled <platform>-mix, switches honoured, YouTube seeds unchanged).
    python -m unittest tests.test_sources_tuning -v
"""
import json, os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script, make_mp3  # noqa: E402
import test_extsources as te  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def png(side):
    import io
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (side, side), (9, 9, 9)).save(b, "PNG"); return b.getvalue()


class Helpers(te.Base):
    def setUp(self):
        super().setUp()
        self.q = self.tmp / "incoming" / "promoted"
        self.q.mkdir(parents=True)
        self.src = self.tmp / "lib" / "Sources" / "SoundCloud"
        self.src.mkdir(parents=True)
        self.lib = mock.patch.object(self.es.sonopaths, "LIB", self.tmp / "lib"); self.lib.start(); self.addCleanup(self.lib.stop)

    def promoted(self, key, **kw):
        rec = dict({"key": key, "platform": "soundcloud", "file": key + ".mp3", "url": "https://soundcloud.com/ann/%s" % key,
                    "title": "Song", "artist": "Ann", "seconds": 200.0, "cover": {"source": "platform", "px": 500},
                    "musicbrainz": {"status": "none"}, "audio_from": ""}, **kw)
        (self.q / (key + ".source.json")).write_text(json.dumps(rec), encoding="utf-8")
        make_mp3(str(self.src / (key + ".mp3")))
        return rec

    def test_key_path_and_sidecar(self):
        es = self.es
        self.assertTrue(es.is_source_key("sc-123") and es.is_source_key("bc-9_x") and es.is_source_key("bcp-1"))
        self.assertFalse(es.is_source_key("dQw4w9WgXcQ") or es.is_source_key("") or es.is_source_key(None))
        self.promoted("sc-1")
        self.assertEqual(es.library_rel("sc-1"), "Sources/SoundCloud/sc-1.mp3")
        self.assertIsNone(es.library_rel("sc-2"))
        self.assertIsNone(es.library_rel("dQw4w9WgXcQ"))
        self.assertEqual(es.source_record("sc-1")["artist"], "Ann")
        self.assertEqual(es.source_record("sc-2"), {})

    def test_avatar_is_last_and_only_a_weak_cover(self):
        es = self.es
        info = {"thumbnails": [{"url": "https://i1.sndcdn.com/avatars-abc-t500x500.jpg", "width": 500},
                               {"url": "https://i1.sndcdn.com/artworks-abc-t500x500.jpg", "width": 500}]}
        self.assertIn("artworks", es.art_candidates(info)[0])
        p = make_mp3(str(self.tmp / "a.mp3"))
        imgs = {"https://i1.sndcdn.com/avatars-abc-t500x500.jpg": png(500)}
        es._http_bytes = lambda url, timeout=30: imgs[url]
        c = es.add_cover(p, {"thumbnails": [{"url": "https://i1.sndcdn.com/avatars-abc-t500x500.jpg"}]}, None)
        self.assertEqual((c["source"], c["px"]), ("platform-avatar", 500))

    def test_covers_second_look(self):
        es = self.es
        self.promoted("sc-1", cover={"source": "platform-avatar", "px": 500})
        self.promoted("sc-2")                                            # a good cover is left alone
        self.answers["recording"] = {"recordings": [te.mb_rec("Song", "Ann", 200000)]}
        imgs = {}
        es._http_bytes = lambda url, timeout=30: imgs[url]
        probe = lambda url, platform, cfg, limit=None: ([{"thumbnails": []}], "")
        self.assertEqual(es.recover_covers(apply=False, log=self.log, probe_fn=probe), 1)
        self.assertTrue(any("would look again" in l for l in self.lines))
        n = es.recover_covers(apply=True, log=self.log, probe_fn=probe)   # Cover Art Archive answers nothing: no change
        self.assertEqual(n, 0)
        self.assertEqual(es.source_record("sc-1")["cover"]["source"], "platform-avatar")
        rel = es.mb_match("Song", "Ann", 200.0, es.settings()).get("release")
        imgs["https://coverartarchive.org/release/%s/front-500" % rel] = png(600)
        self.assertEqual(es.recover_covers(apply=True, log=self.log, probe_fn=probe), 1)
        rec = es.source_record("sc-1")
        self.assertEqual((rec["cover"]["source"], rec["cover"]["px"], rec["musicbrainz"]["status"]), ("coverartarchive", 600, "matched"))


class Related(te.Base):
    def setUp(self):
        super().setUp()
        stub = self.tmp / "stub" / "yt_dlp_stub.py"
        stub.parent.mkdir()
        stub.write_text(te.STUB, encoding="utf-8")
        self.es.YTDLP = str(stub)
        self.plan = self.tmp / "plan.json"
        self.plan.write_text(json.dumps({"probe": {"_type": "playlist", "entries": [
            {"url": "https://soundcloud.com/ann/song"},                              # the seed itself
            {"url": "https://soundcloud.com/bob/night-drive", "title": "Bob - Night Drive (Free Download)"},
            {"url": "https://soundcloud.com/cara/rain", "title": "Rain"}]},
            "search": [{"id": "match000001", "title": "Ann - Song", "channel": "Ann - Topic", "duration": 200}]}), encoding="utf-8")
        os.environ["STUB_PLAN"] = str(self.plan)
        q = self.tmp / "incoming" / "promoted"
        q.mkdir(parents=True)
        (q / "sc-1.source.json").write_text(json.dumps({"key": "sc-1", "platform": "soundcloud", "title": "Song",
                                                        "artist": "Ann", "seconds": 200.0, "audio_from": "",
                                                        "url": "https://soundcloud.com/ann/song/s-secret"}), encoding="utf-8")

    def ytdlp_calls(self):
        return [json.loads(l) for l in Path(str(self.plan) + ".calls").read_text(encoding="utf-8").splitlines()]

    def test_soundcloud_related_tracks(self):
        got = self.es.related("sc-1")
        self.assertEqual([(c["artist"], c["title"], c["label"]) for c in got],
                         [("Bob", "Night Drive", "soundcloud-related"), ("cara", "Rain", "soundcloud-related")])
        self.assertEqual(self.ytdlp_calls()[-1][-1], "https://soundcloud.com/ann/song/recommended")   # secret token never sent

    def test_switches(self):
        self.write({"quarantine": str(self.tmp / "incoming"), "soundcloud_discovery": False})
        self.assertEqual(self.es.related("sc-1"), [])
        self.write({"quarantine": str(self.tmp / "incoming"), "soundcloud": False})
        self.assertEqual(self.es.related("sc-1"), [])
        self.write({"quarantine": str(self.tmp / "incoming"), "discovery_youtube_mix": False})
        self.assertIsNone(self.es.discovery_match("sc-1"))

    def test_youtube_match_and_audio_from(self):
        self.assertEqual(self.es.discovery_match("sc-1"), dict(id="match000001", how="youtube-match", title="Ann - Song",
                                                               channel="Ann - Topic", duration=200,
                                                               url="https://www.youtube.com/watch?v=match000001"))
        side = self.tmp / "incoming" / "promoted" / "sc-1.source.json"
        rec = json.loads(side.read_text(encoding="utf-8")); rec["audio_from"] = "youtube:fromdrm0001"
        side.write_text(json.dumps(rec), encoding="utf-8")
        self.assertEqual(self.es.discovery_match("sc-1"), {"id": "fromdrm0001", "how": "audio-from"})
        self.assertIsNone(self.es.discovery_match("sc-404"))


class RadioPaths(unittest.TestCase):
    def test_sources_song_gets_its_real_path(self):
        from sonomill.fetch import extsources
        from sonomill.mixes import radio
        with mock.patch.object(extsources, "library_rel", lambda k, cfg=None: "Sources/SoundCloud/%s.mp3" % k):
            self.assertEqual(radio._track_path("sc-5"), "Sources/SoundCloud/sc-5.mp3")
            self.assertEqual(radio._track_path("dQw4w9WgXcQ"), radio.PREFIX + "dQw4w9WgXcQ.mp3")
        self.assertEqual(radio._ids(["FULL PLAYLIST V2/dQw4w9WgXcQ.mp3", "Sources/SoundCloud/sc-5.mp3", "abc"]),
                         {"dQw4w9WgXcQ", "sc-5", "abc"})


class NspPool(unittest.TestCase):
    def test_older_pool_is_replaced_not_wrapped_twice(self):
        n = load_script("sonomill/mixes/owner_pool.py", "nsp_pool_under_test")
        old = {"any": [{"startsWith": {"filepath": "FULL PLAYLIST V2/"}}, {"startsWith": {"filepath": "Discovery Trial/"}}]}
        new = {"any": old["any"] + [{"startsWith": {"filepath": "Sources/"}}]}
        obj = {"name": "Never Played", "all": [old, {"all": [{"lt": {"playCount": 1}}]}]}
        out, ch = n.wrapped(obj, new)
        self.assertTrue(ch)
        self.assertEqual(out["all"], [new, {"all": [{"lt": {"playCount": 1}}]}])
        self.assertEqual(n.wrapped(out, new), (out, False))
        self.assertEqual(n.unwrapped(out, new)[0], {"name": "Never Played", "all": [{"lt": {"playCount": 1}}]})
        self.assertFalse(n.pool_like({"any": [{"is": {"genre": "Gym"}}]}))   # a list's own "any" is never taken for a pool


class GenreTagger(unittest.TestCase):
    def test_page_genre_is_a_hint_and_no_youtube_lookup(self):
        g = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_under_test")
        from sonomill.fetch import extsources
        rec = {"key": "sc-1", "platform": "soundcloud", "title": "Song", "original_title": "Ann - Song (Free DL)",
               "artist": "Ann", "genre": "Hip-hop & Rap"}
        with mock.patch.object(extsources, "source_record", lambda k, cfg=None: rec if k == "sc-1" else {}):
            m = g._source_meta("sc-1")
            self.assertEqual((m["channel"], m["tags"], m["source"]), ("Ann", ["Hip-hop & Rap"], "soundcloud"))
            self.assertIsNone(g._source_meta("dQw4w9WgXcQ"))
            self.assertTrue(g._platform_genre_only("sc-1", ["Hip-hop & Rap"]))
            self.assertFalse(g._platform_genre_only("sc-1", ["Drill"]))          # someone retagged it: left alone
            self.assertFalse(g._platform_genre_only("dQw4w9WgXcQ", ["Drill"]))


import test_discovery_plan as tdp  # noqa: E402
from sonomill.discovery import engine as d  # noqa: E402


class FakeExt:
    def __init__(self, related=None, match=None):
        self.rel, self.match, self.asked = related or {}, match or {}, []

    def is_source_key(self, k):
        return str(k).startswith(("sc-", "bc-"))

    def source_record(self, k):
        return {"platform": "soundcloud" if k.startswith("sc-") else "bandcamp", "artist": "Seed", "title": k}

    def related(self, k):
        self.asked.append(("related", k)); return self.rel.get(k, [])

    def discovery_match(self, k):
        self.asked.append(("match", k)); return self.match.get(k)


class DiscoverySourceSeeds(tdp.PlanCase):
    def mix(self, seed, n0, count, dur=180):
        return [(tdp.vid(n), dur, "Chan%d" % n, "Song %d" % n) for n in range(n0, n0 + count)]

    def run_src(self, yt, yt_seeds, src_seeds, ext):
        def ladder(now_ts, n=d.MIX_SEEDS, sources_out=None, kept=None):
            if sources_out is not None:
                sources_out.extend(src_seeds)
            return list(yt_seeds)
        eng = tdp.FakeEngine()
        with mock.patch.object(d, "run_ytdlp", yt), mock.patch.object(d, "seed_ladder", ladder), \
             mock.patch.object(d, "_extsources", lambda: ext), mock.patch("builtins.print"):
            d.plan_week(eng, tdp.NOW, tdp.COHORT, apply=True, listen=False)
        return eng

    def test_platform_related_first_and_labelled(self):
        rel = {"sc-1": [{"artist": "Bob", "title": "Night Drive", "url": "https://soundcloud.com/bob/nd", "label": "soundcloud-related"},
                        {"artist": "Cara", "title": "Rain", "url": "https://soundcloud.com/cara/rain", "label": "soundcloud-related"}]}
        yt = tdp.FakeYtdlp(lookups={"ytsearch5:Bob Night Drive audio": [(tdp.vid(50), 200, "Bob", "Bob - Night Drive")],
                                    "ytsearch5:Cara Rain audio": [(tdp.vid(51), 210, "Cara", "Cara - Rain")]})
        ext = FakeExt(related=rel)
        eng = self.run_src(yt, [], [("sc-1", 2.0, "plays")], ext)
        got = {t["video_id"]: t for t in eng.state["tracks"].values()}
        self.assertEqual(set(got), {tdp.vid(50), tdp.vid(51)})
        self.assertTrue(all(t["source"] == "soundcloud-related" and t["seed"] == "sc-1" and t["slot"] == "platform"
                            for t in got.values()))
        self.assertEqual(got[tdp.vid(50)]["platform_url"], "https://soundcloud.com/bob/nd")
        self.assertNotIn(("match", "sc-1"), ext.asked)                     # no fallback needed

    def test_platform_pick_needs_the_same_song_on_youtube(self):
        rel = {"sc-1": [{"artist": "miroleon", "title": "from two on", "url": "https://soundcloud.com/miroleon/from-two-on",
                         "label": "soundcloud-related"},
                        {"artist": "alexproductionsmusic", "title": "Cookies", "url": "https://soundcloud.com/alexproductionsmusic/cookies",
                         "label": "soundcloud-related"}]}
        yt = tdp.FakeYtdlp(lookups={"ytsearch5:miroleon from two on audio": [(tdp.vid(60), 200, "Other", "Other - Something Else")],
                                    "ytsearch5:alexproductionsmusic Cookies audio": [(tdp.vid(61), 200, "Alex-Productions", "Cookies")]})
        eng = self.run_src(yt, [], [("sc-1", 2.0, "plays")], FakeExt(related=rel))
        self.assertEqual(list(eng.state["tracks"]), [tdp.vid(61)])          # a different song is never taken

    def test_no_platform_picks_falls_back_to_the_youtube_match_mix(self):
        ext = FakeExt(match={"bc-7": {"id": tdp.vid(70), "how": "youtube-match"}})
        yt = tdp.FakeYtdlp(mixes={tdp.vid(70): self.mix(tdp.vid(70), 300, 2), tdp.vid(1): self.mix(tdp.vid(1), 100, 1)})
        eng = self.run_src(yt, [(tdp.vid(1), 1.0, "plays")], [("bc-7", 3.0, "plays")], ext)
        by = {t["video_id"]: t for t in eng.state["tracks"].values()}
        self.assertEqual(by[tdp.vid(300)]["source"], "bandcamp-mix")
        self.assertEqual((by[tdp.vid(300)]["seed"], by[tdp.vid(300)]["seed_match"]), ("bc-7", tdp.vid(70)))
        self.assertEqual(by[tdp.vid(100)]["source"], "mix")                 # an ordinary YouTube seed is unchanged

    def test_nothing_anywhere_is_recorded_not_fatal(self):
        eng = self.run_src(tdp.FakeYtdlp(), [], [("sc-9", 1.0, "plays")], FakeExt())
        self.assertEqual(eng.state["tracks"], {})
        skipped = (self.tmp / "digest" / f"plan-{tdp.COHORT}-skipped.tsv").read_text(encoding="utf-8")
        self.assertIn("no related songs on its platform", skipped)

    def test_seed_ladder_sends_source_keys_aside(self):
        from sonomill.mixes import radio
        out = []
        with mock.patch.object(radio, "read_plays", return_value=[]), \
             mock.patch.object(radio, "pick_seeds", return_value=([("sc-1", 5.0), (tdp.vid(1), 4.0), ("junk", 3.0)], set(), 3)), \
             mock.patch.object(d, "_starred_ids", return_value=[]), mock.patch.object(d, "_playlist_adds", return_value=[]):
            seeds = d.seed_ladder(tdp.NOW.timestamp(), sources_out=out)
        self.assertEqual([s[0] for s in seeds], [tdp.vid(1)])
        self.assertEqual(out, [("sc-1", 5.0, "plays")])


if __name__ == "__main__":
    unittest.main()
