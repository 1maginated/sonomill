"""Is a song found online in the library already? 1 Jan 2027, a bug search with Codex: titles without Latin letters never matched, a
Japanese artist's Latin title matched anybody's, and a live version stood for the song itself. Both mistakes are tested: a song
offered again although it is there, and another song or version taken for it."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from sonomill.tags import samesong  # noqa: E402
from sonoweb import catalog, reqqueue, songsearch  # noqa: E402

# (artist, title) as a search gives them, then (artist, title) as the library holds them
SAME = [
    ("YOASOBI", "夜に駆ける", "YOASOBI", "夜に駆ける"),
    ("YOASOBI", "夜に駆ける", "Ayase / YOASOBI", "YOASOBI「夜に駆ける」 Official Music Video"),
    ("YOASOBI", "夜に駆ける", "YOASOBI", "夜に駆ける (Racing into the Night)"),
    ("ヨルシカ", "夜空", "ヨルシカ", "【MV】夜空 / ヨルシカ"),
    ("YOASOBI", "Racing into the Night", "YOASOBI", "夜に駆ける (Racing into the Night)"),
    ("米津玄師", "KICK BACK", "Kenshi Yonezu  米津玄師", "米津玄師 Kenshi Yonezu - KICK BACK"),
    ("IVE", "HEYA", "starshipTV", "IVE 아이브 '해야 (HEYA)' MV"),
    ("AC/DC", "Back In Black", "acdcVEVO", "AC/DC - Back In Black (Official 4K Video)"),
    ("Simon & Garfunkel", "The Sound of Silence", "Simon and Garfunkel", "The Sound of Silence (Audio)"),
    ("Jay-Z, Linkin Park", "Numb / Encore", "Linkin Park", "Numb/Encore"),
    ("Linkin Park", "Numb", "Linkin Park", "Numb (Official Music Video) [4K UPGRADE] – Linkin Park"),
    ("Кино", "Группа крови", "Кино", "Кино - Группа крови (Official Audio)"),
    ("아이유", "밤편지", "1theK", "[MV] 아이유 - 밤편지"),
    ("فيروز", "نسم علينا الهوى", "Fairuz Official", "فيروز - نسم علينا الهوى"),
    ("Μαρίνα", "Καληνύχτα", "ΜΑΡΙΝΑ", "ΚΑΛΗΝΥΧΤΑ"),
    ("Beyoncé", "Déjà Vu", "Beyonce", "Deja Vu"),
    ("Muse", "Starlight", "muse", "Muse - Starlight [Official Music Video]"),
    ("Muse", "Starlight", "SomeUploader", "Muse - Starlight (Lyrics) | Rock Classics"),
    ("Arctic Monkeys", "Do I Wanna Know?", "ArcticMonkeysVEVO", "Do I Wanna Know? (Official Video)"),
    ("Odetari, 6arelyhuman", "GMFU", "Odetari", "GMFU (w/ 6arelyhuman)"),
    ("Odetari", "I'M A BLACKHOLE", "odetari", "ODETARI - I’M A BLACK HOLE (I'm a Star) [official audio]"),
    ("Odetari", "I'M A BLACKHOLE", "ODETARI", "ODETARI I'M A BLACKHOLE"),
    ("Drake", "One Dance (feat. Wizkid & Kyla)", "Drake", "One Dance ft. Wizkid, Kyla"),
    ("Drake", "One Dance", "Drake", "Drake - One Dance (feat. Wizkid & Kyla) (Prod. Nineteen85)"),
    ("Muse", "Starlight (Live)", "Muse", "Starlight - Live at Rome Olympic Stadium"),
    ("Queen", "Under Pressure - Remastered 2011", "Queen", "Under Pressure"),
    ("Kentenshi", "paranoia - slowed + reverb", "KENTENSHI", "kentenshi - paranoia (ultra slowed + reverb)"),
    ("Kentenshi", "paranoia (Slowed)", "Kentenshi", "paranoia slowed"),
    ("Nightcore Reality", "Empty (Nightcore)", "Nightcore Reality", "Nightcore - Empty"),
    ("The Rolling Stones", "(I Can't Get No) Satisfaction", "Rolling Stones", "I Can't Get No Satisfaction"),
    ("Oasis", "Live Forever", "Oasis", "Oasis - Live Forever (Official HD Remastered Video)"),
    ("Oasis", "Live Forever", "Britpop Archive", "Oasis - Live Forever"),
    ("Logic", "Under Pressure, Pt. 2", "Logic", "Under Pressure (Part II)"),
    ("Joji", "SLOW DANCING IN THE DARK (Loud Luxury Remix)", "Joji", "Joji - SLOW DANCING IN THE DARK - Loud Luxury Remix"),
    ("Black Sabbath", "Black Sabbath", "Black Sabbath", "Black Sabbath - Black Sabbath"),
    ("LSD", "Audio", "LSD", "LSD - Audio (Official Video) ft. Sia, Diplo, Labrinth"),
    ("Lana Del Rey", "Video Games", "LanaDelReyVEVO", "Lana Del Rey - Video Games"),
    ("Ed Sheeran", "÷", "Ed Sheeran", "÷"),
    ("!!!", "Heart of Hearts", "!!!", "Heart of Hearts"),
    ("Sub Urban", "Cradles", "𝔰𝔲𝔟 𝔲𝔯𝔟𝔞𝔫", "𝔠𝔯𝔞𝔡𝔩𝔢𝔰"),
    ("", "夜空", "ヨルシカ", "夜空"),
]
OTHER = [
    ("ヨルシカ", "Starlight", "Muse", "Starlight"),                       # the artist's letters were dropped, and with them the question
    ("Muse", "Starlight", "ヨルシカ", "Starlight"),
    ("ヨルシカ", "夜空", "ヨルシカ", "夜行"),
    ("ヨルシカ", "夜空", "ヨルシカ", "夜空のムコウ"),
    ("!!!", "Heart of Hearts", "Somebody", "Heart of Hearts"),
    ("Muse", "Starlight", "Muse", "Starlight (Live)"),
    ("Muse", "Starlight (Live)", "Muse", "Starlight"),
    ("Muse", "Starlight", "Muse", "Starlight - Live at Rome Olympic Stadium"),
    ("Muse", "Starlight", "Muse", "Starlight - Live"),
    ("Kentenshi", "Paranoia", "KENTENSHI", "(SPED UP) kentenshi - paranoia (remix)"),
    ("Kentenshi", "Paranoia", "KENTENSHI", "kentenshi - paranoia (slowed)"),
    ("Kentenshi", "Paranoia (slowed)", "KENTENSHI", "kentenshi - paranoia (slowed + reverb)"),
    ("Kentenshi", "Paranoia (sped up)", "KENTENSHI", "kentenshi - paranoia"),
    ("Joji", "Slow Dancing in the Dark", "Joji", "Slow Dancing in the Dark (Loud Luxury Remix)"),
    ("Joji", "Slow Dancing in the Dark (Loud Luxury Remix)", "Joji", "Slow Dancing in the Dark (Oshi Remix)"),
    ("Adele", "Hello", "Adele", "Hello (cover by Some Singer)"),
    ("Adele", "Hello", "Adele", "Hello (Instrumental)"),
    ("Adele", "Hello", "Adele", "Hello - Acoustic"),
    ("Adele", "Hello", "Adele", "Hello (Demo)"),
    ("Adele", "Hello", "Lionel Richie", "Hello"),
    ("Taylor Swift", "Love", "Taylor Swift", "Love Story"),
    ("Taylor Swift", "Love Story", "Taylor Swift", "Love"),
    ("Logic", "Under Pressure, Pt. 1", "Logic", "Under Pressure, Pt. 2"),
    ("Logic", "Under Pressure", "Logic", "Under Pressure, Pt. 2"),
    ("Chopin", "Nocturne (No. 1)", "Chopin", "Nocturne (No. 2)"),
    ("Muse", "Starlight", "Museum", "Starlight"),
    ("Blur", "Song 2", "Blur", "Song"),
    ("Ed Sheeran", "÷", "Ed Sheeran", "×"),
    ("ヨルシカ", "夜空 (Live)", "ヨルシカ", "夜空"),
    ("YOASOBI", "Official Video", "YOASOBI", "夜に駆ける (Official Video)"),
    ("", "夜空", "ヨルシカ", "夜行"),
    ("Muse", "", "Muse", "Starlight"),
]


def song(title, artist, dur=200, sid="x1"):
    return {"nd_id": "n" + sid, "sid": sid, "rel": sid + ".mp3", "file": "", "lib": "/music", "title": title, "artist": artist,
            "genres": [], "duration": float(dur), "plays": 0}


class SameSong(unittest.TestCase):
    def test_the_song_itself_under_many_names(self):
        for a, t, la, lt in SAME:
            with self.subTest(search=(a, t), library=(la, lt)):
                self.assertTrue(samesong.same(a, t, la, lt))

    def test_another_song_or_version(self):
        for a, t, la, lt in OTHER:
            with self.subTest(search=(a, t), library=(la, lt)):
                self.assertFalse(samesong.same(a, t, la, lt))


class InTheLibrary(unittest.TestCase):
    def test_find_says_what_is_here(self):
        lib = [song("夜空", "ヨルシカ", 240), song("Starlight (Live)", "Muse", 242, "x2")]
        rows = [{"source": "ytm", "ext_id": "a" * 11, "artist": a, "title": t, "duration": d}
                for a, t, d in (("ヨルシカ", "夜空", 241), ("Muse", "Starlight", 240), ("Muse", "Starlight (Live)", 243))]
        get, here = songsearch.fold(rows, lib)
        self.assertEqual([r["title"] for r in here], ["夜空", "Starlight (Live)"])
        self.assertEqual([r["title"] for r in get], ["Starlight"])

    def test_the_right_version_is_found_behind_the_wrong_one(self):
        lib = [song("Starlight (Live)", "Muse", 240), song("Muse - Starlight", "Muse", 240, "x2")]
        self.assertEqual(catalog.find_local(lib, "Muse", "Starlight", 240)["sid"], "x2")

    def test_the_length_still_counts(self):
        lib = [song("夜空", "ヨルシカ", 240)]
        self.assertIsNone(catalog.find_local(lib, "ヨルシカ", "夜空", 300))
        self.assertIsNotNone(catalog.find_local(lib, "ヨルシカ", "夜空"))

    def test_picked_artists_without_latin_letters_stay_apart(self):
        lib = [dict(song("t%d" % i, a, 200, "s%d" % i), plays=1) for i, a in enumerate(["ヨルシカ", "Кино", "Muse"])]
        self.assertEqual([s["artist"] for s in catalog.spread_pick(lib, [], ["ヨルシカ"], 5, seed=1)], ["ヨルシカ"])

    def test_an_artists_top_songs_keep_every_title(self):
        rows = [{"artist": "ヨルシカ", "title": t, "duration": 200} for t in ("夜空", "夜行", "夜空")]
        rows.append({"artist": "Muse", "title": "Starlight", "duration": 200})
        with mock.patch.object(songsearch, "_ytmusic", side_effect=RuntimeError), \
                mock.patch.object(songsearch, "search_yt_fallback", return_value=rows):
            self.assertEqual([r["title"] for r in songsearch.artist_top("ヨルシカ")[1]], ["夜空", "夜行"])


class BlockedWords(unittest.TestCase):
    def blocked(self, term, artist, title):
        cfg = {"youtube_music": True, "soundcloud": True, "max_minutes": 60, "blocked_terms": [term]}
        return bool(reqqueue.check_item({"source": "ytm", "ext_id": "a" * 11, "artist": artist, "title": title, "duration": 200}, cfg))

    def test_words_in_any_script(self):
        for term, title, want in (("夜空", "夜空", True), ("夜空", "夜空のムコウ", True), ("夜空", "青空", False), ("кино", "Кино", True),
                                  ("кино", "Кинотеатр", False), ("café", "Café del Mar", True), ("café", "Cafeteria", False),
                                  ("ultra slowed", "Song (slowed)", False), ("!!", "Song!!", False)):
            with self.subTest(term=term, title=title):
                self.assertEqual(self.blocked(term, "Somebody", title), want)


if __name__ == "__main__":
    unittest.main()
