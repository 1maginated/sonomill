r"""Runs the tests in a copy of the app when the folder they were started in is somebody's server (22 Dec 2026).

A run in a live folder used that server's real settings: it left a made-up model in worker-loaded.json, noted a Worker that
wasn't asked, and sent the owner a real phone alert about a setting nobody had changed. The other way round, the files a
server collects (its own settings, scripts and leftovers) made tests fail that pass everywhere else.

So the first thing any run imports is this. In a folder with a server's settings in it, the whole command starts again in a
temporary copy that holds only what git tracks, as it stands on the disk, without the server's settings, keys, users or SONO_*
variables. The copy is deleted afterwards, and the exit code is the copy's. A clean checkout (CI, a developer's clone) runs
where it is, as before.

Imported by tests/__init__.py (python -m unittest tests.test_x), test_000_own_copy.py (discover -s tests: the first file it
loads), _fixtures.py and conftest.py. A new test file isn't in the copy until git knows it: git add it first.
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IN_COPY = "SONOMILL_TESTS_IN_COPY"
# Written by setting a server up, never by git or by a test run.
SERVER_FILES = ("dashboard/config.json", "dashboard/keys.secrets.json", "users.json", "users.secrets.json")
SERVER_VARS = ("SONO_CONFIG", "SONO_KEYS_FILE", "SONO_USERS", "SONO_HOME")


def is_server(root=ROOT, env=None):
    """What makes this folder (or this window's settings) somebody's server, or ""."""
    env = os.environ if env is None else env
    for name in SERVER_FILES:
        if (Path(root) / name).exists():
            return name
    return next((v for v in SERVER_VARS if env.get(v)), "")


def _git(*args, cwd):
    p = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, timeout=300)
    if p.returncode:
        raise OSError("git %s: %s" % (args[0], p.stderr.decode("utf-8", "replace").strip()[:300]))
    return p.stdout


def copy_app(root, to):
    """A checkout of `root` in `to`: every tracked file as it is on the disk now, and nothing git doesn't track."""
    root, to = Path(root), Path(to)
    names = [n for n in _git("ls-files", "-z", cwd=root).decode("utf-8", "replace").split("\0") if n]
    if not names:
        raise OSError("git tracks no files here")
    _git("init", "-q", str(to), cwd=root)            # its own small repository: some tests ask git what the app holds
    for n in names:
        src, dst = root / n, to / n
        if src.is_file():                            # a tracked file you deleted stays deleted
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    _git("add", "-A", "-f", cwd=to)


def clean_env(root, to, env=None):
    """The environment without this server's settings; PYTHONPATH entries inside `root` move to the copy."""
    env = dict(os.environ if env is None else env)
    for k in [k for k in env if k.upper().startswith("SONO_")]:
        del env[k]
    if env.get("PYTHONPATH"):
        env["PYTHONPATH"] = os.pathsep.join(moved(p, root, to) for p in env["PYTHONPATH"].split(os.pathsep))
    env[IN_COPY] = str(to)
    return env


def moved(text, root, to):
    """`text` with a path inside `root` pointed at the copy; anything else as it is."""
    try:
        inside = Path(text).is_absolute() and Path(text).resolve().relative_to(Path(root).resolve())
    except (OSError, ValueError):
        return text
    return str(Path(to) / inside) if inside is not False else text


def command(root, to, argv=None):
    """This run's own command, for the copy."""
    argv = list(sys.orig_argv if argv is None else argv)
    return [sys.executable] + [moved(a, root, to) for a in argv[1:]]


def _remove(folder):
    def writable(func, path, _exc):                  # git's own files are read-only on Windows
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except OSError:
            pass
    shutil.rmtree(folder, onexc=writable) if sys.version_info >= (3, 12) else shutil.rmtree(folder, onerror=writable)


def run_in_copy(root=ROOT, argv=None):
    """Run this command in a copy -> its exit code. 2 when no copy could be made: the tests don't run here then."""
    tmp = Path(tempfile.mkdtemp(prefix="sonomill-tests-"))
    try:
        to = tmp / "app"
        try:
            copy_app(root, to)
        except (OSError, subprocess.SubprocessError) as e:
            print("The tests don't run in this folder: it holds a server's settings, and no copy could be made (%s).\n"
                  "Run them in a fresh clone instead." % e, file=sys.stderr)
            return 2
        print("This folder is a server (%s), so the tests run in a copy of it: %s" % (is_server(root) or "asked", to),
              file=sys.stderr, flush=True)
        return subprocess.call(command(root, to, argv), cwd=moved(os.getcwd(), root, to), env=clean_env(root, to))
    finally:
        _remove(tmp)


def check():
    if os.environ.get(IN_COPY) or not is_server():
        return
    sys.stdout.flush()
    code = run_in_copy()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code if 0 <= code <= 255 else 1)        # not sys.exit: unittest's loader would count it as a test that failed


check()
