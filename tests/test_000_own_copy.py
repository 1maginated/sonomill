"""22 Dec 2026: running the tests in a live server's folder changed that server and sent its owner an alert. On a server they
now run in a copy (_own_copy.py). The name keeps this file first: discover loads files in order, and importing _own_copy here
is what starts the copy before any other test file reads the server's settings.
    python -m unittest tests.test_000_own_copy -v
"""
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import _own_copy as OC  # noqa: E402  (before everything else)
import _no_network as NN  # noqa: E402

import re  # noqa: E402
import shutil  # noqa: E402
import socket  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

# A test that would change the server it runs in, and that fails when it can see that server's own files or settings.
TRACE = '''
import os, unittest
from pathlib import Path
APP = Path(__file__).resolve().parents[1]
class T(unittest.TestCase):
    def test_it(self):
        (APP / "worker-loaded.json").write_text("BIG")
        self.assertFalse((APP / "users.json").exists())
        self.assertFalse((APP / "old-script.py").exists())
        self.assertEqual([k for k in os.environ if k.startswith("SONO_")], [])
        self.assertEqual((APP / "app.txt").read_text(), "edited")
        self.assertNotEqual(os.environ.get("FAIL_ME"), "1")
'''


class NoInternet(unittest.TestCase):
    def test_a_web_address_fails_the_test_even_where_the_app_catches_errors(self):
        import urllib.request
        with self.assertRaisesRegex(NN.ReachedTheInternet, "coverartarchive.org"):
            try:
                urllib.request.urlopen("https://coverartarchive.org/release/x/front", timeout=5)
            except Exception:                        # what the app does
                pass

    def test_this_computer_is_fine(self):
        for host in ("localhost", "127.0.0.1", "127.0.1.1", "::1", "0.0.0.0", None, "", b"localhost"):
            self.assertTrue(NN.is_here(host), host)
        for host in ("example.com", "8.8.8.8", "192.168.1.20", b"example.com"):
            self.assertFalse(NN.is_here(host), host)
        self.assertTrue(socket.getaddrinfo("127.0.0.1", 80))


@unittest.skipUnless(shutil.which("git"), "needs git")
class OnAServer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-owncopy-"))
        self.addCleanup(OC._remove, self.tmp)
        self.app, self.temp = self.tmp / "server", self.tmp / "temp"
        (self.app / "tests").mkdir(parents=True)
        self.temp.mkdir()
        for name in ("__init__.py", "_own_copy.py", "_no_network.py"):
            shutil.copy2(HERE / name, self.app / "tests" / name)
        (self.app / "tests" / "test_000_first.py").write_text("import _own_copy\n")
        (self.app / "tests" / "test_trace.py").write_text(TRACE)
        (self.app / "app.txt").write_text("committed")
        (self.app / ".gitignore").write_text("users.json\n")
        for a in (["init", "-q"], ["add", "-A"]):
            subprocess.run(["git"] + a, cwd=str(self.app), check=True, capture_output=True)
        (self.app / "app.txt").write_text("edited")                      # a tracked file goes along as it is on the disk
        (self.app / "users.json").write_text("{}")                       # what makes it a server
        (self.app / "old-script.py").write_text("the owner's own")       # and files git doesn't know
        (self.app / "tests" / "test_private.py").write_text("raise SystemError('a leftover that fails')")
        self.before = self.look()

    def look(self):
        return {p.relative_to(self.app).as_posix(): p.read_bytes() for p in self.app.rglob("*")
                if p.is_file() and ".git/" not in p.as_posix() and "__pycache__" not in p.as_posix()}

    def run_tests(self, *args, **env):
        e = {k: v for k, v in os.environ.items() if k not in (OC.IN_COPY, "PYTHONPATH")}
        e.update(SONO_CONFIG=str(self.app / "dashboard" / "config.json"), TMPDIR=str(self.temp), TEMP=str(self.temp),
                 TMP=str(self.temp), **env)
        return subprocess.run([sys.executable, "-m", "unittest", *args], cwd=str(self.app), env=e, capture_output=True, text=True,
                              timeout=120)

    def test_both_ways_to_run_leave_the_server_alone(self):
        for args in (["discover", "-s", "tests"], ["tests.test_trace"], ["discover", "-s", str(self.app / "tests")]):
            r = self.run_tests(*args)
            self.assertEqual(r.returncode, 0, "%s: %s" % (args, r.stderr))
            self.assertIn("run in a copy", r.stderr)
            self.assertIn("Ran 1 test", r.stderr)
            self.assertEqual(self.look(), self.before, args)
            self.assertEqual(list(self.temp.iterdir()), [], "the copy is deleted")

    def test_a_failure_in_the_copy_is_a_failure(self):
        self.assertEqual(self.run_tests("tests.test_trace", FAIL_ME="1").returncode, 1)

    def test_no_copy_no_tests(self):
        OC._remove(self.app / ".git")
        # git must not find a repository further up either
        r = self.run_tests("tests.test_trace", GIT_CEILING_DIRECTORIES=str(self.tmp))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("fresh clone", r.stderr)
        self.assertEqual(self.look(), self.before)


class Parts(unittest.TestCase):
    def test_what_counts_as_a_server(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(OC.is_server(t, {}), "")
            self.assertEqual(OC.is_server(t, {"SONO_CONFIG": "x"}), "SONO_CONFIG")
            (Path(t) / "users.json").write_text("{}")
            self.assertEqual(OC.is_server(t, {}), "users.json")

    def test_paths_move_with_the_copy(self):
        root, to = Path(tempfile.gettempdir()).resolve() / "srv", Path(tempfile.gettempdir()).resolve() / "cp"
        self.assertEqual(OC.moved(str(root / "tests"), root, to), str(to / "tests"))
        for same in ("discover", "tests", "-s", str(to / "x")):
            self.assertEqual(OC.moved(same, root, to), same)
        env = OC.clean_env(root, to, {"SONO_CONFIG": "c", "Path": "p", "PYTHONPATH": os.pathsep.join([str(root / "tests"), "lib"])})
        self.assertEqual(env, {"Path": "p", "PYTHONPATH": os.pathsep.join([str(to / "tests"), "lib"]), OC.IN_COPY: str(to)})

    def test_this_file_loads_first_and_the_helpers_look_too(self):
        self.assertEqual(sorted(p.name for p in HERE.glob("test*.py"))[0], Path(__file__).name)
        for name in ("__init__.py", "_fixtures.py", "conftest.py"):
            text = (HERE / name).read_text(encoding="utf-8")
            self.assertRegex(text, r"(?m)^import _own_copy\b", name)
            self.assertLess(text.index("import _own_copy"), (re.search(r"(?m)^\s*from sonomill|^\s*import sono", text) or
                                                             re.search(r"\Z", text)).start(), name)


if __name__ == "__main__":
    unittest.main()
