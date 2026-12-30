r"""Which AI model fills this computer's memory, and which job is using it (30 Dec 2026). Read-only.

The memory alert said only "RAM usage high", so an admin had to work out each time that the nightly job had a 17 GB model loaded.
seen() looks (it starts a program, so ask for it only while memory is high) and words() turns that into the alert:

    info   a scheduled job is running and uses the model that fills the memory: expected, and over when the job is
    warn   everything else: the model sits idle, something other than a scheduled job uses it, or no model explains it

LM Studio says when a model was last used. Ollama doesn't, so its models are named and the alert stays a warning. A model's size
is all of it, also the part on a graphics card (Ollama says how much that is, LM Studio doesn't).
"""
import json
import os
import socket
import subprocess
import time
import urllib.request
from urllib.parse import urlsplit

import sonomill.models  # noqa: F401  (puts the app folder on the import path)

HIGH = 90                                                              # percent: dashboard/panels/serverhealth.py opens the alert above it
HERE = ("127.0.0.1", "localhost", "::1", "host.docker.internal", "ollama")      # names an AI server on this computer goes by
AI_JOBS = ("library-sync", "nightly-digest", "cover-ai", "discovery-weekly")    # Sonomill's own jobs that ask a language model
# Windows tasks that name the app folder and are no such job: they run all day, or for a moment every few minutes
NOT_AI = {"navidrome dashboard", "sonomill listener page", "youtube listen receiver", "navidrome now playing poll", "navidrome hw monitor",
          "sonomill updater", "boot check", "direct flag sync", "duckdns update"}
RUNNING = 0x41301                                                      # Task Scheduler's "the task is running now"


def _ollama(base, get=None):
    def ask(url):
        with urllib.request.urlopen(url, timeout=4) as r:
            return json.load(r)
    root = base.rstrip("/")
    d = (get or ask)((root[:-3] if root.endswith("/v1") else root) + "/api/ps")
    return [{"name": str(m.get("name") or "?"), "gb": max(0, (m.get("size") or 0) - (m.get("size_vram") or 0)) / 2 ** 30, "busy": None, "idle_min": None}
            for m in d.get("models") or []]


def _lmstudio(now):
    from sonomill.models import lmroom
    rows = lmroom.loaded()
    if rows is None:
        return None
    out = []
    for m in rows:
        if m.get("deviceIdentifier"):                                  # on another computer, through LM Link
            continue
        last = m.get("lastUsedTime")
        out.append({"name": str(m.get("identifier") or m.get("modelKey") or "?"), "gb": (m.get("sizeBytes") or 0) / 2 ** 30,
                    "busy": bool(lmroom.why_busy(m, now * 1000)),
                    "idle_min": int((now - last / 1000) // 60) if isinstance(last, (int, float)) and last > 0 else None})
    return out


def _answers(host, port):
    try:
        socket.create_connection((host, port), timeout=1).close()
        return True
    except OSError:
        return False


def models(now=None):
    """[{"name", "gb", "busy": True, False or None (not known), "idle_min"}], the biggest first. None when that can't be read, or
    when no AI server runs on this computer. LM Studio's port is tried first: asking its program could start it."""
    import sonopaths
    try:
        base = sonopaths.llm_base() or ""
        at = urlsplit(base)
        here = (at.hostname or "").lower() in HERE
        if sonopaths.AI_BACKEND == "ollama":
            rows = _ollama(base) if here else None
        else:
            port = at.port if here and at.port else sonopaths.AI_PORTS["lmstudio"]
            rows = _lmstudio(time.time() if now is None else now) if _answers("127.0.0.1", port) else None
    except Exception:
        return None
    return rows if rows is None else sorted(rows, key=lambda m: -m["gb"])


def _own_scheduler():
    from sonomill.ops import scheduler
    own = {j.get("name") for j in scheduler._read(scheduler.USER_FILE).get("extra_jobs") or []}
    return [j.get("title") or n for n, j in sorted(((scheduler.read_status() or {}).get("jobs") or {}).items())
            if j.get("state") == "running" and (n in AI_JOBS or n in own)]


def _windows(tasks=None):
    from sonomill.ops import lost_files
    from sonomill.settings import wintasks
    out = []
    for t in lost_files.windows_tasks() if tasks is None else tasks:
        name = str(t.get("n") or "")
        if int(t.get("r") or 0) & 0xFFFFFFFF != RUNNING or name.lower() in NOT_AI:
            continue
        cmd = " ; ".join("%s %s" % (a.get("x") or "", a.get("g") or "") for a in t.get("a") or [])
        job = wintasks.job_of({"name": name, "cmd": cmd})
        if job is None or job in AI_JOBS:                              # None: a task of this server's own, which may well ask a model
            out.append(name)
    return sorted(out)


def running_jobs():
    """The names of the scheduled jobs running now that may ask a language model. [] when that can't be read."""
    import sonopaths
    try:
        if sonopaths.SCHEDULER == "builtin":
            return _own_scheduler()
        return _windows() if os.name == "nt" else []
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        return []


def seen():
    """What words() needs. The jobs are only looked up when a model is in use."""
    rows = models()
    return {"models": rows, "jobs": running_jobs() if any(m["busy"] for m in rows or []) else []}


def _list(names):
    return names[0] if len(names) == 1 else "%s and %s" % (", ".join(names[:-1]), names[-1])


def _named(rows):
    return _list(["%s (%.0f GB)" % (m["name"], m["gb"]) for m in rows[:3]])


def words(ram, look=None, held=""):
    """ram: (percent used, GB used, GB in all); look: what seen() gave, or None. -> (level, text) for the memory alert."""
    pct, used, total = ram
    head = "RAM usage high: %.0f%%%s" % (pct, held)
    rows = (look or {}).get("models")
    if rows is None:
        return "warn", head
    rows = [m for m in rows if m["gb"] >= 0.5]
    if not rows:
        return "warn", head + ". No AI model is loaded, so something else fills it."

    def explains(some):
        return bool(some) and 100.0 * (used - sum(m["gb"] for m in some)) / total <= HIGH
    busy = [m for m in rows if m["busy"]]
    if explains(busy):
        jobs = look.get("jobs") or []
        if jobs:
            return "info", "%s. That is expected: %s in use while %s run%s." % (
                head, _named(busy) + (" is" if len(busy) == 1 else " are"), _list(jobs[:3]), "s" if len(jobs) == 1 else "")
        return "warn", "%s. %s in use, but not by a scheduled job." % (head, _named(busy) + (" is" if len(busy) == 1 else " are"))
    if not explains(rows):
        return "warn", "%s. Loaded AI models: %s. They don't explain it on their own." % (head, _named(rows))
    idle = [m for m in rows if m["busy"] is False]
    if not idle:
        return "warn", "%s. The AI model %s is loaded." % (head, _named(rows))
    m = idle[0]
    return "warn", "%s. The AI model %s is loaded and %s. Unload it, or give it a shorter idle time, to get that memory back." % (
        head, _named([m]), "hasn't been used for %d min" % m["idle_min"] if m["idle_min"] else "nothing is using it")
