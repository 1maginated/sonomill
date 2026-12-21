r"""lyrics-sync.py (9 Dec 2026): the Python port of the owner's lyrics-sync.ps1, so Docker and Linux installs get synced
lyrics. LRCLIB is never called: lrclib() is replaced with canned answers. Everything happens in a temporary folder."""
import json, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import load_script, make_mp3  # noqa: E402

try:
    import mutagen  # noqa: F401
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

L = load_script("sonomill/lyrics/sync.py", "lyrics_sync_under_test")
SYNCED = "[00:01.00] first line\n[00:03.50] second line\n"


def rec(track, artist, dur, synced=SYNCED, plain="first line\nsecond line", instrumental=False):
    return {"trackName": track, "artistName": artist, "duration": dur, "syncedLyrics": synced, "plainLyrics": plain,
            "instrumental": instrumental}


class FakeRun:
    def __init__(self, **kw):
        a = L.parse_args([])
        for k, v in kw.items():
            setattr(a, k, v)
        self.r = L.Run(a)


class TextTest(unittest.TestCase):
    def test_clean_title(self):
        self.assertEqual(L.clean_text("Get Into It (Yuh) (Official Lyric Video)"), "Get Into It (Yuh)")
        self.assertEqual(L.clean_text("Song ft. Someone"), "Song")
        self.assertEqual(L.clean_text("Title [slowed + reverb] | extra"), "Title")
        self.assertEqual(L.clean_text("\U0001d413\U0001d422\U0001d42d\U0001d425\U0001d41e - Lyrics"), "Title")

    def test_norm_key_folds_fancy_letters_and_accents(self):
        self.assertEqual(L.norm_key("Beyoncé"), "beyonce")
        self.assertEqual(L.norm_key("\U0001d413\U0001d422\U0001d42d\U0001d425\U0001d41e"), "title")

    def test_artist_from_title_or_topic_channel(self):
        t = L.search_track("Doja Cat - Get Into It (Yuh) (Lyrics)", "Some Lyrics Channel")
        self.assertEqual((t["primary"], t["title"], t["trusted"]), ("Doja Cat", "Get Into It (Yuh)", True))
        t = L.search_track("Levitating", "Dua Lipa - Topic")
        self.assertEqual((t["primary"], t["trusted"]), ("Dua Lipa", True))
        t = L.search_track("Song", "A & B")
        self.assertEqual((t["primary"], t["trusted"]), ("A", False))

    def test_plain_from_synced(self):
        self.assertEqual(L.plain_from_synced("[00:01.00][00:02.00] a <00:01.50>b\n\n\n\n[00:03] c"), "a b\n\nc")


