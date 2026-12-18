"""songkey pins (roadmap 48g step 2, 18 Dec 2026): a song Sonomill renames keeps its key, so no store is rewritten."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import songkey  # noqa: E402


@pytest.fixture
def pinfile(tmp_path, monkeypatch):
    f = tmp_path / "nav" / "song-key-pins.json"
    monkeypatch.setenv("SONO_KEY_PINS", str(f))
    songkey.pins(force=True)
    yield f
    monkeypatch.delenv("SONO_KEY_PINS")
    songkey.pins(force=True)


LIB = "/music/lib"


def test_no_pin_file_changes_nothing(pinfile):
    assert not pinfile.exists()
    assert songkey.of("A/B/01 Song.mp3") == "01 Song"
    assert songkey.of("x/abc.flac").startswith("f-")
    assert songkey.pins() == {}


def test_a_renamed_flac_keeps_its_key(pinfile):
    old_key = songkey.of("Downloads/track1.flac")
    out = songkey.pin({"Downloads/track1.flac": "Artist/Album/01 Song.flac"})
    assert out == {"artist/album/01 song.flac": old_key}
    assert songkey.of("Artist/Album/01 Song.flac") == old_key
    assert songkey.of("artist/album/01 song.FLAC") == old_key          # case does not matter
    saved = json.loads(pinfile.read_text())
    assert saved["version"] == 1 and saved["pins"] == {"artist/album/01 song.flac": old_key}


def test_a_renamed_mp3_keeps_its_file_name_key(pinfile):
    songkey.pin({"misc/Song (1).mp3": "Artist/Singles/Song.mp3"})
    assert songkey.of("Artist/Singles/Song.mp3") == "Song (1)"
    assert songkey.of("Artist/Singles/Song.mp3".replace("/", "\\")) == "Song (1)"


def test_absolute_paths_under_the_library(pinfile):
    songkey.pin({LIB + "/in/a.ogg": LIB + "/X/Y/a.ogg"}, root=LIB)
    want = songkey.of("in/a.ogg", root=LIB)
    assert songkey.of(LIB + "/X/Y/a.ogg", root=LIB) == want
    assert songkey.of("X/Y/a.ogg", root=LIB) == want


def test_renamed_twice_keeps_the_first_key(pinfile):
    first = songkey.of("a/one.flac")
    songkey.pin({"a/one.flac": "b/two.flac"})
    songkey.pin({"b/two.flac": "c/three.flac"})
    assert songkey.of("c/three.flac") == first
    assert "b/two.flac" not in songkey.pins()


def test_undo_by_pinning_the_reverse_moves(pinfile):
    first = songkey.of("a/one.flac")
    songkey.pin({"a/one.flac": "b/two.flac"})
    songkey.pin({"b/two.flac": "c/three.flac"})
    songkey.pin({"c/three.flac": "b/two.flac"})       # undo the second rename
    assert songkey.of("b/two.flac") == first
    songkey.pin({"b/two.flac": "a/one.flac"})         # and the first: back where it started, no pin needed
    assert songkey.pins() == {}
    assert songkey.of("a/one.flac") == first


def test_unpin(pinfile):
    songkey.pin({"a/x.flac": "b/x.flac", "a/y.flac": "b/y.flac"})
    assert songkey.unpin(["B/X.flac", "nope.flac"]) == 1
    assert list(songkey.pins()) == ["b/y.flac"]
    assert songkey.unpin([]) == 0


def test_sonomill_ids_and_bare_keys_are_untouched(pinfile):
    songkey.pin({"a/x.flac": "b/x.flac"})
    assert songkey.of("Main Playlist/dQw4w9WgXcQ.mp3") == "dQw4w9WgXcQ"
    assert songkey.of("dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert songkey.of("b/x.lrc") == "x.lrc"                    # not audio: not pinned


def test_another_process_writing_the_file_is_seen(pinfile, monkeypatch):
    pinfile.parent.mkdir(parents=True)
    pinfile.write_text(json.dumps({"pins": {"z/z.flac": "f-0123456789abcdef"}}))
    monkeypatch.setattr(songkey, "RECHECK", 0)
    assert songkey.of("Z/Z.flac") == "f-0123456789abcdef"


@pytest.mark.parametrize("text", ["not json", "[]", '{"pins": []}', '{"pins": {"": "k", "a.flac": ""}}'])
def test_a_broken_pin_file_means_no_pins(pinfile, text):
    pinfile.parent.mkdir(parents=True)
    pinfile.write_text(text)
    assert songkey.pins(force=True) == {}
    assert songkey.of("a.flac").startswith("f-")


def test_no_place_to_keep_pins(monkeypatch):
    monkeypatch.delenv("SONO_KEY_PINS", raising=False)
    monkeypatch.setattr(songkey, "_pins_file", lambda: "")
    with pytest.raises(RuntimeError):
        songkey.pin({"a.flac": "b.flac"})
    assert songkey.unpin(["a.flac"]) == 0


def test_default_place_is_next_to_the_app(monkeypatch):
    monkeypatch.delenv("SONO_KEY_PINS", raising=False)
    import sonopaths
    assert songkey._pins_file() == os.path.join(str(sonopaths.NAV), "song-key-pins.json")


def test_songs_for_vectors_lists_a_renamed_song_under_its_old_key(pinfile, tmp_path):
    lib = tmp_path / "lib"
    (lib / "Main Playlist").mkdir(parents=True)
    old = songkey.of("in/a.flac", root=str(lib))
    (lib / "X" / "Y").mkdir(parents=True)
    (lib / "X" / "Y" / "a.flac").write_bytes(b"x")
    songkey.pin({"in/a.flac": "X/Y/a.flac"}, root=str(lib))
    got = songkey.songs_for_vectors(lib / "Main Playlist", str(lib))
    assert list(got) == [old]
