r"""Shared helpers for the write-path tests (OPS-03, 20 Nov 2026).

Everything happens in a temporary folder: tiny MP3 files built here, a throw-away SQLite file standing in for navidrome.db,
temporary backup/log/lock paths. The scripts under test are loaded from the repo by file path and every path constant that
points at C:\navidrome, D:\Music or D:\NavidromeData is redirected into the temporary folder before anything runs.
Nothing here ever opens the real library or database.
"""
import hashlib, importlib.machinery, importlib.util, io, os, shutil, sqlite3, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(REPO, "tests") not in sys.path:
    sys.path.append(os.path.join(REPO, "tests"))
import _own_copy  # noqa: E402,F401  (on a server the tests run in a copy of the app)
import _no_network  # noqa: E402,F401  (and none of them reaches the internet)
if REPO not in sys.path:
    sys.path.insert(0, REPO)          # sonomill/, sonopaths.py

# One MPEG-1 Layer III frame header: 128 kbit/s, 44.1 kHz, no padding, no CRC -> 417-byte frames.
_FRAME = b"\xff\xfb\x90\x00" + b"\x00" * 413
LIVE_PATHS = ("C:\\navidrome", "D:\\Music", "D:\\NavidromeData")


def old_files(names):
    """The old script names that still have a file in the app folder (test_root_files.py says which must): the same dict or list,
    without the ones that are gone."""
    there = [n for n in names if os.path.isfile(os.path.join(REPO, n if n.endswith(".py") else n + ".py"))]
    return {n: names[n] for n in there} if isinstance(names, dict) else there


def start(old, mod):
    """The command that runs an old script: its file where it is still there, else the module (from the app folder)."""
    return [sys.executable] + ([os.path.join(REPO, old)] if old_files([old]) else ["-m", mod])


def load_script(filename, modname):
    """Import a repo script whose file name has a dash (daily-mixes.py) as a fresh module."""
    spec = importlib.util.spec_from_file_location(modname, os.path.join(REPO, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _RootedLoader(importlib.machinery.SourceFileLoader):
    """Loads a script with its hard-coded r"C:\navidrome" root pointed at this repo (a no-op on the server, where they are the same)."""
    def get_data(self, path):
        data = super().get_data(path)
        if str(path).endswith(".py"):
            data = data.replace(b'r"C:\\navidrome', ('r"' + REPO).encode("utf-8"))
        return data


def load_rooted(filename, modname):
    """Like load_script, for scripts that load other scripts by absolute C:\\navidrome paths at import time (older scripts did this
    at import time). Every spec_from_file_location made during the import is redirected too."""
    real = importlib.util.spec_from_file_location
    def rooted(name, location=None, *a, **k):
        loc = str(location)
        if loc.lower().startswith("c:\\navidrome\\"): loc = os.path.join(REPO, loc[len("c:\\navidrome\\"):])
        if loc.endswith(".py"):
            return real(name, loc, loader=_RootedLoader(name, loc))     # keeps __file__ set, as a normal import would
        return real(name, location, *a, **k)
    importlib.util.spec_from_file_location = rooted
    try:
        spec = rooted(modname, os.path.join(REPO, filename))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        importlib.util.spec_from_file_location = real
    return mod


def make_mp3(path, frames=None, picture=None, seconds=1.0):
    """Write a small valid MP3 with the given ID3 text frames ({'TIT2': 'Title', ...}) and an optional cover (bytes)."""
    from mutagen.id3 import ID3, APIC, Frames
    n = max(4, int(seconds * 44100 / 1152))
    with open(path, "wb") as f:
        f.write(_FRAME * n)
    t = ID3()
    for k, v in (frames or {}).items():
        t.add(Frames[k](encoding=3, text=[v]))
    if picture is not None:
        t.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="old cover", data=picture))
    t.save(path, v2_version=4)
    return path


def make_png(path, color=(200, 30, 30), size=(64, 64)):
    from PIL import Image
    Image.new("RGB", size, color).save(path, "PNG")
    return path


def jpeg_bytes(color=(10, 120, 10)):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(b, "JPEG")
    return b.getvalue()


def audio_digest(path):
    """Hash of the audio bytes only (everything after the ID3v2 tag), so tag rewrites do not change it."""
    with open(path, "rb") as f: data = f.read()
    if data[:3] == b"ID3":
        size = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
        data = data[10 + size:]
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    with open(path, "rb") as f: return hashlib.sha256(f.read()).hexdigest()


def tags(path):
    from mutagen.id3 import ID3
    t = ID3(path)
    text = {k: [str(x) for x in v.text] for k, v in t.items() if hasattr(v, "text") and not k.startswith("APIC")}
    pics = [bytes(p.data) for p in t.getall("APIC")]
    return text, pics


def make_db(path):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE media_file (id TEXT PRIMARY KEY, title TEXT)")
    con.execute("INSERT INTO media_file VALUES ('x', 'fixture')")
    con.commit(); con.close()
    return path


class TempCase(unittest.TestCase):
    """A temporary folder per test, removed afterwards."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nd-writepath-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def t(self, *parts):
        return os.path.join(self.tmp, *parts)

    def assertNoLivePaths(self, mod, names):
        """Guard: every redirected constant must now point inside the temp folder."""
        for n in names:
            v = str(getattr(mod, n))
            self.assertTrue(v.startswith(self.tmp), "%s still points outside the temp folder: %s" % (n, v))
