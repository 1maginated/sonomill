r"""mixlist.stems() regression contract (25 Nov 2026, docs/designs/talk-vs-music.md T1, eng review D5 "R-stems", PL-03).

Four builders call mixlist.stems() to skip long video mixes (Daily mixes, Radio, Brain Radio, brain lists). These rows pin
today's behaviour before the talk change rewrites the function:
  (1) the same mix stems from digest\mix-exclude.json when no talk inputs exist
  (2) an empty set, never an exception, when that file is missing or corrupt
  (4) a set of file stems (strings)
Everything runs in a temporary folder: a temporary mix-exclude.json, users.json and sources folder. Nothing reads the
real digest, users.json, D:\Music or the library, and nothing writes outside the temporary folder.

Run:  python -m unittest tests.test_mixlist
To check these rows against another copy of mixlist.py (for example the pre-change backup), set SONO_MIXLIST_UNDER_TEST
to its path; rows that need the talk change skip themselves on a copy without it.
"""
import importlib.machinery, importlib.util, json, os, shutil, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixtures import REPO, load_script  # noqa: E402

MIXLIST = os.path.join(REPO, os.environ.get("SONO_MIXLIST_UNDER_TEST") or "sonomill/mixes/video_mixes.py")


def load_any(path, modname):
    """Import a source file whatever its extension (a backup such as mixlist.py.bak-talk-20261125 has no .py ending)."""
    loader = importlib.machinery.SourceFileLoader(modname, path)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(modname, loader))
    loader.exec_module(mod)
    return mod
A, B, C = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"       # 11-character ids, like YouTube's (file stems)


class StemsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-mixlist-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)      # runs even when the rest of setUp fails
        (self.tmp / "digest").mkdir()
        (self.tmp / "sources").mkdir()
        (self.tmp / "state").mkdir()
        self.clock = 1_700_000_000 * 10**9                   # explicit mtimes, so every rewrite changes the file signature
        self.users_json = self.tmp / "users.json"
        self.write_users({"u1": []})
        self.u = load_script("sonomill/core/users.py", "users_mixlist_t")
        self.u.CONFIG = self.users_json
        self.u.USERS_DIR = self.tmp / "users"
        self.u.state_dir = lambda uid=None: self.tmp / "state" / (uid or "u1")
        self.s = load_script("sonomill/fetch/sources.py", "sources_mixlist_t")
        self.s.users = self.u
        self.s.SOURCES_DIR = self.tmp / "sources"
        self.s.OWNER_MAIN_IDS = self.tmp / "playlist-ids.txt"
        self.s.OWNER_GYM_IDS = self.tmp / "gym-playlist-ids.txt"
        self.s.OWNER_LIBRARY = self.tmp / "owner-library"     # stands in for FULL PLAYLIST V2 (never the real one)
        self.s.OWNER_LIBRARY.mkdir()
        self.m = self.load_mixlist()

    def load_mixlist(self):
        """A fresh mixlist module (a new process, as far as its caches go), pointed at the temporary folder."""
        m = load_any(MIXLIST, "mixlist_t")
        d = self.tmp / "digest"
        m.OUT = d / "mix-exclude.json"
        m.TALK = d / "talk.json"                          # these names exist only after the talk change; harmless before
        m.TALK_OVERRIDES = d / "talk-overrides.json"
        m.TALK_OFF = d / "talk-off.flag"
        m.users, m.sources = self.u, self.s
        return m

    def put(self, path, data):
        """Write bytes (str or JSON-able) and give the file a new, later modification time."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = data.encode("utf-8") if isinstance(data, str) else json.dumps(data).encode("utf-8")
        path.write_bytes(raw)
        self.clock += 10**9
        os.utime(path, ns=(self.clock, self.clock))

    def write_mix(self, stems_):
        self.put(self.tmp / "digest" / "mix-exclude.json", {"count": len(stems_), "stems": stems_, "items": []})

    def write_users(self, sources_by_uid):
        """users.json with these users ({uid: [source dicts]}); every listener gets a Navidrome id."""
        recs = []
        for uid, srcs in sources_by_uid.items():
            r = {"uid": uid, "role": "owner" if uid == "u1" else "user", "sources": srcs}
            if uid != "u1":
                r["nd_user_id"] = "nd-" + uid
            recs.append(r)
        self.put(self.users_json, {"version": 1, "multiuser": True, "users": recs})


class TodayContract(StemsBase):
    """Rows (1), (2) and (4) of D5: green on the pre-change mixlist.py and after the talk change."""

    def test_1_same_mix_stems_without_talk_inputs(self):
        self.write_mix([A, B])
        self.assertEqual(self.m.stems(), {A, B})

    def test_1_empty_stems_list(self):
        self.put(self.tmp / "digest" / "mix-exclude.json", {"stems": None})
        self.assertEqual(self.m.stems(), set())

    def test_2_missing_file_gives_empty_set(self):
        self.assertEqual(self.m.stems(), set())

    def test_2_corrupt_file_gives_empty_set(self):
        self.put(self.tmp / "digest" / "mix-exclude.json", '{"stems": ["aaaaaaaaaaa", ')
        self.assertEqual(self.m.stems(), set())

    def test_2_undecodable_file_gives_empty_set(self):
        p = self.tmp / "digest" / "mix-exclude.json"
        p.write_bytes(b"\xff\xfe\x00garbage")
        self.assertEqual(self.m.stems(), set())

    def test_4_returns_a_set_of_file_stems(self):
        self.write_mix([A, B, A])
        got = self.m.stems()
        self.assertIsInstance(got, set)
        self.assertTrue(all(isinstance(s, str) for s in got))
        self.assertEqual(len(got), 2)


class TalkRows(StemsBase):
    """T2 + T13 (25 Nov 2026): talk stems, the live set, the off flag (D5 item 3), overrides (R2, D5 item 5), the last good
    set on a bad read (R3) and reload on change. They need the talk change, so they skip on the pre-change mixlist.py."""

    def setUp(self):
        super().setUp()
        if not hasattr(self.m, "talk_stems"):
            self.skipTest("this mixlist.py has no talk change")

    def ids(self, uid, sid, vids):
        self.put(self.tmp / "sources" / uid / (sid + ".ids"), "".join(v + "\n" for v in vids))

    def talk_json(self, verdicts, enabled=True):
        self.put(self.tmp / "digest" / "talk.json", {"enabled": enabled,
                                                     "items": {s: {"verdict": v} for s, v in verdicts.items()}})

    def overrides(self, data):
        self.put(self.tmp / "digest" / "talk-overrides.json", data)

    def p2(self, talk=True):
        src = {"platform": "youtube", "id": "p2", "role": "extra", "name": "Longer Videos/Podcasts"}
        if talk:
            src["kind"] = "talk"
        return src

    # ---- the live set (sources.talk_held)
    def test_marked_source_sole_held_stems_are_excluded(self):
        self.write_users({"u1": [self.p2()], "u2": [{"platform": "youtube", "id": "main"}]})
        self.ids("u1", "p2", [A, B])
        self.ids("u2", "main", [B])                       # B is also u2's: a song for everyone
        self.write_mix([C])
        self.assertEqual(self.m.talk_stems(), {A})
        self.assertEqual(self.m.stems(), {A, C})
        self.assertEqual(self.s.talk_held(), {"u1": {A}})

    def test_owner_gym_list_counts_as_a_holding(self):
        self.write_users({"u1": [], "u2": [{"platform": "youtube", "id": "p9", "kind": "talk"}]})
        self.ids("u2", "p9", [A, B])
        self.put(self.tmp / "gym-playlist-ids.txt", B + "\n")    # sync.ps1's Gym list: the owner holds B
        self.assertEqual(self.m.talk_stems(), {A})

    def owner_song(self, vid):
        """A song file in the owner's folder; the folder gets a new, later modification time."""
        d = self.s.OWNER_LIBRARY
        (d / (vid + ".mp3")).write_bytes(b"")
        self.clock += 10**9
        os.utime(d, ns=(self.clock, self.clock))

    def test_owner_library_song_is_not_a_listeners_talk(self):
        self.write_users({"u1": [], "u2": [{"platform": "youtube", "id": "p9", "kind": "talk"}]})
        self.ids("u2", "p9", [A, B])
        self.assertEqual(self.m.talk_stems(), {A, B})
        self.owner_song(B)                                # the owner adds B to their own list; it lands in their folder
        self.assertEqual(self.m.talk_stems(), {A}, "the folder change must reload without a restart")

    def test_owner_talk_download_in_owner_library_stays_talk(self):
        self.write_users({"u1": [self.p2()]})
        self.ids("u1", "p2", [A])
        self.owner_song(A)                                # p2 downloads go into FULL PLAYLIST V2 too
        self.assertEqual(self.m.talk_stems(), {A})

    def test_unmarked_source_adds_nothing(self):
        self.write_users({"u1": [self.p2(talk=False)]})
        self.ids("u1", "p2", [A])
        self.write_mix([B])
        self.assertEqual(self.m.stems(), {B})
        self.assertEqual(self.m.talk_stems(), set())

    def test_new_membership_is_picked_up_without_a_restart(self):
        self.write_users({"u1": [self.p2()]})
        self.ids("u1", "p2", [A])
        self.assertEqual(self.m.stems(), {A})
        self.ids("u1", "p2", [A, B])                      # the next sync accepted a new video
        self.assertEqual(self.m.stems(), {A, B})

    def test_users_json_change_takes_effect_on_the_next_call(self):
        self.write_users({"u1": [self.p2(talk=False)]})
        self.ids("u1", "p2", [A])
        self.assertEqual(self.m.talk_stems(), set())
        self.write_users({"u1": [self.p2()]})             # the owner marks p2 as talk
        self.assertEqual(self.m.talk_stems(), {A})
        self.write_users({"u1": [self.p2(talk=False)]})   # and unmarks it
        self.assertEqual(self.m.talk_stems(), set())

    # ---- talk.json and reload
    def test_talk_json_talk_verdicts_only(self):
        self.talk_json({A: "talk", B: "song", C: "unsure"})
        self.write_mix([C])
        self.assertEqual(self.m.talk_stems(), {A})
        self.assertEqual(self.m.stems(), {A, C})

    def test_talk_json_disabled_gives_no_talk_stems(self):
        self.talk_json({A: "talk"}, enabled=False)
        self.assertEqual(self.m.talk_stems(), set())

    def test_mix_exclude_change_reloads(self):
        self.write_mix([A])
        self.assertEqual(self.m.stems(), {A})
        self.write_mix([A, B])
        self.assertEqual(self.m.stems(), {A, B})

    # ---- D5 item (3): the off flag
    def test_3_off_flag_removes_talk_stems_only(self):
        self.write_users({"u1": [self.p2()]})
        self.ids("u1", "p2", [C])
        self.talk_json({B: "talk"})
        self.overrides({"items": {"ddddddddddd": {"verdict": "talk"}}})
        self.write_mix([A])
        self.assertEqual(self.m.stems(), {A, B, C, "ddddddddddd"})
        flag = self.tmp / "digest" / "talk-off.flag"
        flag.write_bytes(b"")
        self.assertEqual(self.m.stems(), {A})
        self.assertEqual(self.m.talk_stems(), set())
        self.assertEqual(self.m.mix_stems(), {A})
        flag.unlink()
        self.assertEqual(self.m.stems(), {A, B, C, "ddddddddddd"})

    # ---- R2, D5 item (5): overrides change talk stems only
    def test_5_overrides_never_change_mix_stems(self):
        self.write_mix([A, B])
        self.talk_json({A: "talk", C: "talk"})
        self.overrides({"items": {A: {"verdict": "song"}, B: {"verdict": "song"}, C: {"verdict": "song"}}})
        self.assertEqual(self.m.stems(), {A, B})
        self.assertEqual(self.m.talk_stems(), set())
        self.assertEqual(self.m.mix_stems(), {A, B})

    def test_override_precedence_over_live_set_and_talk_json(self):
        self.write_users({"u1": [self.p2()]})
        self.ids("u1", "p2", [B, C])
        self.talk_json({"eeeeeeeeeee": "talk"})
        self.overrides({"items": {C: {"verdict": "song"}, "eeeeeeeeeee": {"verdict": "song"}, A: {"verdict": "talk"}}})
        self.assertEqual(self.m.talk_stems(), {A, B})

    def test_override_rows_later_row_wins(self):
        self.talk_json({A: "talk"})
        self.overrides([{"stem": A, "verdict": "song"}, {"stem": B, "verdict": "talk"}, {"stem": B, "verdict": None}])
        self.assertEqual(self.m.talk_stems(), set())

    # ---- R3: keep the last good set on an unreadable input; fail open with no good read yet
    def test_r3_corrupt_overrides_keep_the_last_good_overrides(self):
        self.talk_json({A: "talk"})
        self.overrides({"items": {A: {"verdict": "song"}}})
        self.assertEqual(self.m.talk_stems(), set())
        self.overrides('{"items": {')                    # caught half-written
        self.assertEqual(self.m.talk_stems(), set(), "the 'Actually a song' must stay in force")
        self.m = self.load_mixlist()                      # a fresh process: no good read yet, so overrides are ignored
        self.assertEqual(self.m.talk_stems(), {A})

    def test_r3_corrupt_talk_json_keeps_the_last_good_set(self):
        self.talk_json({A: "talk"})
        self.assertEqual(self.m.talk_stems(), {A})
        self.put(self.tmp / "digest" / "talk.json", '{"items": {"aaa')
        self.assertEqual(self.m.talk_stems(), {A})
        self.m = self.load_mixlist()
        self.assertEqual(self.m.talk_stems(), set())

    def test_r3_unreadable_users_json_keeps_the_last_live_set(self):
        self.write_users({"u1": [self.p2()]})
        self.ids("u1", "p2", [A])
        self.write_mix([B])
        self.assertEqual(self.m.stems(), {A, B})
        self.put(self.users_json, '{"users": [')
        self.assertIsNotNone(self.u.load_error())
        self.assertEqual(self.m.stems(), {A, B})
        self.m = self.load_mixlist()
        self.assertEqual(self.m.stems(), {B})

    def test_r3_mix_stems_have_no_memory(self):
        """Mix stems follow mix-exclude.json exactly as before: a broken file gives no mix stems, even after a good read."""
        self.write_mix([A])
        self.assertEqual(self.m.stems(), {A})
        self.put(self.tmp / "digest" / "mix-exclude.json", "{")
        self.assertEqual(self.m.stems(), set())


if __name__ == "__main__":
    unittest.main()
