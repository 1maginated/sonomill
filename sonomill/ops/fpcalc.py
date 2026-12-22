"""Chromaprint's fpcalc, fetched on the owner's press (22 Dec 2026, roadmap 71).

Library > Recognise needs this small program to turn a song into an audio fingerprint. It isn't part of Sonomill: it is a
separate program under the LGPL 2.1 (Chromaprint's own code is MIT, with parts of FFmpeg), so Sonomill ships no copy and
only calls it. "Get it" on that page downloads the project's own release from GitHub, checks it against the checksum
written here, keeps the one program file in <Sonomill folder>/helpers and tries it once. Nothing is installed in the
system, no admin rights are needed, and deleting the folder removes it.

Looked for in this order: SONO_FPCALC, the helpers folder, then the PATH (a copy from a package manager).
A new version: change VERSION and all the checksums together.
"""
import hashlib
import io
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path
from sonomill.core.durable import replace_retry

VERSION = "1.6.2"
PROJECT = "https://github.com/acoustid/chromaprint"
BASE = PROJECT + "/releases/download/v%s/" % VERSION
MAX_BYTES = 20_000_000
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FILES = {                                               # (system, processor): (file, sha256)
    ("windows", "x86_64"): ("chromaprint-fpcalc-1.6.2-windows-x86_64.zip",
                            "b74369726676670af3ab0eadff45f960cf969fdf4a87a971ba37eaf8d530e874"),
    ("linux", "x86_64"): ("chromaprint-fpcalc-1.6.2-linux-x86_64.tar.gz",
                          "c968ad4a0821592a79b158fb2e1f46cbe0a22a0a1dbc0743c67d68e75d15d2bb"),
    ("linux", "arm64"): ("chromaprint-fpcalc-1.6.2-linux-arm64.tar.gz",
                         "3aa1498126ed272d805bc9d081c77965c9e1e1a0891bb112c13b56ef2ad47bad"),
    ("darwin", "x86_64"): ("chromaprint-fpcalc-1.6.2-macos-x86_64.tar.gz",
                           "5f7b21964163e9e1719ca76d89e71873e2bdba87e9c01d1bcb06da67132da2bb"),
    ("darwin", "arm64"): ("chromaprint-fpcalc-1.6.2-macos-arm64.tar.gz",
                          "f3bc56cb42d89a01237bb3f3629329e4ec75f7c1b0217acf6e9bf952ac47979b"),
}
ARCH = {"amd64": "x86_64", "x86_64": "x86_64", "x64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}


class Failed(RuntimeError):
    """The program couldn't be fetched; the text is for the owner."""


def _folder():
    import sonopaths
    return Path(sonopaths.NAV) / "helpers"


def _name():
    return "fpcalc.exe" if platform.system().lower() == "windows" else "fpcalc"


def path():
    """Where fpcalc is, or None."""
    if os.environ.get("SONO_FPCALC"):
        return os.environ["SONO_FPCALC"]
    own = _folder() / _name()
    return str(own) if own.is_file() else shutil.which("fpcalc")


def release(system=None, machine=None):
    """(file, sha256) of the official release for this computer, or None when the project offers none."""
    system = (system or platform.system()).lower()
    arch = ARCH.get((machine or platform.machine()).lower())
    if system == "windows" and arch == "arm64":
        arch = "x86_64"                                 # Windows on ARM runs the x64 program
    return FILES.get((system, arch))


def _download(url):                                     # replaced in tests
    req = urllib.request.Request(url, headers={"User-Agent": "Sonomill (+https://github.com/1maginated/sonomill)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(MAX_BYTES + 1)


def _program(file, data):
    """The bytes of the one program inside the release; nothing else in it is written anywhere."""
    want = ("fpcalc", "fpcalc.exe")
    if file.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                if not i.is_dir() and i.filename.rsplit("/", 1)[-1] in want:
                    return z.read(i)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            for m in t:
                if m.isfile() and m.name.rsplit("/", 1)[-1] in want:
                    return t.extractfile(m).read()
    return None


def _works(exe, run=subprocess.run):
    try:
        return run([str(exe), "-version"], capture_output=True, timeout=30, creationflags=NO_WIN).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install(download=None, run=subprocess.run):
    """Fetch, check and keep fpcalc. -> its path. Raises Failed; a copy that was there before stays."""
    rel = release()
    if not rel:
        raise Failed("Chromaprint has no ready-made download for this kind of computer.")
    file, sha = rel
    try:
        data = (download or _download)(BASE + file)
    except OSError as e:
        raise Failed("The download didn't work just now (%s). Try again in a minute." % type(e).__name__)
    if hashlib.sha256(data).hexdigest() != sha:
        raise Failed("The download isn't the file Sonomill expects, so it was thrown away.")
    prog = _program(file, data)
    if not prog:
        raise Failed("The download has no fpcalc in it.")
    dest = _folder() / _name()
    new = dest.with_name("new-" + dest.name)            # keeps .exe at the end: Windows only starts it with that
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        new.write_bytes(prog)
        new.chmod(0o755)
        if not _works(new, run):
            raise Failed("fpcalc was downloaded but doesn't start on this computer.")
        replace_retry(new, dest)
    except OSError as e:
        raise Failed("fpcalc couldn't be saved in %s (%s)." % (dest.parent, type(e).__name__))
    finally:
        new.unlink(missing_ok=True)
    return str(dest)
