"""safepath.py (11 Dec 2026, code scanning): build a file path from a folder plus something that came from outside (a request,
a file list), and refuse anything that would leave that folder: "..", an absolute path, a link pointing out, a NUL byte.

The check is written the way CodeQL recognises a path guard (make the path real, then compare its start with the folder),
so the scanner sees the protection that the older hand-written checks also gave.
    inside(base, *parts) -> the real path, or None when it would leave base
"""
import os


def inside(base, *parts):
    """Real path of base joined with parts when it stays inside base (base itself counts), else None."""
    # A NUL byte ends the name early in the OS; Linux realpath raises on it, Windows realpath does not.
    if any("\x00" in str(x) for x in (base, *parts)):
        return None
    try:
        root = os.path.realpath(str(base))
        p = os.path.realpath(os.path.join(root, *[str(x) for x in parts]))
    except (OSError, ValueError, TypeError):
        return None
    prefix = root if root.endswith(os.sep) else root + os.sep
    if p.startswith(prefix):
        return p
    if os.path.normcase(p) == os.path.normcase(root):
        return root
    return None