class FindTest(unittest.TestCase):
    def setUp(self):
        self.run = FakeRun().r
        self.calls = []

    def answer(self, *pages):
        pages = list(pages)
        def fake(run, q):
            self.calls.append(q)
            return pages.pop(0) if pages else []
        L.lrclib, self._real = fake, L.lrclib
        self.addCleanup(lambda: setattr(L, "lrclib", self._real))

    def track(self, title="Song", artist="Artist", trusted=True):
        return {"title": title, "artist": artist, "primary": artist, "trusted": trusted}

    def test_synced_needs_length_within_tolerance(self):
        self.answer([rec("Song", "Artist", 200.0), rec("Song", "Artist", 181.0, synced="[00:00.10] near")])
        self.assertEqual(L.find_lyrics(self.run, self.track(), 180.0), {"status": "synced", "text": "[00:00.10] near"})

    def test_wrong_artist_never_matches(self):
        self.answer([rec("Song", "Someone Else", 180.0)], [rec("Song", "Someone Else", 180.0)], [])
        self.assertEqual(L.find_lyrics(self.run, self.track(), 180.0)["status"], "miss")

    def test_plain_when_only_length_disagrees_and_tags_trusted(self):
        self.answer([rec("Song", "Artist", 260.0)], [], [])
        self.assertEqual(L.find_lyrics(self.run, self.track(), 180.0)["status"], "plain")

    def test_untrusted_without_length_is_skipped_without_network(self):
        self.answer()
        self.assertEqual(L.find_lyrics(self.run, self.track(trusted=False), 0)["status"], "skip")
        self.assertEqual(self.calls, [])

    def test_network_trouble_is_an_error(self):
        self.answer(None)
        self.assertEqual(L.find_lyrics(self.run, self.track(), 180.0)["status"], "error")

    def test_ai_guess_rejects_other_recordings(self):
        self.answer([rec("Song Title", "Artist", 400.0)], [])
        g = {"title": "Song Title", "artist": "Artist", "primary": "Artist", "key": "artist|songtitle"}
        self.assertEqual(L.find_lyrics_ai(self.run, g, 180.0)["status"], "miss")

    def test_ai_guess_synced_only_when_length_agrees(self):
        self.answer([rec("Song Title", "Artist", 190.0)], [])
        g = {"title": "Song Title", "artist": "Artist", "primary": "Artist", "key": "artist|songtitle"}
        self.assertEqual(L.find_lyrics_ai(self.run, g, 180.0)["status"], "plain")

    # 9 Dec 2026, owner's examples: Sunflower got a 158 s record although LRCLIB has one at our 161.7 s (lyrics 1.7 s early),
    # and an English EDM cover of "Idol" got the original Japanese song's synced lyrics.
    def test_closest_length_across_all_searches_wins(self):
        far = rec("Song", "Artist", 158.0, synced="[00:03.64] far")
        near = rec("Song", "Artist", 161.9, synced="[00:05.40] near")
        self.answer([far], [near], [])
        self.assertEqual(L.find_lyrics(self.run, self.track(), 161.7), {"status": "synced", "text": "[00:05.40] near"})

    def test_close_enough_stops_searching(self):
        self.answer([rec("Song", "Artist", 180.3)], [rec("Song", "Artist", 180.0)], [])
        self.assertEqual(L.find_lyrics(self.run, self.track(), 180.0)["status"], "synced")
        self.assertEqual(len(self.calls), 1)

    def test_synced_tolerance_is_two_seconds_by_default(self):
        self.answer([rec("Song", "Artist", 183.5)], [], [])
        self.assertEqual(L.find_lyrics(self.run, self.track(), 180.0)["status"], "plain")

    def test_variant_markers(self):
        self.assertEqual(L.variant_marks("IDOL (English EDM Cover)"), {"cover", "edm"})
        self.assertEqual(L.variant_marks("som1callsomebody (slowed + reverb)"), {"slowed", "reverb"})
        self.assertEqual(L.variant_marks("Sunflower (Spider-Man: Into the Spider-Verse)"), set())
        self.assertEqual(L.variant_marks("Edited Life"), set())
        self.assertEqual(L.variant_marks("Bruce Springsteen - Cover Me"), set())
        self.assertEqual(L.variant_marks("Take Cover"), set())
        self.assertEqual(L.variant_marks("Arabella - sped up"), {"sped"})
        self.assertEqual(L.variant_marks("Headlock 【slowed + reverb】"), {"slowed", "reverb"})
        t = L.search_track("YOASOBI - Idol (English Cover)", "Some Channel")
        self.assertEqual((t["title"], t["marks"]), ("Idol (English Cover)", {"cover"}))

    def test_cover_never_takes_the_originals_lyrics(self):
        tr = dict(self.track(title="Idol"), marks={"cover", "edm"})
        self.answer([rec("Idol", "Artist", 180.0)], [rec("Idol", "Artist", 180.0)], [rec("Idol", "Artist", 180.0)])
        self.assertEqual(L.find_lyrics(self.run, tr, 180.0)["status"], "miss")

    def test_remix_gets_plain_from_the_original_but_synced_only_from_its_own_record(self):
        tr = dict(self.track(), marks={"slowed"})
        self.answer([rec("Song", "Artist", 180.0)], [], [])
        self.assertEqual(L.find_lyrics(self.run, tr, 180.0)["status"], "plain")
        self.answer([rec("Song (Slowed)", "Artist", 180.0, synced="[00:02.00] own")], [], [])
        self.assertEqual(L.find_lyrics(self.run, tr, 180.0), {"status": "synced", "text": "[00:02.00] own"})

    def test_ai_guess_for_a_cover_takes_nothing_from_the_original(self):
        self.answer([rec("Idol", "YOASOBI", 180.0)], [])
        g = {"title": "Idol", "artist": "YOASOBI", "primary": "YOASOBI", "key": "yoasobi|idol"}
        self.assertEqual(L.find_lyrics_ai(self.run, g, 180.0, marks={"cover"})["status"], "miss")


