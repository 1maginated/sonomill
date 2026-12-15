"""What the repository holds, for tests that check that a file is gone or that a folder holds only certain files.

A live install, such as the original server's C:\\navidrome, is a git checkout with other files beside it that git
doesn't track: server-only scripts and the owner's private leftovers. They aren't part of Sonomill, so these checks look
only at files git tracks whenever the folder is a git checkout. In CI and in a fresh clone nothing else is there, so the
checks are exactly as strict as before. Outside a checkout (an unpacked release), every file counts.

    from tests.repofiles import present, files
    self.assertFalse(present(ROOT / "project_state.py"))
    for f in files(ROOT, "*.py"): ...
"""
import functools
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@functools.lru_cache(maxsize=4)
def tracked(root=ROOT):
    """The tracked paths (posix, relative to `root`) and their folders, or None outside a git checkout."""
    try:
        p = subprocess.run(["git", "ls-files", "-z"], cwd=str(root), capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    names = {n for n in p.stdout.decode("utf-8", "replace").split("\0") if n}
    if not names:
        return None
    folders = {"/".join(n.split("/")[:i]) for n in names for i in range(1, n.count("/") + 1)}
    return frozenset(names | folders)


def _rel(path, root):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def counts(path, root=ROOT):
    """True when `path` is part of the repository (always true outside a checkout or outside the repository)."""
    t, rel = tracked(root), _rel(path, root)
    return t is None or rel is None or rel in t


def present(path, root=ROOT):
    """Path(path).exists(), but a file git doesn't track on a live install doesn't count."""
    return Path(path).exists() and counts(path, root)


def files(base, pattern="*", recursive=False, root=ROOT):
    """base.glob(pattern) (or rglob), leaving out what git doesn't track on a live install."""
    base = Path(base)
    found = base.rglob(pattern) if recursive else base.glob(pattern)
    return sorted(p for p in found if counts(p, root))
