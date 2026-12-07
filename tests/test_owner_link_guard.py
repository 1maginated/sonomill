"""BUG-08 (7 Dec 2026): the owner's main/Gym link cannot be "changed" in the dashboard while sync.ps1 reads it."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

from panels import listeners as L  # noqa: E402

YT = "https://www.youtube.com/playlist?list=PLabcdefghijklmnop"


class Ctx:
    is_local, proxied = True, False

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise RuntimeError("confirm: " + sentence)

    def log(self, msg):
        pass


class OwnerLinkGuardTest(unittest.TestCase):
    def setUp(self):
        owner = L.U.OWNER_UID
        self.cfg = {"users": [{"uid": owner, "sources": [{"id": "main", "role": "main"}, {"id": "p2", "role": "extra"}]}]}
        self.saved = []
        adm = mock.Mock()
        adm._load.return_value = {}
        adm._save.side_effect = lambda path, data, *a: self.saved.append(data)
        self.patches = [mock.patch.object(L, "_raw", lambda: self.cfg), mock.patch.object(L, "_adm", lambda: adm)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def act(self, sid):
        return L._act("link", {"uid": L.U.OWNER_UID, "sid": sid, "youtube": YT, "confirmed": True}, Ctx())

    def test_windows_scheduler_refuses_main_link(self):
        with mock.patch.object(L.U.sonopaths, "SCHEDULER", "windows"):
            with self.assertRaisesRegex(L._Bad, "sync.ps1"):
                self.act("main")
            self.assertEqual(self.saved, [])
            self.assertEqual(self.act("p2")[0], 200)            # the owner's extras are still set here

    def test_builtin_scheduler_saves_main_link(self):
        with mock.patch.object(L.U.sonopaths, "SCHEDULER", "builtin"):
            self.assertEqual(self.act("main")[0], 200)
        self.assertEqual(self.saved[-1][L.U.OWNER_UID]["sources"]["main"], YT)


if __name__ == "__main__":
    unittest.main()
