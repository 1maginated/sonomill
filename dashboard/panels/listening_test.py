"""The blind listening test (25 Dec 2026, roadmap 79b): Settings > Mixes and Discovery > Blind listening test. The rules are in
sonomill/discovery/listening_test.py, the slow work in listening_test_run.py, which this starts as a program of its own.
Until the test is over nothing here says which side a song is from, what it is called or how many were kept.
Actions: start, mix {"seed", "rows", "saved"}, go {"sitting"}, answer {"song", "keep", "known", "heard"}, back, end.
"""
import os
import subprocess
import sys as _sys
import time
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import common as c

ID = "listening_test"
TITLE = "Blind listening test"
ORDER = 98
TTL = 5
PAGE, TAB, SLOT, ICON = "settings", "listeningtest", "main", "headphones"
NO_WIN = 0x08000000 if os.name == "nt" else 0
_job = {"p": None}


def running():
    from sonomill.discovery import listening_test as T
    p = _job["p"]
    return bool((p and p.poll() is None) or (T.job() or {}).get("running"))


def get():
    from sonomill.discovery import listening_test as T
    d = dict(T.view(), on=T.on())
    if running():                                 # just started: what job.json says is still from the last time, if it is there at all
        d["job"] = dict(d["job"] if d.get("job") and d["job"]["running"] else {"text": "Starting", "done": None, "total": None}, running=True, error="")
    return {"data": d, "status": "ok", "alerts": [], "summary": "off" if not d["on"] else {"none": "not started", "done": "finished"}.get(d["phase"], "under way")}


def _run(ctx, uid, *args):
    from sonomill.discovery import listening_test as T
    T.folder().mkdir(parents=True, exist_ok=True)
    with open(T.folder() / "run.log", "a", encoding="utf-8") as log:
        log.write("\n[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M"), " ".join(args)))
        log.flush()
        _job["p"] = subprocess.Popen([_sys.executable, "-m", "sonomill.discovery.listening_test_run", *args], cwd=str(c.NAV), stdout=log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, creationflags=NO_WIN, env=dict(os.environ, PYTHONIOENCODING="utf-8", SONO_UID=uid))
    ctx.log("listening test: working %s" % " ".join(args))


def _me(ctx):
    """(uid, name) of the admin who asks: the listener whose taste the test is about."""
    from sonomill.core import users
    if not getattr(ctx, "proxied", False):
        return users.OWNER_UID, users.owner().get("name") or "the owner"
    uid = users.by_nd_name(ctx.user)
    if not uid:
        raise ValueError("Your account isn't one of Sonomill's listeners, so there are no plays to start from.")
    return uid, users.get(uid).get("name") or ctx.user


def act(action, body, ctx):
    from sonomill.discovery import listening_test as T
    if not T.on():
        return 409, {"error": "The listening test is off. Switch it on in Mixes and Discovery."}
    test = T.read("test.json")
    try:
        if action == "start":
            before = T.view().get("before") if not test else None
            uid, who = _me(ctx)
            T.create(uid, who, again=bool(before and before["again"]))
            _run(ctx, uid)
        elif not test:
            return 409, {"error": "There is no test. Start one first."}
        elif action == "mix":
            n = T.save_mix(test, str(body.get("seed") or ""), body.get("rows"), body.get("saved") if isinstance(body.get("saved"), (int, float)) else None)
            return 200, {"ok": True, "songs": n, "message": "Read %d songs." % n}
        elif action == "go":
            if not running():
                v, args = T.view(), []
                if v["phase"] == "done":
                    return 409, {"error": "The test is over."}
                if v["phase"] == "break":
                    args = ["--sitting", str(v["sitting"] + 1)]
                _run(ctx, test["uid"], *args)
        elif action == "answer":
            if not all(isinstance(body.get(k), bool) for k in ("keep", "known")) or not isinstance(body.get("heard", 0), (int, float)):
                return 400, {"error": "An answer is missing."}
            T.answer(test, str(body.get("song") or ""), body["keep"], body["known"], body.get("heard", 0))
            T.settle()
            if T.view().get("waiting") and not running():         # a song they knew: its side's next one is needed
                _run(ctx, test["uid"])
        elif action == "back":
            T.take_back(test)
        elif action == "end":
            if running():
                return 409, {"error": "Something is still being made ready. Wait until it is done."}
            if T.view()["phase"] != "done":
                ctx.need_confirm(body, "Stop this test? Your answers so far won't count, and its songs are deleted.")
            T.end()
            ctx.log("listening test: put away")
        else:
            return 404, {"error": "unknown action"}
    except ValueError as e:
        return 400, {"error": str(e)}
    return 200, {"ok": True, "data": get()["data"]}
