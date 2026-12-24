r"""worker_version.py (15 Dec 2026, roadmap 37b): is the Worker computer running the same Worker files as this server?

The Worker only changes when install.ps1 is run on it again, so after a server update it can fall behind without anyone
noticing. Its agent now says, in every /status answer, which files it runs ("agent": {"code": ..., "version": ...}):

  code     a short fingerprint of the Worker's own files (worker-agent.py, worker-window.pyw, restart.ps1), line endings
           ignored. The server works out the same fingerprint from its own worker/ folder, so equal means in step.
  version  the Sonomill version install.ps1 was run from (written into agent.json), for people to read.

The fingerprint decides; the version is only shown. A Worker installed before this change sends neither, which reads as
"update recommended", never as an error: it still works, it just can't say what it runs.

The last answer seen is kept in digest/worker-seen.json (written by whoever read /status: the laptop panel and the
Worker check in laptop_llm). Standard library only.
"""
import hashlib
import json
import sys as _sys
import time
from pathlib import Path as _P

import sonomill.worker  # noqa: E402  (puts the app folder on the import path)
import sonopaths  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

FILES = ("worker-agent.py", "worker-window.pyw", "restart.ps1")   # keep in step with worker-agent.py's AGENT_FILES
HERE = sonomill.worker.app_folder()
SEEN = _P(str(sonopaths.NAV)) / "digest" / "worker-seen.json"
REWRITE_S = 300                       # the same answer is written again at most every 5 minutes


def fingerprint(folder):
    """The same fingerprint worker-agent.py computes for itself. None when none of the files is there."""
    h = hashlib.sha256()
    found = False
    for name in FILES:
        try:
            data = (_P(folder) / name).read_bytes()
        except OSError:
            continue
        found = True
        h.update(name.encode("utf-8") + b"\0" + data.replace(b"\r", b"") + b"\0")
    return h.hexdigest()[:12] if found else None


def expected(root=None):
    """{"code", "version"} of the Worker files this server would install."""
    root = _P(root) if root else HERE
    try:
        import updatecheck
        version = updatecheck.installed(root)
    except Exception:
        version = None
    return {"code": fingerprint(root / "worker"), "version": version}


def load(path=None):
    try:
        d = json.loads(_P(path or SEEN).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def record(status, now=None, path=None):
    """Note what the Worker said about itself in a /status answer. Never raises."""
    try:
        now = time.time() if now is None else now
        ident = status.get("agent") if isinstance(status, dict) else None
        ident = ident if isinstance(ident, dict) else {}
        code = ident.get("code") if isinstance(ident.get("code"), str) else None
        version = ident.get("version") if isinstance(ident.get("version"), str) else None
        new = {"code": code and code[:40], "version": version and version[:40], "seen_at": int(now)}
        p = _P(path or SEEN)
        old = load(p)
        if old and old.get("code") == new["code"] and old.get("version") == new["version"] \
                and now - (old.get("seen_at") or 0) < REWRITE_S:
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(new), encoding="utf-8")
        replace_retry(str(tmp), str(p))
    except Exception as e:  # noqa: BLE001
        print("couldn't note the Worker's version: %s" % type(e).__name__, file=_sys.stderr)


UPDATE_HOW = "Run install.ps1 again on the Worker computer (Settings > AI and Worker explains how)."


def compare(seen=None, exp=None):
    """-> {"state": "current" | "update" | "unknown", "label", "text", "version", "seen_at"}."""
    seen = load() if seen is None else seen
    exp = expected() if exp is None else exp
    if not seen:
        return {"state": "unknown", "label": "Not checked yet", "version": None, "seen_at": None,
                "text": "The server hasn't heard from the Worker since this check was added."}
    out = {"version": seen.get("version"), "seen_at": seen.get("seen_at")}
    if not seen.get("code"):
        return dict(out, state="update", label="Update recommended",
                    text="This Worker was installed before it could report its version. It still works. " + UPDATE_HOW)
    if exp.get("code") and seen["code"] == exp["code"]:
        # 16 Dec 2026: same files, so they are this server's version. The Worker's own label can lag behind: a Beta is
        # only a tag, and a Worker installed from a main download reads the last release from sonomill/__init__.py.
        version = exp.get("version") or seen.get("version")
        return dict(out, version=version, state="current", label="Up to date",
                    text="The Worker runs the same files as this server%s." % (
                        " (Sonomill %s)" % version if version else ""))
    if not exp.get("code"):
        return dict(out, state="unknown", label="Can't compare",
                    text="This server's own worker folder is missing, so there's nothing to compare with.")
    was = " It was installed from Sonomill %s; the server runs %s." % (seen["version"], exp.get("version") or "a newer one") \
        if seen.get("version") and seen.get("version") != exp.get("version") else ""
    return dict(out, state="update", label="Update recommended",
                text="The Worker's files differ from this server's." + was + " " + UPDATE_HOW)
