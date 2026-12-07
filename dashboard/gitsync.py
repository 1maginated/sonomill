r"""gitsync.py (31 Oct 2026): what the dashboard's "Commit now" and "Pull now" buttons do. Standard library only.
  commit(dry=False) -> (http_code, {"ok", "message"})   runs C:\navidrome\git-autosync.ps1 on this PC (the same script the 30-minute task runs: it commits
                                                         C:\navidrome and D:\Music and pushes, with its safety net against keys, tokens, big files).
  pull()            -> (http_code, {"ok", "message"})   asks the laptop agent (POST /git/pull, agent v2.2+) to run git-autopull.ps1 -Force on the laptop:
                                                         fetch and fast-forward main, gate skipped. Respects the laptop on/off switch.
  status()          -> dict for the panel (server HEAD, uncommitted files, unpushed commits, laptop agent answer and version).
Nothing here takes a command or path from the request. One action at a time (a second click while one runs gets a 409).
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import os, subprocess, sys, threading, time

REPO = str(_sp.NAV)
SYNC = str(_sp.NAV / r"git-autosync.ps1")
SYNC_LOG = str(_sp.NAV / r"git-autosync.log")
GIT = r"C:\Program Files\Git\cmd\git.exe"
if not os.path.exists(GIT):
    GIT = "git"
NOWIN = 0x08000000 if os.name == "nt" else 0
_lock = threading.Lock()
LAST = {"commit": None, "pull": None}          # {"ok": bool, "message": str, "at": epoch}
_st = [0.0, None]                              # cached status (15 s)


def _git(*args, timeout=25):
    try:
        r = subprocess.run([GIT, "-C", REPO, *args], capture_output=True, text=True, timeout=timeout, creationflags=NOWIN)
        return r.returncode, (r.stdout or "").strip()
    except Exception:
        return -1, ""


def _unpushed():
    rc, n = _git("rev-list", "--count", "agent/main..main")
    return int(n) if rc == 0 and n.isdigit() else None


def _log_since(t0):
    """git-autosync.log lines written since t0 (the log skips a message identical to the one before it, so a quiet run can add nothing)."""
    start = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0 - 1))
    try:
        with open(SYNC_LOG, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()[-60:]
    except OSError:
        return []
    return [l[20:] for l in lines if len(l) > 20 and l[:19] >= start]


def _done(kind, code, ok, msg):
    LAST[kind] = {"ok": ok, "message": msg, "at": time.time()}
    _st[0] = 0.0
    return code, {"ok": ok, "message": msg}


def commit(dry=False):
    if not _lock.acquire(blocking=False):
        return 409, {"ok": False, "message": "Another git action is still running. Try again in a moment."}
    try:
        _st[0] = 0.0
        _, before = _git("rev-parse", "HEAD")
        t0 = time.time()
        cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SYNC] + (["-DryRun"] if dry else [])
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=180, creationflags=NOWIN)
        except subprocess.TimeoutExpired:
            return _done("commit", 504, False, "The commit and push took longer than 3 minutes and was stopped. Check git-autosync.log.")
        lines = _log_since(t0)
        if r.returncode != 0:
            tail = ((r.stderr or r.stdout or "").strip().splitlines() or ["no output"])[-1]
            return _done("commit", 500, False, "git-autosync.ps1 failed: " + tail[:200])
        problems = [l for l in lines if any(w in l for w in ("ABORTED", "FAILED", "busy", "not on main", "not a git repo"))]
        if problems:
            return _done("commit", 200, False, problems[0][:300])
        if dry:
            d = [l for l in lines if "DRY RUN" in l]
            return 200, {"ok": True, "message": (d[0] if d else "Dry run finished, nothing to report.")[:300]}
        _, after = _git("rev-parse", "HEAD")
        ahead = _unpushed()
        if ahead:
            return _done("commit", 200, False, "Committed, but %d commit(s) have not reached the agent remote yet. Check git-autosync.log." % ahead)
        music = [l for l in lines if "committed" in l and str(_sp.MUSIC) in l]
        if after != before:
            _, subj = _git("log", "-1", "--format=%h %s")
            msg = "Committed and pushed: " + subj
        elif music:
            msg = "D:\\Music committed and pushed. C:\\navidrome had nothing new."
        else:
            msg = "Nothing new to commit. The server is already in step with the remote."
        return _done("commit", 200, True, msg)
    finally:
        _lock.release()


def pull():
    if not _lock.acquire(blocking=False):
        return 409, {"ok": False, "message": "Another git action is still running. Try again in a moment."}
    try:
        if str(_sp.NAV) not in sys.path:
            sys.path.append(str(_sp.NAV))
        import laptop_ctl as LC
        if not LC._enabled():
            return _done("pull", 409, False, "The laptop switch is OFF, so this PC is not contacting the laptop. Switch it ON first.")
        # 7 Dec 2026 (Worker W1): the Sonomill Worker agent runs the pull when its agent.json names a pull script; while the old
        # v2 agent still runs on another port, a Worker without one answers 404 and the old agent is asked instead.
        code, d = LC._req("POST", "/git/pull", timeout=130, port=LC.PORT)
        if LC.LEGACY_PORT != LC.PORT and (code is None or code == 404):
            code, d = LC._req("POST", "/git/pull", timeout=130, port=LC.LEGACY_PORT)
        d = d if isinstance(d, dict) else {}
        if code is None:
            return _done("pull", 502, False, "The laptop agent did not answer: the laptop is asleep, on battery (the agent stops there), off Tailscale, or the agent is not running.")
        if code == 404 and d.get("error") == "not found":
            return _done("pull", 501, False, "The laptop agent is an older version without the pull route. Update it once (see the note under the buttons).")
        if code == 401:
            return _done("pull", 502, False, "The laptop agent refused the token. Copy worker.token from this PC's worker folder (older installs: laptop-helper\\laptop-agent.token) to the Worker computer.")
        if code == 429:
            return _done("pull", 502, False, "The laptop agent is locked for 5 minutes after wrong tokens.")
        if d.get("ok"):
            return _done("pull", 200, True, "Laptop: " + str(d.get("note") or "pulled"))
        return _done("pull", 502, False, "Laptop pull failed: " + str(d.get("error") or d.get("note") or "HTTP %s" % code)[:300])
    finally:
        _lock.release()


def _ver(s):
    try:
        return tuple(int(x) for x in str(s).lstrip("v").split("."))
    except ValueError:
        return (0,)


def status():
    """Cheap enough for a panel (3 git calls, 1-2 short requests: the Worker, then the old v2 agent), cached 15 s."""
    if time.time() - _st[0] < 15 and _st[1] is not None:
        return _st[1]
    _, head = _git("log", "-1", "--format=%h %s")
    rc, dirty = _git("status", "--porcelain")
    n_dirty = len([l for l in dirty.splitlines() if l.strip()]) if rc == 0 else None
    out = {"head": head, "dirty": n_dirty, "unpushed": _unpushed(), "agent": None, "agent_ver": None, "switch_on": True}
    try:
        if str(_sp.NAV) not in sys.path:
            sys.path.append(str(_sp.NAV))
        import laptop_ctl as LC
        out["switch_on"] = bool(LC._enabled())
        if out["switch_on"]:
            # The Sonomill Worker (W1) first: any 200 from it means the pull route is there.
            code, d = LC._req("GET", "/stats", timeout=4, port=LC.PORT)
            if code == 200 and isinstance(d, dict):
                out["agent"], out["agent_ver"], out["pull_ready"] = True, "Worker", True
            elif LC.LEGACY_PORT == LC.PORT:
                out["agent"] = False
            else:
                code, d = LC._req("GET", "/stats", timeout=4, port=LC.LEGACY_PORT)
        if out["switch_on"] and out["agent"] is None:
            if code == 200 and isinstance(d, dict):
                out["agent"], out["agent_ver"] = True, d.get("agent")
            elif code == 404:
                out["agent"], out["agent_ver"] = True, "older than v2.1"
            else:
                out["agent"] = False
    except Exception:
        out["agent"] = False
    if "pull_ready" not in out:
        out["pull_ready"] = bool(out["agent"]) and _ver(out["agent_ver"]) >= (2, 2)
    _st[0], _st[1] = time.time(), out
    return out
