r"""21 Dec 2026 (onboarding testing, 3): Navidrome run without Docker has no /music or /listeners. A listener's own library
used to be created as /listeners/<uid>, a path that only exists inside the container, so POST /api/library failed (HTTP 400)
and the new listener saw no music. ndread.roots() now reads how this Navidrome names its libraries."""
import os
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_listener_writes import FakeNative, ListenerCase  # noqa: E402  (also puts the repo on sys.path)

from sonomill.accounts import library as ll  # noqa: E402
from sonomill.accounts import navidrome as nd_admin  # noqa: E402
from sonomill.core import ndread  # noqa: E402
from sonomill.accounts import shared as sc  # noqa: E402


def con_with(*paths):
    c = sqlite3.connect(":memory:")
    c.execute("create table library (id integer primary key, path text)")
    c.executemany("insert into library (path) values (?)", [(p,) for p in paths])
    return c


class Roots(unittest.TestCase):
    def setUp(self):
        ndread._ROOTS.clear()
        self.addCleanup(ndread._ROOTS.clear)

    def test_docker_keeps_its_paths(self):
        self.assertEqual(ndread.roots(con_with("/music", "/listeners/u2"), refresh=True), ("/music", "/listeners"))

    def test_native_uses_library_one_and_the_host_folder(self):
        music, lroot = ndread.roots(con_with(r"D:\Music\library", r"D:\Music\listeners\u2"), refresh=True)
        self.assertEqual(music, r"D:\Music\library")
        self.assertEqual(lroot, str(ndread.sonopaths.MUSIC / "listeners"))

    def test_unreadable_keeps_docker(self):
        with mock.patch.object(ndread, "connect", side_effect=OSError("no db")):
            self.assertEqual(ndread.roots(refresh=True), ("/music", "/listeners"))

    def test_config_wins(self):
        with mock.patch.object(ndread.sonopaths, "CFG", {"navidrome_paths": {"music": "/srv/m", "listeners": "/srv/l"}}):
            self.assertEqual(ndread.roots(con_with("/music"), refresh=True), ("/srv/m", "/srv/l"))

    def test_path_helpers(self):
        self.assertEqual(ndread.join("/listeners", "u2"), "/listeners/u2")
        self.assertEqual(ndread.join(r"D:\Music\listeners", "_shared", "old"), r"D:\Music\listeners\_shared\old")
        self.assertTrue(ndread.under(r"D:\Music\Library\a.m3u8", r"d:\music\library"))
        self.assertTrue(ndread.under("/music/a.m3u8", "/music"))
        self.assertFalse(ndread.under("/musicx/a.m3u8", "/music"))
        self.assertFalse(ndread.under("/Music/a.m3u8", "/music"))            # a posix path keeps its letter case
        self.assertTrue(ndread.same(r"D:\Music\library\\", "d:/music/library"))


class NativeSetup(ListenerCase):
    LIB = r"D:\Music\library"

    def setUp(self):
        super().setUp()
        self.lroot = str(ndread.sonopaths.MUSIC / "listeners")
        u3 = ndread.join(self.lroot, "u3")
        self.api = FakeNative(libs=[{"id": 1, "path": self.LIB}, {"id": 5, "path": u3}],
                              grants={"nd-owner": [1, 5], "nd-u2": [1], "nd-u3": [5]}, admins={"nd-svc"})
        for p in (mock.patch.object(nd_admin, "connect", lambda *a, **k: self.api),
                  mock.patch.object(ndread, "roots", lambda con=None, refresh=False: (self.LIB, self.lroot))):
            p.start()
            self.addCleanup(p.stop)

    def test_setup_makes_a_host_path_library(self):
        ll.setup("u2", apply=True, log=lambda *_: None)
        want = ndread.join(self.lroot, "u2")
        lib = next(l for l in self.api.libs if l["path"] == want)
        self.assertNotIn("/listeners/u2", [l["path"] for l in self.api.libs])
        self.assertEqual(self.api.grants["nd-u2"], [lib["id"]])
        self.assertEqual(self.api.grants["nd-owner"], [1], "the owner keeps only the owner's library")

    def test_library_path_and_collections(self):
        self.assertEqual(ndread.library_path("u1"), self.LIB)
        self.assertEqual(ndread.library_path("u2"), ndread.join(self.lroot, "u2"))
        c = {"slug": "old-country"}
        self.assertEqual(sc.nd_path(c), ndread.join(self.lroot, "_shared", "old-country"))
        self.assertTrue(sc.is_shared_path(ndread.join(self.lroot, "_shared", "old-country")))
        self.assertFalse(sc.is_shared_path(ndread.join(self.lroot, "u2")))


if __name__ == "__main__":
    unittest.main()
