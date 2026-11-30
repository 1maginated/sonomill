r"""Core-logic tests (21 Nov 2026, review item 8). Pure logic on temporary data: nothing here reads or writes the live database,
music files, playlists or the network.
    python -m unittest tests.test_core_logic -v
"""
import os, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

import songid                                  # noqa: E402
import project_state                           # noqa: E402


def _lib(rows):
    """A songid.Library from rows (id, title, artist, stem, plays, order[, duration]) with no tier files from digest\\."""
    with mock.patch.object(songid, "load_tiers", return_value={}), mock.patch.object(songid, "load_measured", return_value={}):
        return songid.Library(rows)


class SongIdentity(unittest.TestCase):
    """The owner's rules in songid.py's docstring (LST-04)."""

    def test_noise_words_do_not_change_identity(self):
        a = songid.parse("Blackhole Sun (Official Video) [4K]", "Nova")
        b = songid.parse("Blackhole Sun", "Nova")
        self.assertEqual(set(a["title"]), set(b["title"]))
        self.assertEqual(a["key"], b["key"])

    def test_math_bold_letters_fold_to_plain(self):
        self.assertEqual(songid.parse("\U0001d401\U0001d425\U0001d41a\U0001d41c\U0001d424")["title"], songid.parse("Black")["title"])

    def test_slowed_is_a_version_and_reverb_is_only_an_effect(self):
        p = songid.parse("Blackhole Sun (Slowed + Reverb)", "Nova")
        q = songid.parse("Blackhole Sun slowed", "Nova")
        self.assertEqual(p["tempo"], "slowed")
        self.assertEqual(p["tempo"], q["tempo"])
        self.assertNotEqual(p["key"][0], songid.parse("Blackhole Sun", "Nova")["key"][0])

    def test_same_song_other_upload_matches(self):
        lib = _lib([("id1", "Blackhole Sun", "Nova", "vidA", 3, 1)])
        m = lib.match("Nova - Blackhole Sun (Official Audio)")
        self.assertIn(m["how"], ("same", "ambiguous"))
        self.assertEqual(m["item"]["id"], "id1")

    def test_video_id_wins_over_words(self):
        lib = _lib([("id1", "Blackhole Sun", "Nova", "vidA", 0, 1), ("id2", "Something Else", "Other", "vidB", 9, 2)])
        m = lib.match("totally different title", video_id="vidB")
        self.assertEqual((m["how"], m["item"]["id"]), ("id", "id2"))

    def test_other_version_is_not_credited(self):
        lib = _lib([("id1", "Blackhole Sun (sped up)", "Nova", "vidA", 3, 1)])
        m = lib.match("Blackhole Sun", "Nova")
        self.assertEqual(m["how"], "version")          # owner rule: a different version is a different song

    def test_unrelated_title_is_none(self):
        lib = _lib([("id1", "Blackhole Sun", "Nova", "vidA", 3, 1)])
        self.assertEqual(lib.match("Quiet Harbour", "Lumen")["how"], "none")

    def test_pick_prefers_score_then_plays_then_oldest(self):
        a, b, c = {"plays": 1, "order": 1}, {"plays": 5, "order": 3}, {"plays": 5, "order": 2}
        self.assertIs(songid.pick([(0.9, a), (0.9, b), (0.9, c)])[1], c)
        self.assertIs(songid.pick([(0.95, a), (0.9, c)])[1], a)

    def test_listen_kinds(self):
        self.assertEqual(songid.listen_kind({"title": "x", "duration_ms": 30_000})[0], "clip")
        self.assertEqual(songid.listen_kind({"title": "x", "duration_ms": 12 * 60_000})[0], "long")
        self.assertEqual(songid.listen_kind({"title": "Naruto AMV edit", "duration_ms": 180_000})[0], "non_music")
        self.assertEqual(songid.listen_kind({"title": "Blackhole Sun", "duration_ms": 200_000})[0], "music")

    def test_video_id_from_url(self):
        self.assertEqual(songid.video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=3"), "dQw4w9WgXcQ")
        self.assertIsNone(songid.video_id("https://example.com/"))

    def test_split_title_table(self):
        """23 Nov 2026 (Discovery v2, eng review R1): one splitter for Mix rows, Takeout and browser listens. Real titles from
        digest/discovery/plan-2026-48.tsv and the 23 Nov YouTube Mix probe."""
        rows = [
            # a " - " inside brackets never splits; no other dash -> the channel is the artist
            (("MONTAGEM FEARLESS (Ultra Slowed) X ISAGI YOICHI (Blue Lock manga - anime edit)", "Phonk Lab"),
             ("Phonk Lab", "MONTAGEM FEARLESS (Ultra Slowed) X ISAGI YOICHI (Blue Lock manga - anime edit)")),
            (("pastel ghost dark beach ( slowed - reverb )", ""), ("", "pastel ghost dark beach ( slowed - reverb )")),
            # a side that is only a version bracket is not a title
            (("MONTAGEM APOLLO - ( Extreme Slowed )", "Gyoorx"), ("Gyoorx", "MONTAGEM APOLLO - ( Extreme Slowed )")),
            # plain "Artist - Title", junk brackets removed, version brackets kept (same as the old Takeout splitter)
            (("Camie - ENVY", ""), ("Camie", "ENVY")),
            (("Daft Punk - One More Time (Official Video)", "DaftPunkVEVO"), ("Daft Punk", "One More Time")),
            (("Arctic Monkeys - I Wanna Be Yours (Slowed)", "x"), ("Arctic Monkeys", "I Wanna Be Yours (Slowed)")),
            # "<name> - Topic" names the artist; VEVO is trimmed from a channel used as artist
            (("tesla (slowed electro mix)", "Fixupboy - Topic"), ("Fixupboy", "tesla (slowed electro mix)")),
            (("Back to Black", "AmyWinehouseVEVO"), ("AmyWinehouse", "Back to Black")),
            # CJK brackets count as brackets
            (("凛として時雨 / TK - TK from 凛として時雨 『unravel』 Music Video(Full Size)", ""),
             ("凛として時雨 / TK", "TK from 凛として時雨 『unravel』 Music Video(Full Size)")),
            # 23 Nov 2026 (owner: "two broken songs"): a side that is only version words is a version tag, invisible characters
            # and leading emoji go; the song name stays in the title (Discovery Trial/bR0dAK8ibTQ.mp3 was artist "​🎧 Addiction")
            (("​🎧 Addiction - Slowed + Reverb | Night Vibes", "ZAYNEX"), ("ZAYNEX", "Addiction (Slowed + Reverb)")),
            (("ms jackson - sped up", "somebody"), ("somebody", "ms jackson (sped up)")),
            (("Nightcore - Empty (Lyrics)", "Vibrant Nightcore"), ("Vibrant Nightcore", "Empty (Nightcore)")),
            (("NUNCA MUDA - Ultra Slowed to Perfection (PHONK)", "Shax"), ("Shax", "NUNCA MUDA (Ultra Slowed to Perfection) (PHONK)")),
            (("Arctic Monkeys - 505", ""), ("Arctic Monkeys", "505")),                    # a number is a title, not a version
            (("♥ grimes - 4ÆM [slowed + reverb] ♥", "art"), ("grimes", "4ÆM [slowed + reverb] ♥")),
        ]
        for (title, channel), want in rows:
            with self.subTest(title=title):
                self.assertEqual(songid.split_title(title, channel), want)

    def test_brackets_balanced(self):
        self.assertFalse(songid.brackets_balanced("MONTAGEM FEARLESS (Ultra Slowed) X ISAGI YOICHI (Blue Lock manga"))
        self.assertFalse(songid.brackets_balanced("anime edit)"))
        self.assertTrue(songid.brackets_balanced("Hollaback Girl (Slowed + Reverb)"))


class BacklogParser(unittest.TestCase):
    """docs/BACKLOG.md summary table -> dashboard items (review item 9)."""

    def test_status_words(self):
        f = project_state.backlog_status
        self.assertEqual(f("done 20 Nov (boot race fixed)"), "done")
        self.assertEqual(f("waiting-you (hardware checks)"), "waiting-you")
        self.assertEqual(f("implemented 20 Nov"), "waiting-time")
        self.assertEqual(f("registered; first run 21 Nov"), "waiting-time")
        self.assertEqual(f("idea (parked)"), "backlog")
        self.assertEqual(f("pinned 20 Nov (low)"), "backlog")
        self.assertEqual(f("needs a decision"), "ready")
        self.assertEqual(f("delivered"), "ready")          # word boundaries: 'live' inside 'delivered' must not count

    def test_table_rows(self):
        md = ("# Backlog\n\n## Summary table\n\n| ID | Title | Source | Status | Pri | Effort | Tracker id |\n|---|---|---|---|---|---|---|\n"
              "| NET-01 | Bind it | audit | done 20 Nov | 1 | S | net-bind |\n"
              "| OPS-02 | Roll report | audit | waiting-time | x | S | (none) |\n"
              "| (existing) | a, b, c | existing | unchanged | - | - | - |\n"
              "| NET-01 | Duplicate row | audit | ready | 1 | S | net-bind |\n\n## Status update\n| LST-03 | x | y | z | 1 | S | lst |\n")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "BACKLOG.md"; p.write_text(md, encoding="utf-8")
            items = project_state.backlog_md_items(p)
        self.assertEqual([i["id"] for i in items], ["net-bind", "ops-02"])
        self.assertEqual(items[0]["status"], "done")
        self.assertEqual(items[1]["priority"], 5)          # bad number -> default


class Config(unittest.TestCase):
    def test_env_overrides(self):
        import importlib, sonopaths
        with mock.patch.dict(os.environ, {"SONO_LAPTOP_IP": "10.9.9.9", "SONO_ND_DATA": r"X:\nd"}):
            sp = importlib.reload(sonopaths)
            self.assertEqual(sp.LAPTOP_IP, "10.9.9.9")
            self.assertEqual(sp.NDB, Path(r"X:\nd") / "navidrome.db")
            self.assertEqual(sp.LAPTOP_LMS, "http://10.9.9.9:1234")
        importlib.reload(sonopaths)


class TalkTitles(unittest.TestCase):
    """songid.is_talk_title: the talk words only (docs/designs/talk-vs-music.md, Q3/D4). Gameplay, trailer, reaction, clips and
    AMV edits are not talk."""

    def test_table(self):
        rows = [
            ("Joe Talks Podcast #12", True), ("The Daily Podcasts", True), ("Interview with an artist", True),
            ("Episode 3", True), ("Show Ep. 5", True), ("ep 12 recap", True), ("My Tokyo vlog", True),
            ("Evening News", True), ("Why it works: an essay", True), ("Cyberpunk 2077 settings explained", True),
            ("Intro lecture on logic", True), ("A documentary about bees", True), ("DOCUMENTARIES", True),
            ("Boss fight gameplay", False), ("Official trailer", False), ("Reaction to the new song", False),
            ("Best clips of the week", False), ("Song name (AMV edit)", False), ("Newsboys - Song", False),
            ("Stepping Stone", False), ("", False), (None, False),
        ]
        for text, want in rows:
            with self.subTest(text=text):
                self.assertIs(songid.is_talk_title(text), want)


class SnapshotReader(unittest.TestCase):
    def test_reads_a_copy_read_only(self):
        import ndread
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "src.db"
            c = sqlite3.connect(src); c.execute("create table t(x)"); c.execute("insert into t values (7)"); c.commit(); c.close()
            con = ndread.connect(src=src, row_factory=None)
            self.assertEqual(con.execute("select x from t").fetchone()[0], 7)
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("insert into t values (8)")          # mode=ro
            snap = Path(con.execute("pragma database_list").fetchone()[2])
            con.close()
            self.assertNotEqual(snap.resolve(), src.resolve())    # a copy, never the source itself
            self.assertNotEqual(snap.resolve(), ndread.SHARED.resolve())   # a test source never replaces the shared snapshot
            os.unlink(snap)


class DashboardAccess(unittest.TestCase):
    """dashboard/server.py: which callers count as this PC or the tailnet."""

    def _h(self, ip, host):
        import server
        h = server.Handler.__new__(server.Handler)
        h.client_address, h.headers = (ip, 5555), {"Host": host}
        return h

    def test_local_needs_loopback_ip_and_host(self):
        self.assertTrue(self._h("127.0.0.1", "127.0.0.1:4540")._is_local())
        self.assertTrue(self._h("127.0.0.1", "localhost:4540")._is_local())
        self.assertFalse(self._h("127.0.0.1", "evil.example:4540")._is_local())    # DNS rebinding
        self.assertFalse(self._h("100.x.y.z", "127.0.0.1:4540")._is_local())

    def test_tailnet_range(self):
        # 30 Nov 2026 (release prep): independent of this server's users.json owner_device_ips list
        import server
        from unittest import mock
        ip5, ip9 = ".".join(("100", "64", "0", "5")), ".".join(("100", "64", "0", "9"))   # built, so the export scrub leaves them
        with mock.patch.object(server, "_owner_device_ips", lambda: []):
            self.assertTrue(self._h(ip5, "x")._is_tailnet())
        with mock.patch.object(server, "_owner_device_ips", lambda: [ip9]):
            self.assertTrue(self._h(ip9, "x")._is_tailnet())
            self.assertFalse(self._h(ip5, "x")._is_tailnet())
        self.assertFalse(self._h("192.168.x.y", "x")._is_tailnet())
        self.assertFalse(self._h("not-an-ip", "x")._is_tailnet())


class PromptBoxGuards(unittest.TestCase):
    def test_denied_names(self):
        import agentcore
        for bad in ("gemini.key", "listen-receiver.token", "tavily-key.txt", "navidrome.db-wal", "x.py.bak-1", ".env"):
            self.assertTrue(agentcore.DENY_NAME.search(bad), bad)
        for ok in ("songid.py", "README.md", "playlist.ps1"):
            self.assertFalse(agentcore.DENY_NAME.search(ok), ok)
        self.assertTrue(agentcore.DENY_DIR.search(r"C:\navidrome\.git\config"))


if __name__ == "__main__":
    unittest.main()
