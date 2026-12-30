r"""ndread.py snapshot copies (22 Nov 2026, NEXT10 item 1 / OPS-09): private copies must not pile up.

When the shared snapshot cannot be replaced (another process has it open), snapshot_path() hands out a private copy. Until
22 Nov nothing deleted those, and 1,079 copies (27.7 GB) filled C:. Covered here, all in a temporary folder (the real cache
folder, the live navidrome.db and sonopaths are only patched, never touched):
  - a private copy is deleted by the next snapshot once its connection is closed, and at exit;
  - sweep() removes old closed copies and their sidecars and orphan sidecars, keeps young copies, nd-snapshot.db and
    anything that is not a copy, and its dry run deletes nothing;
  - on Windows a copy that is still open is kept and counted as in use;
  - a test or one-off source (not the live database) never sweeps the cache folder;
  - (30 Dec 2026) many threads reading at once never trip over each other's copies, and share one copy instead of making one each.
"""
import os, sqlite3, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.core import ndread  # noqa: E402

OLD = time.time() - 2 * ndread.SWEEP_AGE


def _db(path):
    c = sqlite3.connect(path); c.execute("create table t(x)"); c.execute("insert into t values (1)"); c.commit(); c.close()


def _touch(path, mtime=None):
    Path(path).write_bytes(b"x" * 10)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def _copies(folder):
    return sorted(n for n in os.listdir(folder) if n.startswith("nd-") and n != "nd-snapshot.db"
                  and not n.startswith("nd-snapshot.db"))


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ndread-test-"))
        self.cache = self.tmp / "cache"
        self.cache.mkdir()
        self.src = self.tmp / "navidrome.db"
        _db(self.src)
        shared = self.cache / "nd-snapshot.db"
        real_replace = os.replace

        def replace(a, b):
            if Path(b) == shared and self.block_shared:
                raise PermissionError("held open by a reader")
            return real_replace(a, b)
        self.block_shared = False
        for p in (mock.patch.object(ndread, "CACHE_DIR", self.cache), mock.patch.object(ndread, "SHARED", shared),
                  mock.patch.object(ndread.sonopaths, "NDB", self.src), mock.patch.object(ndread, "_PRIVATE", type(ndread._PRIVATE)()),
                  mock.patch.object(ndread, "_LAST_SWEEP", [0.0]), mock.patch.object(ndread.time, "sleep", lambda s: None),
                  mock.patch.object(ndread.os, "replace", replace)):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class PrivateCopies(Sandbox):
    def test_fallback_copy_is_removed_once_closed(self):
        self.block_shared = True
        c1 = ndread.connect(max_age=0, row_factory=None)
        p1 = c1.execute("pragma database_list").fetchone()[2]
        self.assertNotEqual(Path(p1).name, "nd-snapshot.db")          # the fallback really happened
        self.assertEqual(c1.execute("select x from t").fetchone()[0], 1)
        c1.close()
        c2 = ndread.connect(max_age=0, row_factory=None)              # housekeeping drops the closed first copy
        self.assertFalse(os.path.exists(p1))
        self.assertEqual(len(_copies(self.cache)), 1)
        c2.close()
        ndread._drop_own_copies()                                     # what atexit does
        self.assertEqual(_copies(self.cache), [])

    def test_shared_snapshot_used_when_replace_works(self):
        con = ndread.connect(max_age=0, row_factory=None)
        self.assertEqual(Path(con.execute("pragma database_list").fetchone()[2]).name, "nd-snapshot.db")
        con.close()
        self.assertEqual(_copies(self.cache), [])
        self.assertFalse(ndread._PRIVATE)

    def test_one_off_source_never_sweeps(self):
        other = self.tmp / "other.db"
        _db(other)
        with mock.patch.object(ndread, "sweep", side_effect=AssertionError("swept for a test source")):
            con = ndread.connect(src=other, row_factory=None)
            snap = con.execute("pragma database_list").fetchone()[2]
            con.close()
        os.unlink(snap)


