"""25 Dec 2026 (roadmap 86f): what opening the listener page in a real browser with untagged and self-brought music showed."""
import json
import sqlite3
import time
import unittest
from pathlib import Path
from unittest import mock

from sonomill.listening import digest
from sonoweb import mydash

STATIC = Path(mydash.__file__).parent / "static"


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


class Genres(unittest.TestCase):
    """Top genres said "(no genre)" for somebody whose own files carry genres."""

    def songs(self, results=None, genres=None):
        with mock.patch.object(digest, "read_last", lambda p: (results or {}) if p == digest.RESULTS else {}), \
                mock.patch.object(digest, "full_positions", lambda: {}):
            return digest.build_songs({"songs": [("n1", "A/one.mp3", "One", "Tide", 200, ""), ("n2", "A/two.mp3", "Two", "[Unknown Artist]", 200, "")],
                                       "genres": genres or {}})[0]

    def test_the_files_genre_counts_where_sonomill_gave_none(self):
        s = self.songs({"one": {"genres": ["phonk"]}}, {"n1": ["Jazz"], "n2": ["Phonk", "Soca"]})
        self.assertEqual(s["one"]["genres"], ["phonk"], "Sonomill's own answer wins")
        self.assertEqual(s["two"]["genres"], ["phonk", "Soca"], "one spelling per genre")

    def test_without_the_files_genres_nothing_changes(self):
        self.assertEqual(self.songs()["one"]["genres"], [])

    def test_a_missing_artist_is_no_artist(self):
        self.assertEqual([self.songs()[k]["artist"] for k in ("one", "two")], ["Tide", ""])

    def test_read_from_navidromes_tags(self):
        con = sqlite3.connect(":memory:")
        con.execute("create table media_file(id text, library_id int, missing int, tags text)")
        tag = lambda *v: json.dumps({"genre": [{"id": "x", "value": g} for g in v]})
        con.executemany("insert into media_file values(?,?,?,?)", [("a", 1, 0, tag("Jazz", "Soca", "Jazz")), ("b", 1, 0, tag("Music")), ("c", 2, 0, tag("Jazz")),
                                                                  ("d", 1, 0, "not json"), ("e", 1, 0, None), ("f", 1, 1, tag("Jazz"))])
        self.assertEqual(digest._file_genres(con, " library_id in (?) ", [1]), {"a": ["Jazz", "Soca"]})
        con.execute("alter table media_file drop column tags")
        with mock.patch("builtins.print"):
            self.assertEqual(digest._file_genres(con, " library_id in (?) ", [1]), {})
        con.close()


class Home(unittest.TestCase):
    def last(self, album, songs=()):
        sub = mock.Mock()
        sub.call.side_effect = lambda view, **kw: {"getAlbumList2.view": {"albumList2": {"album": [album]}}, "getAlbum.view": {"album": {"song": list(songs)}}}.get(view, {})
        return mydash.now({"uid": "u7", "username": "lis"}, sub, browser=(None, None), at=time.time())

    def test_a_nameless_album_shows_the_song(self):
        songs = [{"title": "Old", "played": "2026-12-20T10:00:00Z"}, {"title": "Low Tide", "artist": "[Unknown Artist]", "coverArt": "mf-1", "played": "2026-12-24T10:00:00Z"},
                 {"title": "Never"}]
        self.assertEqual(self.last({"id": "al", "name": "[Unknown Album]", "artist": "[Unknown Artist]"}, songs),
                         {"playing": False, "song": "Low Tide", "artist": "", "cover": "mf-1"})

    def test_an_album_with_a_name_stays(self):
        n = self.last({"id": "al", "name": "Slow Orbit", "artist": "[Unknown Artist]"})
        self.assertEqual((n["album"], n["artist"]), ("Slow Orbit", ""))

    def test_nothing_is_called_no_genre_or_unknown(self):
        d = {"history": {"plays": 9}, "genres": {"genres": [{"genre": "(no genre)", "plays": 8}, {"genre": "Jazz", "plays": 1}]},
             "artists": {"top": [{"artist": "(unknown)", "plays": 8}, {"artist": "[Unknown Artist]", "plays": 3}, {"artist": "Tide", "plays": 1}]}}
        with mock.patch.object(mydash, "_state", lambda uid: Path("nowhere")), mock.patch.object(mydash, "_read_json", lambda p, default=None: d):
            s = mydash.stats("u7")
        self.assertEqual(([g["genre"] for g in s["genres"]], [a["artist"] for a in s["artists"]]), (["Jazz"], ["Tide"]))


class Page(unittest.TestCase):
    def test_words_and_looks(self):
        home, look, css = read("home.js"), read("look.js"), read("style.css")
        self.assertNotIn("(server default)", home)                        # cut off in the box on a phone
        self.assertNotIn('hourName(hr))}–', home)
        self.assertNotIn("17 px", look)
        self.assertIn(".vchoice .primary .small { color: inherit;", css)   # grey on black could not be read
        self.assertIn(".ranked li span:last-child { flex: none;", css)     # "8 plays" broke over two lines
        self.assertIn("grid-auto-flow: dense", css.split("#youBody {")[1].split("}")[0])


if __name__ == "__main__":
    unittest.main()
