r"""sonomill/covers/lanes.py (24 Dec 2026, roadmap 77): AI covers painted by several computers at once.

Settings > Covers > AI outpaint has one place that paints ("Where it runs") and can have more that paint at the same time
("ai_also"): this computer, another computer, the cloud service. Each place is a lane: its own thread, its own hours, its
own busy check, one queue for all. A place that is slow, busy or away never holds up the others.

  * A song is claimed before it is painted (<covers>\ai-lanes.json, "claims"), so no two places paint the same one, also
    when the nightly job and a run by hand overlap. A claim that was never given back (a crash) ends after LEASE_S.
  * "Most AI covers a night" counts all places together. The cloud keeps its own daily number as well.
  * A place that is not free is looked at again every RECHECK_S while it has hours left, or, without hours, while another
    place is still painting.
  * A computer that goes away in the middle of a cover (asleep, off, ComfyUI closed) doesn't cost the song a try: it goes
    back in the queue and another place may take it.
  * How long a cover takes is kept per place, so the time left is worked out per place (view()).

run() in ai.py does the painting for one place, here as before; it takes its songs from Night.songs().

    python -m sonomill.covers.lanes            what each place is doing, or did last
"""
import json, os, sys, threading, time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import sonomill.covers  # noqa: F401  (puts the app folder on the import path)
from sonomill.core.config_lock import lock_config
from sonomill.core.durable import replace_retry
from sonomill.covers import settings as S

NAME = {"local": "this computer", "remote": "the other computer", "cloud": "the cloud service"}
FILE = "ai-lanes.json"
LEASE_S = 12 * 3600              # a claim nobody gave back; longer than any run (the nightly job is stopped after 6 hours)
RECHECK_S = 300                  # how often a place that isn't free is looked at again
NIGHT_S = 5 * 3600 + 1800        # no place waits longer than this after the start: the job's own limit is 6 hours
AWAY_MAX = 3                     # a song the computer went away on this often counts as a failed try after all
KEEP_SECS = 20                   # covers the usual time is taken from
CPU_MAX, RAM_MIN = 80, 2 * 2 ** 30      # this computer is busy above this much processor, or with less free memory than this