@unittest.skipUnless(HAVE_MUTAGEN, "mutagen is not installed")
class RunTest(unittest.TestCase):
    """main() on a temporary library: files written, state remembered, quarantine respected."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.lib = self.tmp / "library"
        self.lib.mkdir()
        self.q = self.tmp / "quarantine"
        self.q.mkdir()
        for name in ("MISS_FILE", "LOG_FILE", "NETERR_FILE", "LOCK_FILE", "AI_TRIED_FILE", "AI_AUDIT_FILE", "AI_VERDICT_FILE",
                     "TRANSCRIBED_LEDGER", "TRANSCRIBED_REPLACED"):
            orig = getattr(L, name)
            setattr(L, name, self.tmp / orig.name)
            self.addCleanup(setattr, L, name, orig)
        real = L.lrclib
        self.addCleanup(setattr, L, "lrclib", real)

    def mp3(self, stem, title, artist):
        p = self.lib / (stem + ".mp3")
        make_mp3(str(p), {"TIT2": title, "TPE1": artist}, seconds=3)
        return p

    def go(self, *extra):
        return L.main(["--music-dir", str(self.lib), "--quarantine-dir", str(self.q), "--delay-ms", "0"] + list(extra))

    def test_saves_lrc_and_remembers_misses(self):
        hit = self.mp3("aaaaaaaaaaa", "Artist - Song", "Channel")
        miss = self.mp3("bbbbbbbbbbb", "Nobody - Unknown Song", "Channel")
        done = self.mp3("ccccccccccc", "Artist - Other", "Channel")
        done.with_suffix(".txt").write_text("words")
        def fake(run, q):
            return [rec("Song", "Artist", 3.0)] if "Song" in q and "Unknown" not in q else []
        L.lrclib = fake
        self.assertEqual(self.go("--no-ai"), 0)
        self.assertEqual(hit.with_suffix(".lrc").read_text(encoding="utf-8"), SYNCED)
        self.assertFalse(miss.with_suffix(".lrc").exists())
        self.assertIn(miss.name, L.MISS_FILE.read_text(encoding="utf-8"))
        self.assertFalse(L.LOCK_FILE.exists())
        # the miss waits out --retry-days: a second run asks nothing
        asked = []
        L.lrclib = lambda run, q: asked.append(q) or []
        self.go("--no-ai")
        self.assertEqual(asked, [])

    def test_quarantined_song_is_never_looked_up(self):
        self.mp3("ddddddddddd", "Artist - Song", "Channel")
        (self.q / "ddddddddddd.second-match.txt").write_text("wrong words")
        asked = []
        L.lrclib = lambda run, q: asked.append(q) or []
        self.go("--no-ai")
        self.assertEqual(asked, [])

    def test_model_guess_used_when_tags_are_messy(self):
        p = self.mp3("eeeeeeeeeee", "messy upload 2019", "Random Channel")
        L.AI_VERDICT_FILE.write_text(json.dumps({"id": "eeeeeeeeeee", "ts": 5, "llm": {
            "recognised": True, "confidence": 90, "artist": "Real Artist", "title": "Real Song"}}) + "\n", encoding="utf-8")
        L.lrclib = lambda run, q: [rec("Real Song", "Real Artist", 3.0)] if "Real" in q else []
        self.go()
        self.assertTrue(p.with_suffix(".lrc").exists())
        self.assertIn("Real Artist", L.AI_AUDIT_FILE.read_text(encoding="utf-8"))

    def test_dry_run_writes_nothing(self):
        self.mp3("fffffffffff", "Artist - Song", "Channel")
        L.lrclib = lambda run, q: self.fail("dry run must not search")
        self.go("--dry-run")
        self.assertEqual(sorted(x.name for x in self.lib.iterdir()), ["fffffffffff.mp3"])
        self.assertFalse(L.MISS_FILE.exists())

    def test_live_lock_of_this_process_blocks(self):
        L.LOCK_FILE.write_text(str(os.getpid()))
        self.mp3("ggggggggggg", "Artist - Song", "Channel")
        L.lrclib = lambda run, q: self.fail("a live lock must stop the run")
        self.assertEqual(self.go("--no-ai"), 0)

    def transcribed(self, p, edit=False):
        """A transcription lyrics-transcribe.py wrote for p (roadmap 16), optionally edited by a person afterwards."""
        from sonomill.lyrics import marks as lyrics_marks
        led = lyrics_marks.Ledger(L.TRANSCRIBED_LEDGER)
        side = lyrics_marks.write_new(p, ".txt", lyrics_marks.render([(None, "made up words")]), led, engine="test")
        if edit:
            side.write_text("words a person fixed\n", encoding="utf-8")
        return side

    def test_real_lyrics_replace_our_transcription(self):
        p = self.mp3("iiiiiiiiiii", "Artist - Song", "Channel")
        ours = self.transcribed(p)
        L.lrclib = lambda run, q: [rec("Song", "Artist", 3.0)]
        self.go("--no-ai")
        self.assertEqual(p.with_suffix(".lrc").read_text(encoding="utf-8"), SYNCED)
        self.assertFalse(ours.exists())                                   # set aside, not deleted
        self.assertTrue((L.TRANSCRIBED_REPLACED / ours.name).exists())

    def test_an_edited_transcription_is_never_replaced(self):
        p = self.mp3("jjjjjjjjjjj", "Artist - Song", "Channel")
        ours = self.transcribed(p, edit=True)
        asked = []
        L.lrclib = lambda run, q: asked.append(q) or [rec("Song", "Artist", 3.0)]
        self.go("--no-ai")
        self.assertEqual(asked, [])
        self.assertEqual(ours.read_text(encoding="utf-8"), "words a person fixed\n")

    def test_old_powershell_state_files_still_read(self):
        p = self.mp3("hhhhhhhhhhh", "Artist - Song", "Channel")
        L.MISS_FILE.write_text("2099-01-01T09:49:00.1234567+02:00\t%s\n" % p.name, encoding="utf-8-sig")
        asked = []
        L.lrclib = lambda run, q: asked.append(q) or []
        self.go("--no-ai")
        self.assertEqual(asked, [])


if __name__ == "__main__":
    unittest.main()
