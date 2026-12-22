r"""Playlist files follow a moved song (22 Dec 2026): sonomill/ops/list_paths.py. Temp library only.
    python -m unittest tests.test_list_paths -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonomill.ops import list_paths as LP  # noqa: E402


class Repoint(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.lib = Path(self.td.name).resolve() / "lib"
        self.lib.mkdir()

    def put(self, rel, data):
        p = self.lib / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def test_lists_in_the_root_and_in_folders(self):
        a = self.put("Main.m3u8", "#EXTM3U\n#EXTINF:1,Mine/a.mp3\nMine/a.mp3\nMine/\u00e9.mp3\n".encode())
        b = self.put("_playlists/u2/x.m3u8", b"../../Mine/a.mp3\n")
        c = self.put("Mine/here.m3u", b"a.mp3\r\nb.mp3")
        d = self.put("other.m3u8", b"Mine/b.mp3\n")
        before = d.stat().st_mtime_ns
        self.assertEqual(LP.repoint(self.lib, {"Mine/a.mp3": "Mine/a.flac"}), 3)
        self.assertEqual(a.read_bytes(), "#EXTM3U\n#EXTINF:1,Mine/a.mp3\nMine/a.flac\nMine/\u00e9.mp3\n".encode())
        self.assertEqual(b.read_bytes(), b"../../Mine/a.flac\n")
        self.assertEqual(c.read_bytes(), b"a.flac\r\nb.mp3")
        self.assertEqual(d.stat().st_mtime_ns, before)

    def test_other_ways_to_write_a_path(self):
        whole = str(self.lib / "Mine/a.mp3")
        f = self.put("x.m3u", (whole + "\nMine\\a.mp3\n./MINE/A.mp3\nhttps://x.example/Mine/a.mp3\n").encode())
        LP.repoint(self.lib, {"Mine/a.mp3": "New/a.mp3"})
        self.assertEqual(f.read_text(encoding="utf-8").splitlines(),
                         [(self.lib / "New/a.mp3").as_posix() if "\\" not in whole else str(self.lib / "New/a.mp3"),
                          "New\\a.mp3", "New/a.mp3", "https://x.example/Mine/a.mp3"])

    def test_encodings_are_kept(self):
        bom = self.put("bom.m3u8", b"\xef\xbb\xbfMine/a.mp3\n")
        old = self.put("latin.m3u", "Mine/a.mp3\nMine/\u00e9.mp3\n".encode("latin-1"))
        LP.repoint(self.lib, {"Mine/a.mp3": "Mine/\u00fc.mp3"})
        self.assertEqual(bom.read_bytes(), b"\xef\xbb\xbf" + "Mine/\u00fc.mp3\n".encode())
        self.assertEqual(old.read_bytes(), "Mine/\u00fc.mp3\nMine/\u00e9.mp3\n".encode("latin-1"))

    def test_a_swap_of_two_names_and_nothing_to_do(self):
        f = self.put("x.m3u8", b"a.mp3\nb.mp3\n")
        self.assertEqual(LP.repoint(self.lib, {"a.mp3": "b.mp3", "b.mp3": "a.mp3"}), 1)
        self.assertEqual(f.read_bytes(), b"b.mp3\na.mp3\n")
        self.assertEqual(LP.repoint(self.lib, {}), 0)
        self.assertEqual(LP.repoint(self.lib, {"a.mp3": "a.mp3"}), 0)


if __name__ == "__main__":
    unittest.main()
