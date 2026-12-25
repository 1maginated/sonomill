"""Chromaprint's fpcalc, fetched on the owner's press (22 Dec 2026, roadmap 71).

Library > Recognise needs this small program to turn a song into an audio fingerprint. It isn't part of Sonomill: it is a
separate program under the LGPL 2.1 (Chromaprint's own code is MIT, with parts of FFmpeg), so Sonomill ships no copy and
only calls it. "Get it" on that page downloads the project's own release from GitHub, checks it against the checksum
written here, keeps the one program file in <Sonomill folder>/helpers and tries it once. Nothing is installed in the
system, no admin rights are needed, and deleting the folder removes it.

Looked for in this order: SONO_FPCALC, the helpers folder, then the PATH (a copy from a package manager).
A new version: change VERSION and all the checksums together.
"""
import io
import os
import platform
import shutil
import subprocess
import tarfile
import zipfile
from sonomill.ops import programs
from sonomill.ops.programs import Failed

VERSION = "1.6.2"
PROJECT = "https://github.com/acoustid/chromaprint"
BASE = PROJECT + "/releases/download/v%s/" % VERSION
MAX_BYTES = 20_000_000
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


def _folder():
    return programs.folder()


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
    return FILES.get(programs.computer(system, machine))


def _download(url):                                     # replaced in tests
    return programs.download(url, MAX_BYTES)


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


def install(download=None, run=subprocess.run):
    """Fetch, check and keep fpcalc. -> its path. Raises Failed; a copy that was there before stays."""
    rel = release()
    if not rel:
        raise Failed("Chromaprint has no ready-made download for this kind of computer.")
    file, sha = rel
    data = programs.fetch(lambda: (download or _download)(BASE + file), sha)
    prog = _program(file, data)
    if not prog:
        raise Failed("The download has no fpcalc in it.")
    return programs.keep(prog, _folder() / _name(), "fpcalc", ["-version"], run)
