r"""curator_apply per-user isolation (22 Nov 2026, MU-06 / docs/NEXT10_20261122.md item 4).

The nightly run logs in as the service admin, and an admin's getPlaylists returns EVERY user's playlists. Before 22 Nov a
failed lookup of the user's Navidrome login made the filter keep all of them, so a run for u2 could adopt (rename) u1's or
u3's "[Brain] " lists and count their lists against u2's cap. A list without an "owner" field was also taken as u2's.

Everything runs through curator_apply.main() against a fake Navidrome; nothing real is opened or written:
  - login, the Navidrome client, the song-id map, the playlist snapshot, the registry save and the hand-over are replaced;
  - users.current/get/multiuser/nd_user_name are patched, so users.json and navidrome.db are never read for these values;
  - the slate and the log file live in a temporary folder; brainreg.save fails the test if anything reaches it.
Expected on the 21 Nov code: test_lookup_fails_writes_nothing and test_runs_only_on_own_lists fail (other users' lists
are adopted); they pass after the fail-closed change.
"""
import json, os, shutil, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.discovery import curator_apply as ca  # noqa: E402

LOGINS = {"u1": "owner-login", "u2": "second-login", "u3": "third-login"}

# id, name, owner login (None = the field is missing)
PLAYLISTS = [
    ("p1", "[Brain] Old Mix", "owner-login"),
    ("p2", "Daily Mix 1", "owner-login"),
    ("p3", "[Brain] Late Night", "third-login"),
    ("p4", "Road Trip", "second-login"),
    ("p5", "[Brain] Orphan", None),
    ("p6", "[Brain] Mine", "second-login"),
]
WRITES = {"createPlaylist", "updatePlaylist", "deletePlaylist"}


class FakeND:
    """Stands in for recommend_apply.ND: answers playlists() and records every call."""
    def __init__(self, *a, **k):
        self.calls = []

    def call(self, method, **kw):
        self.calls.append((method, kw))
        return {}

    def playlists(self):
        out = []
        for i, n, o in PLAYLISTS:
            p = {"id": i, "name": n}
            if o is not None:
                p["owner"] = o
            out.append(p)
        return out

    def songs(self, pid):
        return []

    def writes(self):
        return [(m, kw) for m, kw in self.calls if m in WRITES]

    def touched(self):
        return {kw.get("playlistId") or kw.get("id") for _m, kw in self.writes()}


class CuratorIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="curator-iso-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        slate = self.tmp / "brain-slate.json"
        slate.write_text(json.dumps({"generated": time.time(), "slate": []}), encoding="utf-8")
        self.nd = None
        self.snapshots, self.saved = [], []

        def make_nd(*a, **k):
            self.nd = FakeND()
            return self.nd

        def no_save(reg):
            raise AssertionError("the real brain registry must not be written in a test")

        u = ca._users
        for target, attr, value in [
            (sys, "argv", ["curator_apply.py", "--apply"]),
            (ca, "SLATE", slate),
            (ca, "LOG", self.tmp / "curator-apply.log"),
            (ca, "login", lambda: ("service", "not-a-password")),
            (ca, "ND", make_nd),
            (ca, "nd_ids", lambda: {}),
            (ca, "snapshot", lambda nd, existing: self.snapshots.append(list(existing)) or "snap"),
            (ca, "save_registry", lambda **kw: self.saved.append(kw)),
            (ca, "_give_to_user", lambda owned: None),
            (ca.brainreg, "load", lambda: {"owned": {}, "lists": {}}),
            (ca.brainreg, "save", no_save),
            (ca.brainreg, "slots", lambda reg=None: {"brain_slots": 3}),
            (u, "current", lambda: "u2"),
            (u, "get", lambda uid: {"uid": uid, "delivery": "navidrome", "budgets": {}}),
        ]:
            p = mock.patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)

    def _run(self, multi, lookup_ok):
        def name(uid, con=None):
            if not lookup_ok:
                raise RuntimeError("snapshot unreadable")
            return LOGINS[uid]
        with mock.patch.object(ca._users, "multiuser", lambda: multi), \
             mock.patch.object(ca._users, "nd_user_name", name):
            ca.main()
        return self.nd

    def _log(self):
        f = self.tmp / "curator-apply.log"
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def test_lookup_fails_writes_nothing(self):
        nd = self._run(multi=True, lookup_ok=False)
        self.assertEqual(nd.writes(), [], "a failed login lookup must write nothing")
        self.assertEqual(self.snapshots, [])
        self.assertEqual(self.saved, [])
        self.assertIn("fail closed", self._log())

    def test_runs_only_on_own_lists(self):
        nd = self._run(multi=True, lookup_ok=True)
        self.assertEqual(nd.touched(), {"p6"}, "only u2's own [Brain] list may be adopted")
        self.assertEqual([n for _i, n in self.snapshots[0]], ["Road Trip", "[Brain] Mine"],
                         "the run must see only u2's playlists (not u1's, u3's or one with no owner)")
        renamed = [kw.get("name") for m, kw in nd.writes() if m == "updatePlaylist"]
        self.assertEqual(renamed, ["Mine"])

    def test_one_account_unchanged(self):
        """Multi-user off: a failed lookup still means every playlist is this account's (the behaviour before multi-user)."""
        with mock.patch.object(ca, "plan", return_value=([], [])) as plan:
            self._run(multi=False, lookup_ok=False)
        existing = plan.call_args[0][2]
        self.assertEqual([i for i, _n in existing], [i for i, _n, _o in PLAYLISTS])


if __name__ == "__main__":
    unittest.main()
