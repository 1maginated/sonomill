"""Fetching a helper program on the owner's press (25 Dec 2026, roadmap 71): what fpcalc.py and resticget.py share.

Sonomill ships no copy of these programs. Each of the two modules names one official release and its SHA-256; here the
file is downloaded, checked against that checksum, and the one program in it is kept in <Sonomill folder>/helpers after
it has started once. Every problem raises Failed with a sentence for the owner, and nothing half-done is left behind.
"""
import hashlib
import http.client
import platform
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from sonomill.core.durable import replace_retry

NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ARCH = {"amd64": "x86_64", "x86_64": "x86_64", "x64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}
CHUNK = 256 * 1024


class Failed(RuntimeError):
    """The program couldn't be fetched; the text is for the owner."""


def folder():
    import sonopaths
    return Path(sonopaths.NAV) / "helpers"


def computer(system=None, machine=None):
    """("windows" | "linux" | "darwin" | ..., "x86_64" | "arm64" | None). Windows on ARM runs x64 programs."""
    system = (system or platform.system()).lower()
    arch = ARCH.get((machine or platform.machine()).lower())
    return system, "x86_64" if system == "windows" and arch == "arm64" else arch


def room_for(where, size):
    """Before a download: can the program be kept in `where`? Raises Failed when the folder can't be written or is full."""
    near = Path(where)
    while not near.exists() and near != near.parent:
        near = near.parent
    try:
        with tempfile.TemporaryFile(dir=near):
            pass
        free = shutil.disk_usage(near).free
    except OSError as e:
        raise Failed("Sonomill can't write in %s (%s), so nothing was downloaded." % (near, type(e).__name__))
    if free < size:
        raise Failed("The drive with %s is too full: this needs %d MB. Nothing was downloaded." % (near, size // 1_000_000 + 1))


def download(url, limit, seen=None):
    """The bytes at url, never more than limit + 1. seen(bytes so far) is called as they come."""
    req = urllib.request.Request(url, headers={"User-Agent": "Sonomill (+https://github.com/1maginated/sonomill)"})
    out = bytearray()
    with urllib.request.urlopen(req, timeout=60) as r:
        while len(out) <= limit:
            part = r.read(min(CHUNK, limit + 1 - len(out)))
            if not part:
                break
            out += part
            if seen:
                seen(len(out))
    return bytes(out)


def fetch(get, sha256, size=None):
    """get() -> the file's bytes, only when they are the file the checksum names."""
    try:
        data = get()
    except (OSError, http.client.HTTPException) as e:
        raise Failed("The download didn't work (%s). Check that this computer is online, then press Get it again." % type(e).__name__)
    if size and len(data) < size:
        raise Failed("The download stopped halfway. Press Get it again.")
    if hashlib.sha256(data).hexdigest() != sha256:
        raise Failed("The download isn't the file Sonomill expects, so it was thrown away.")
    return data


def starts(exe, args, run=subprocess.run):
    try:
        return run([str(exe)] + args, capture_output=True, timeout=60, creationflags=NO_WIN).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def keep(prog, dest, name, args, run=subprocess.run):
    """Save the program at dest once it has started. -> dest. A copy that was there before stays when anything fails."""
    new = dest.with_name("new-" + dest.name)            # keeps .exe at the end: Windows only starts it with that
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        new.write_bytes(prog)
        new.chmod(0o755)
        if not starts(new, args, run):
            raise Failed("%s was downloaded but doesn't start on this computer." % name)
        replace_retry(new, dest)
    except OSError as e:
        raise Failed("%s couldn't be saved in %s (%s)." % (name, dest.parent, type(e).__name__))
    finally:
        try:
            new.unlink(missing_ok=True)
        except OSError:
            pass
    return str(dest)