# ------------------------------------------------------------------------------------------------ the file
def load(covers):
    try:
        d = json.loads((Path(covers) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    for k in ("claims", "places"):
        if not isinstance(d.get(k), dict):
            d[k] = {}
    return d


@contextmanager
def edit(covers):
    """Read, change and write ai-lanes.json with nobody in between, in this program or another."""
    p = Path(covers) / FILE
    with lock_config(p):
        d = load(covers)
        yield d
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        replace_retry(tmp, p)


# ------------------------------------------------------------------------------------------------ one night's songs
class Night:
    """The songs of one run, handed out one at a time to every place that paints."""

    def __init__(self, covers, cap, lib=None):
        """cap: most songs tried in this run, all places together."""
        self.covers, self.cap, self.lib = Path(covers), cap, lib
        self.tried, self.claimed, self.not_here = set(), set(), {}
        self.lock = threading.Lock()
        with edit(covers) as d:
            d.update(started=int(time.time()), ended=None)
            for p, v in d["places"].items():        # keep only how long covers take there
                d["places"][p] = {"secs": v.get("secs") or []}

    def note(self, place, **kw):
        with edit(self.covers) as d:
            d["places"].setdefault(place, {}).update(kw, t=int(time.time()))

    def end(self):
        with edit(self.covers) as d:
            d["ended"] = int(time.time())
            for v in d["places"].values():
                v.update(state="done", song=None)

    def _open(self, d, place=None):
        """Queue rows nobody has claimed or tried in this run, oldest first; none once the night's number is reached."""
        from sonomill.covers import ai as A
        if len(self.tried) + len(self.claimed) >= self.cap:
            return []
        now = time.time()
        held = {v for v, c in d["claims"].items() if now - c.get("t", 0) < LEASE_S}
        skip = held | self.tried | self.not_here.get(place, set())
        return [r for r in A.to_paint(self.covers, self.lib) if r["id"] not in skip]

    def left(self, place=None):
        with self.lock:
            return len(self._open(load(self.covers), place))

    def _take(self, place):
        with self.lock, edit(self.covers) as d:
            now = time.time()
            d["claims"] = {v: c for v, c in d["claims"].items() if now - c.get("t", 0) < LEASE_S}
            rows = self._open(d, place)
            if not rows:
                return None
            vid = rows[0]["id"]
            d["claims"][vid] = {"place": place, "t": int(now), "pid": os.getpid()}
            d["places"].setdefault(place, {}).update(state="painting", song=vid, since=int(now), why="", t=int(now))
            self.claimed.add(vid)
            return rows[0]

    def _give_back(self, place, vid, before, t0, alive, log):
        """After a song: count it, free the claim. -> False when the computer that paints is gone."""
        from sonomill.covers import ai as A
        after, here = A.load_state(self.covers).get(vid), True
        tried = after != before                             # untouched: the place stopped before it began this one
        good = tried and (after or {}).get("status") in ("review", "done", "applied")
        if tried and not good and alive is not None and not (alive() or alive()):
            here, away = False, (before or {}).get("away", 0) + 1
            if away < AWAY_MAX:
                tried = False
                A.update_state(self.covers, {vid: {"status": "retry", "fails": (before or {}).get("fails", 0), "away": away,
                                                   "t": int(time.time()), "error": "the computer that paints stopped answering"}})
                log("ComfyUI stopped answering: cover %s goes back in the queue, and it doesn't count as a failed try" % vid)
        with self.lock, edit(self.covers) as d:
            d["claims"].pop(vid, None)
            self.claimed.discard(vid)
            if tried:
                self.tried.add(vid)
            elif not here:                                  # another place may take it, not this one again in this run
                self.not_here.setdefault(place, set()).add(vid)
            p = d["places"].setdefault(place, {})
            p.update(state="idle", song=None, t=int(time.time()))
            if good:
                p["done"] = p.get("done", 0) + 1
                p["secs"] = (p.get("secs") or [])[1 - KEEP_SECS:] + [max(1, round(time.time() - t0))]
            elif tried:
                p["failed"] = p.get("failed", 0) + 1
        return here

    def songs(self, place, limit, alive=None, busy=None, log=print):
        """The queue rows this place paints, claimed one by one. Everything that ends the caller's loop gives the song back.
        alive(): does the computer that paints still answer (None for the cloud). busy(): why not to start another, or ""."""
        from sonomill.covers import ai as A
        n = 0
        while n < limit:
            why = busy() if busy else ""
            if why:
                log("no new cover here: %s" % why)
                return
            row = self._take(place)
            if row is None:
                return
            n, vid, t0, here = n + 1, row["id"], time.time(), True
            before = A.load_state(self.covers).get(vid)
            try:
                yield row
            finally:
                here = self._give_back(place, vid, before, t0, alive, log)
            if not here:
                return


# ------------------------------------------------------------------------------------------------ is this computer free
def busy_here(comfy=None, sample_s=3):
    """Why this computer should not start a cover now, or "". Settings: "Wait while this computer is busy"."""
    from sonomill.ops import sysstat
    try:
        q = json.loads(comfy._req("/queue", timeout=5))
        jobs = len(q.get("queue_running") or []) + len(q.get("queue_pending") or [])
        if jobs:
            return "its ComfyUI has %d other %s" % (jobs, "job" if jobs == 1 else "jobs")
    except Exception:
        pass                                    # no queue to read: run() finds out itself whether ComfyUI answers
    m = sysstat.mem()
    if m and m[1] < RAM_MIN:
        return "only %.1f GB of memory is free" % (m[1] / 2 ** 30)
    i0, t0 = sysstat.cpu_times()
    time.sleep(sample_s)
    i1, t1 = sysstat.cpu_times()
    if t1 > t0:
        pct = round(100 * (1 - (i1 - i0) / (t1 - t0)))
        if pct > CPU_MAX:
            return "its processor is busy (%d%%)" % pct
    return ""


# ------------------------------------------------------------------------------------------------ all places together
def _root(url):
    return str(url or "").rstrip("/").lower().replace("//localhost", "//127.0.0.1")


def places(cfg, raw=None):
    """S.places(cfg), without a second lane for a ComfyUI that is really the same one."""
    from sonomill.covers import ai as A
    out = S.places(cfg)
    if "local" in out and "remote" in out and _root(S.comfyui_url(raw)) == _root(A.comfy_url({"ai_where": "local"})):
        out.remove("remote")
    return out


def _until_open(hours, now):
    """Seconds until these hours begin; 0 inside them."""
    from sonomill.covers import ai as A
    if A.in_window(hours, now):
        return 0
    a = A._parse_window(hours)[0]
    start = now.replace(hour=a.hour, minute=a.minute, second=0, microsecond=0)
    return ((start if start > now else start + timedelta(days=1)) - now).total_seconds()


def run_all(covers, cfg, cap, log=print, now=None, comfy=None, lib=None, cloud=None, sleep=time.sleep):
    """One run with every place at once. now: a datetime, a function that gives one, or None for the clock. comfy: {place: Comfy}
    (tests). -> {"done", "failed", "places": {place: {"done", "failed", "why"}}}"""
    from sonomill.covers import ai as A
    clock = now if callable(now) else (lambda: now or datetime.now())
    lanes, comfy = places(cfg), dict(comfy or {})
    for p in lanes:
        if p != "cloud" and p not in comfy:
            comfy[p] = A.Comfy(A.comfy_url({"ai_where": p}))
    if cfg["ai_cloud_fallback"] and "cloud" not in lanes and not any(comfy[p].alive() for p in lanes):
        log("ComfyUI answers nowhere: using the cloud service instead")
        lanes = ["cloud"]
    night, start = Night(covers, cap, lib), clock()
    res, painting = {p: {"done": 0, "failed": 0, "why": ""} for p in lanes}, set(lanes)

    def again(p, got):
        """Is it worth looking at this place again later in this run?"""
        why, at = str(got.get("skipped") or ""), clock()
        left = NIGHT_S - (at - start).total_seconds()
        if left <= 0 or why.startswith("cloud") or (p == "cloud" and not why):
            return False
        hours = S.hours(cfg, p)
        return _until_open(hours, at) < left if hours else bool(painting - {p})

    def lane(p):
        last = [""]

        def say(m):
            last[0] = str(m)
            log("%s: %s" % (NAME[p], m))
        try:
            while True:
                painting.add(p)
                got = A.run(covers, log=say, now=clock() if now else None, comfy=comfy.get(p), lib=lib, cloud=cloud,
                            place=p, night=night)
                painting.discard(p)
                res[p]["done"] += got.get("done", 0)
                res[p]["failed"] += got.get("failed", 0)
                if not night.left(p):
                    last[0] = ""
                    break
                if not again(p, got):
                    break
                night.note(p, state="waiting", why=last[0])
                sleep(RECHECK_S)
        except Exception as e:                      # one place's trouble stays there
            say("stopped (%s: %s)" % (type(e).__name__, e))
        finally:
            painting.discard(p)
            res[p]["why"] = last[0]
            night.note(p, state="done", song=None, why=last[0])
    threads = [threading.Thread(target=lane, args=(p,), name="covers-" + p, daemon=True) for p in lanes]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    night.end()
    return {"done": sum(r["done"] for r in res.values()), "failed": sum(r["failed"] for r in res.values()), "places": res}


# ------------------------------------------------------------------------------------------------ what each place is doing
def view(covers, cfg=None, now=None):
    """For Settings > Covers: {"running", "waiting", "left_s", "places": [{place, label, hours, state, song, since, usual_s,
    left_s, done, failed, why}]}. usual_s: the middle one of the last covers there; left_s: of the cover it is on, and for all
    waiting covers with the places that paint now. None: not known yet."""
    from sonomill.covers import ai as A
    cfg, now, d = cfg or S.load(), now or time.time(), load(covers)
    # a job that was killed can't say so: after the longest night plus an hour nothing is running any more
    running = bool(d.get("started")) and not d.get("ended") and now - d["started"] < NIGHT_S + 5400
    out, rate = [], 0.0
    for p in places(cfg):
        v = d["places"].get(p) or {}
        secs = sorted(v.get("secs") or [])
        usual = secs[len(secs) // 2] if secs else None
        state = (v.get("state") or "idle") if running else "idle"
        paints = state == "painting" and v.get("since")
        if paints and usual:
            rate += 1 / usual
        out.append({"place": p, "label": NAME[p], "hours": S.hours(cfg, p), "state": state, "song": v.get("song") if paints else None,
                    "since": v.get("since") if paints else None, "usual_s": usual,
                    "left_s": max(60, round(usual - (now - v["since"]))) if paints and usual else None,
                    "done": v.get("done", 0), "failed": v.get("failed", 0), "why": v.get("why") or ""})
    waiting = len(A.to_paint(Path(covers)))
    return {"running": running, "waiting": waiting, "left_s": round(waiting / rate) if rate and waiting else None, "places": out}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from sonomill.covers import ai as _A
    print(json.dumps(view(_A.covers_dir()), indent=1))
