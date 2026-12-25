"""restic, the program the backups run: finding it, and fetching it on the owner's press (25 Dec 2026, roadmap 71).

restic is a separate free program (BSD-2) and Sonomill ships no copy. The Docker images have it built in, and most Linux
installs get it from their package manager. For everybody else "Get it" (Get started, System > Backups, Settings > Storage
and backups) downloads the restic project's own release from GitHub, checks it against the SHA-256 written here, keeps the
one program in <Sonomill folder>/helpers and tries it once. No admin rights, nothing installed in the system, and nothing
is downloaded without that press.

A restic that is already there is used and never replaced. Looked for in this order: the PATH, SONO_RESTIC, a winget
package without its link, then the helpers folder.
A new version: change VERSION and every row of FILES together, from the release's SHA256SUMS. The Dockerfile names the same one.
"""
import bz2
import io
import os
import platform
import re
import shutil
import subprocess
import threading
import zipfile
from pathlib import Path
from sonomill.ops import programs
from sonomill.ops.programs import Failed

VERSION = "0.20.0"
PROJECT = "https://github.com/restic/restic"
BASE = PROJECT + "/releases/download/v%s/" % VERSION
MB = 1_000_000
FILES = {                    # (system, processor): (file, sha256, bytes to download, bytes unpacked)
    ("windows", "x86_64"): ("restic_0.20.0_windows_amd64.zip",
                            "bba9061c3dce081701ab353ec8cb73a78be73b71a538aad560f2d1067602b7fe", 13944434, 40002560),
    ("linux", "x86_64"): ("restic_0.20.0_linux_amd64.bz2",
                          "0ccd9fa7885074a24603b051e01bf9bd8b5e45d6a1791e9d9887e9e9372107f7", 12639573, 39133344),
    ("linux", "arm64"): ("restic_0.20.0_linux_arm64.bz2",
                         "1188daded239bccb5952a01d2ad33e77a0d3dc34f9d9fc1e7fdda618d44938ef", 11274882, 35979424),
    ("darwin", "x86_64"): ("restic_0.20.0_darwin_amd64.bz2",
                           "21f0070ef2bc6f3da2e33c070628e3e026e5237ba5fcddb1f9e0e8cabdd809d5", 13119441, 40274208),
    ("darwin", "arm64"): ("restic_0.20.0_darwin_arm64.bz2",
                          "0962c515acd9fb6937a658e9d8505200f72a6a0c6a2d334c0290b8002377dfb7", 12147949, 37334402),
}
MISSING = ("restic is not installed. Press Get it on System > Backups, or install it yourself (Windows: winget install "
           "restic.restic; Debian/Ubuntu: apt install restic).")


# ---- finding it -------------------------------------------------------------------------------------------------------
def _version_key(p):
    """restic_0.20.0_windows_amd64.exe -> (0, 20, 0), so 0.10 sorts after 0.9."""
    parts = p.name.split("_")
    return tuple(int(n) for n in re.findall(r"\d+", parts[1])) if len(parts) > 1 else ()


def _winget():
    """9 Dec 2026: `winget install restic.restic` without Developer Mode cannot make the restic.exe link. It puts the package
    folder on PATH, but the program there is restic_0.20.0_windows_amd64.exe, which shutil.which("restic") never finds."""
    dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    roots = []
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages")    # winget, per user
    if os.environ.get("ProgramFiles"):
        roots.append(Path(os.environ["ProgramFiles"]) / "WinGet" / "Packages")                  # winget --scope machine
    for root in roots:
        try:
            dirs += [str(d) for d in root.glob("restic.restic_*") if d.is_dir()]
        except OSError:
            pass
    found = []
    for d in dirs:
        try:
            found += [p for p in Path(d).glob("restic_*_windows_*.exe") if p.is_file()]
        except OSError:
            continue
    return str(max(found, key=_version_key)) if found else None


def own(home=None):
    """Where the fetched copy goes. home: another Sonomill folder than this one (`sonomill doctor`)."""
    return (Path(home) / "helpers" if home else programs.folder()) / (
        "restic.exe" if platform.system().lower() == "windows" else "restic")


def find(home=None):
    """The restic to run, or None."""
    there = shutil.which("restic") or os.environ.get("SONO_RESTIC") or _winget()
    if there:
        return there
    mine = own(home)
    return str(mine) if mine.is_file() else None


# ---- fetching it ------------------------------------------------------------------------------------------------------
def release(system=None, machine=None):
    """The FILES row for this computer, or None when the project's releases here don't cover it."""
    return FILES.get(programs.computer(system, machine))


def _download(url, limit, seen):                        # replaced in tests
    return programs.download(url, limit, seen)


def _program(file, data):
    """The bytes of the one program inside the release: a .zip with one .exe, or the program itself as .bz2."""
    try:
        if file.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for i in z.infolist():
                    if re.fullmatch(r"restic_[\w.]+\.exe", i.filename):
                        return z.read(i)
            return None
        return bz2.decompress(data)
    except (OSError, ValueError, zipfile.BadZipFile):
        return None


def install(run=subprocess.run, seen=None):
    """Fetch, check and keep restic. -> its path. Raises Failed. Does nothing when this computer has one."""
    there = find()
    if there:
        return there
    rel = release()
    if not rel:
        raise Failed("restic has no ready-made download here for this kind of computer.")
    file, sha, size, unpacked = rel
    dest = own()
    programs.room_for(dest.parent, unpacked + 20 * MB)
    data = programs.fetch(lambda: _download(BASE + file, size, seen), sha, size)
    prog = _program(file, data)
    if not prog:
        raise Failed("The download has no restic in it.")
    return programs.keep(prog, dest, "restic", ["version"], run)


# One download at a time, in the background: on a slow line it takes longer than a page may wait for an answer.
_job = {"thread": None, "got": 0, "problem": ""}
_lock = threading.Lock()


def busy():
    t = _job["thread"]
    return bool(t and t.is_alive())


def start(log=None):
    """Begin the download unless one is running."""
    def go():
        try:
            where = install(seen=lambda n: _job.update(got=n))
            if log:
                log("restic %s saved to %s" % (VERSION, where))
        except Failed as e:
            _job["problem"] = str(e)
        except Exception as e:                           # the page must never wait for an answer that doesn't come
            _job["problem"] = "restic couldn't be fetched (%s)." % type(e).__name__
        if log and _job["problem"]:
            log("restic not fetched: %s" % _job["problem"])
    with _lock:
        if not busy():
            _job.update(got=0, problem="", thread=threading.Thread(target=go, name="get-restic", daemon=True))
            _job["thread"].start()


def wait(seconds):
    """Give a running download up to `seconds`. -> status()."""
    t = _job["thread"]
    if t:
        t.join(seconds)
    return status()


def status():
    """What the pages show: is restic here, can Get it fetch it, how big it is, and how far a download is."""
    rel, on = release(), busy()
    d = {"here": bool(find()), "can_get": bool(rel), "version": VERSION, "project": PROJECT, "busy": on}
    if rel:
        d.update(mb=round(rel[2] / MB), mb_disk=round(rel[3] / MB))
        if on:
            d["percent"] = min(100, _job["got"] * 100 // rel[2])
    if not on and not d["here"] and _job["problem"]:
        d["problem"] = _job["problem"]
    return d


def question():
    _file, _sha, size, unpacked = release()
    return ("Download restic %s from the restic project on GitHub? It's a %d MB download and takes %d MB on disk. restic is "
            "the separate free program that makes the backups. Sonomill checks that it's exactly the file it expects and "
            "keeps it in its own helpers folder." % (VERSION, round(size / MB), round(unpacked / MB)))