class ManyThreads(Sandbox):
    """30 Dec 2026: the dashboard reads the database from many threads. Two of them deleted the same old copy, the second one's
    list.remove() raised ValueError, and the read that was about to start failed: the check that keeps listeners apart said
    "check failed: ValueError" 8 or 9 times a day."""
    def together(self, n, fn):
        """fn(i) on n threads at the same moment -> what each returned; an error in any of them fails the test."""
        gate, out, errors = threading.Barrier(n), [None] * n, []

        def run(i):
            gate.wait()
            try:
                out[i] = fn(i)
            except Exception as e:
                errors.append(e)
        ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        self.assertEqual(errors, [])
        return out

    def read(self, max_age=0):
        con = ndread.connect(max_age=max_age, row_factory=None)
        try:
            self.assertEqual(con.execute("select x from t").fetchone()[0], 1)
            return con.execute("pragma database_list").fetchone()[2]
        finally:
            con.close()

    def test_two_threads_clearing_the_same_copy(self):
        self.block_shared = True
        self.read()                                                   # leaves one closed copy behind
        self.assertEqual(len(ndread._PRIVATE), 1)
        real, gate = ndread._remove_copy, threading.Barrier(2)

        def slow(p):                                                  # both threads reach the delete before either is done with it
            try:
                gate.wait(0.5)
            except threading.BrokenBarrierError:
                pass
            return real(p)
        with mock.patch.object(ndread, "_remove_copy", slow):
            self.together(2, lambda i: ndread._housekeep())
        self.assertFalse(ndread._PRIVATE)

    def test_reads_at_the_same_time_all_work(self):
        self.block_shared = True
        for _ in range(5):
            self.together(12, lambda i: self.read(max_age=0 if i % 2 else 300))
            time_ago = time.time() - 400                              # the next round finds every copy out of date
            for n in _copies(self.cache):
                os.utime(self.cache / n, (time_ago, time_ago))

    def test_threads_share_one_copy(self):
        self.block_shared = True
        made, real = [], ndread.dbsnap.snapshot

        def snapshot(src, dst, *a):
            made.append(dst)
            return real(src, dst, *a)
        with mock.patch.object(ndread.dbsnap, "snapshot", snapshot):
            self.together(12, lambda i: self.read(max_age=300))
            self.assertEqual(len(made), 1)
            self.read(max_age=300)                                    # still young enough: used again
            self.assertEqual(len(made), 1)
            self.read(max_age=0)                                      # "a fresh one, please" is never answered with an older one
            self.assertEqual(len(made), 2)

    def test_a_fresh_read_never_gets_a_copy_begun_before_it_asked(self):
        """Someone wrote to the database and wants to see it: a copy another thread began earlier may miss that."""
        for blocked in (True, False):
            with self.subTest(blocked=blocked):
                self.block_shared = blocked
                begun, go, real, first = threading.Event(), threading.Event(), ndread.dbsnap.snapshot, []

                def snapshot(src, dst, *a):
                    r = real(src, dst, *a)
                    if not first:
                        first.append(dst)
                        begun.set()
                        go.wait(10)                                   # the first copy is made, and not handed out yet
                    return r

                def count():
                    con = ndread.connect(max_age=0, row_factory=None)
                    try:
                        return con.execute("select count(*) from t").fetchone()[0]
                    finally:
                        con.close()
                before = count()
                seen = {}
                with mock.patch.object(ndread.dbsnap, "snapshot", snapshot):
                    a = threading.Thread(target=lambda: seen.update(a=count()))
                    a.start()
                    begun.wait(10)
                    c = sqlite3.connect(self.src); c.execute("insert into t values (2)"); c.commit(); c.close()
                    b = threading.Thread(target=lambda: seen.update(b=count()))
                    b.start()
                    go.set()
                    a.join(30); b.join(30)
                self.assertEqual(seen, {"a": before, "b": before + 1})

    def test_a_copy_about_to_be_opened_is_not_deleted(self):
        self.block_shared = True
        real, inside = ndread.sqlite3.connect, []

        def connect(name, *a, **k):
            if "mode=ro" in str(name) and "/nd-" in str(name) and not inside:
                inside.append(1)
                ndread._housekeep()                                   # another thread clears up at this very moment
            return real(name, *a, **k)
        with mock.patch.object(ndread.sqlite3, "connect", connect):
            self.read()
        self.assertEqual(inside, [1])

    def test_a_path_given_out_stays_for_a_while(self):
        self.block_shared = True
        p = ndread.snapshot_path(max_age=0)                           # the caller opens it by itself, a moment later
        ndread._housekeep()
        self.assertTrue(p.exists())
        with mock.patch.object(ndread, "HELD_S", -1):
            p2 = ndread.snapshot_path(max_age=0)
            ndread._PRIVATE[str(p)] = 0.0
            ndread._housekeep()
        self.assertFalse(p.exists() or p2.exists())

    def test_a_long_wait_for_a_reader_is_not_repeated_by_everyone(self):
        """The shared snapshot stays open in another program: the first read waits up to 7.5 s for it, the next ones don't."""
        self.block_shared = True
        slept = []
        with mock.patch.object(ndread.time, "sleep", slept.append), mock.patch.object(ndread, "_BUSY", [0.0]):
            self.read()
            first, slept[:] = sum(slept), []
            self.read()
            self.assertEqual((first, sum(slept)), (7.5, 0.5))


class Sweep(Sandbox):
    def _layout(self):
        old = self.cache / "nd-abcdefgh.db"
        _db(old)
        for ext in ("-shm", "-wal"):
            _touch(str(old) + ext, OLD)
        os.utime(old, (OLD, OLD))
        young = self.cache / "nd-young_12.db"
        _db(young)
        _touch(self.cache / "nd-snapshot.db", OLD)
        _touch(self.cache / "nd-snapshot.db-shm", OLD)
        _touch(self.cache / "nd-orphan12.db-shm", OLD)                  # its database is already gone
        _touch(self.cache / "notes.txt", OLD)
        _touch(self.cache / "nd-toolongname.db", OLD)                   # not a mkstemp name: not ours to delete
        return old, young

    def test_dry_run_deletes_nothing(self):
        old, young = self._layout()
        before = sorted(os.listdir(self.cache))
        r = ndread.sweep(dry_run=True)
        self.assertEqual((r["found"], r["removed"]), (1, 0))
        self.assertEqual(sorted(os.listdir(self.cache)), before)

    def test_removes_only_old_closed_copies(self):
        old, young = self._layout()
        r = ndread.sweep()
        self.assertEqual((r["found"], r["removed"], r["in_use"]), (1, 1, 0))
        left = set(os.listdir(self.cache))
        self.assertNotIn(old.name, left)
        self.assertNotIn(old.name + "-shm", left)
        self.assertNotIn(old.name + "-wal", left)
        self.assertNotIn("nd-orphan12.db-shm", left)
        for keep in (young.name, "nd-snapshot.db", "nd-snapshot.db-shm", "notes.txt", "nd-toolongname.db"):
            self.assertIn(keep, left)

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to delete an open file")
    def test_open_copy_is_kept(self):
        old, _ = self._layout()
        con = sqlite3.connect(old.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            con.execute("select x from t").fetchone()
            r = ndread.sweep()
            self.assertEqual((r["found"], r["removed"], r["in_use"]), (1, 0, 1))
            self.assertTrue(old.exists())
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main()
