r"""The blind listening test (25 Dec 2026, roadmap 79b): are Sonomill's new songs close enough to YouTube's to be worth a player?

The plan, what makes it fair and the limits are in docs/designs/browser-player-79.md. This file holds the test's rules and its
files; it starts nothing and reads no website, so the dashboard can use it on every page load. The slow work (seeds, Mix lists,
songs) is listening_test_run.py, a program of its own.

A test in short: 18 seed songs. For each seed the listener saves their own YouTube Mix, and Sonomill reads the public one. Each
side then has a queue of new songs per seed, made on the same day and frozen: the first PER_SEED count, the ones after them
take the place of a song the listener turns out to know. 6 seeds make a sitting. Which song is from which side stays in
test.json; view() never says it before the test is over.

Files, each written by one program only (digest\listening-test\):
  test.json       seeds, lists and queues: listening_test_run.py (create() writes the first one)
  mixes\<id>.json the listener's own Mix for a seed, as their browser read it: the dashboard
  answers.jsonl   one line per answer, later ones win: the dashboard
  job.json        how far the program is: listening_test_run.py
  used.json       songs heard in earlier tests, so a repeat has only new ones
  past\           finished and stopped tests
The songs lie in <ai>\tmp\listening-test, outside the library, and are deleted when the test ends.
"""
import json
import math
import os
import re
import secrets
import shutil
import time
from pathlib import Path

import sonomill.discovery  # noqa: F401  (puts the app folder on the import path)
import sonopaths
from sonomill.core.durable import replace_retry

SEEDS, SPARE_SEEDS = 18, 12          # seeds asked for, and more for the ones whose Mix has too little that is new
PER_SEED = 3                         # new songs a side gives for each seed
SPARES = 4                           # songs after those, for the ones the listener knows after all
NEED = PER_SEED + 1                  # new songs a Mix must have to be used
SITTINGS = 3
LISTEN_S = 60                        # how long a song plays at most
SIDES = ("youtube", "sonomill")
# The limits, fixed on 23 Dec 2026 before anybody listened. Don't change them while a test runs.
FIRST_BEHIND, FIRST_LOW = 7, 3       # after the first sitting, of 18 songs a side
GO_SHARE, STOP_SHARE, MARGIN = 0.40, 0.25, 0.20
T90 = {5: 1.476, 6: 1.440, 7: 1.415, 8: 1.397, 9: 1.383, 10: 1.372, 11: 1.363, 12: 1.356, 13: 1.350, 14: 1.345, 15: 1.341, 16: 1.337, 17: 1.333}

VID = re.compile(r"[A-Za-z0-9_-]{11}")
KEY = re.compile(r"[a-f0-9]{16}")
STALE_S = 90                         # a job that hasn't said anything for this long has stopped


def on():
    """The switch in Settings > Mixes and Discovery."""
    from sonomill.settings import mixes
    return bool(mixes.SETTINGS.values().get("discovery.listening_test"))


def folder():
    return Path(sonopaths.DIGEST) / "listening-test"


def songs_folder():
    return Path(sonopaths.AI) / "tmp" / "listening-test"


# ------------------------------------------------------------------------------------------------ files
def read(name, default=None):
    try:
        return json.loads((folder() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write(name, data):
    f = folder() / name
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_retry(tmp, f)


def create(uid, who, again=False):
    """A new, empty test for one listener. again: the one repeat with new songs."""
    if read("test.json"):
        raise ValueError("A test is already here.")
    write("test.json", {"v": 1, "uid": uid, "who": who, "round": 2 if again else 1, "started": time.time(), "seeds": [], "open": 0})


def save_mix(test, seed, rows, saved=None):
    """Keep the Mix a listener saved for a seed: [{"id", "title", "channel", "seconds"}] in YouTube's order. Raises ValueError with
    a sentence for the page."""
    if seed not in {s["id"] for s in asked(test)}:
        raise ValueError("That page is the Mix of another song. Save the Mixes in the list.")
    if test.get("plan"):
        raise ValueError("The lists are made already.")
    if saved and saved < test["started"] - 3600:
        raise ValueError("That page was saved before this test began. Save it again, so both lists are from the same day.")
    out, seen = [], {seed}
    for r in rows if isinstance(rows, list) else []:
        vid = str((r or {}).get("id") or "") if isinstance(r, dict) else ""
        if not VID.fullmatch(vid) or vid in seen or len(out) >= 60:
            continue
        seen.add(vid)
        s = r.get("seconds")
        out.append({"id": vid, "title": str(r.get("title") or "")[:300], "channel": str(r.get("channel") or "")[:200],
                    "seconds": float(s) if isinstance(s, (int, float)) and 0 < s < 1e6 else None})
    if len(out) < 5:
        raise ValueError("There is no Mix in that page. Open the link, wait until the list of songs shows beside the video, and save the page then.")
    write("mixes/%s.json" % seed, {"at": time.time(), "saved": saved, "rows": out})
    return len(out)


def answers():
    """{song: its last answer}, in the order they were given."""
    out = {}
    try:
        lines = (folder() / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            a = json.loads(line)
        except ValueError:
            continue
        out.pop(a.get("song") or a.get("undo"), None)
        if a.get("song"):
            out[a["song"]] = a
    return out


def _note(row):
    folder().mkdir(parents=True, exist_ok=True)
    with open(folder() / "answers.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(row, at=round(time.time()))) + "\n")


def job():
    """{"what", "text", "done", "total", "running", "error"} of the program, or None before it ever ran."""
    j = read("job.json")
    if not isinstance(j, dict):
        return None
    running = j.get("state") == "running" and time.time() - (j.get("at") or 0) < STALE_S
    error = j.get("error") or ("It stopped before it was finished." if j.get("state") == "running" and not running else "")
    return {"what": j.get("what"), "text": j.get("text") or "", "done": j.get("done"), "total": j.get("total"), "running": running, "error": error}


# ------------------------------------------------------------------------------------------------ the queues
def asked(test):
    """The seeds in use: the first SEEDS that weren't set aside."""
    return [s for s in test["seeds"] if not s.get("out")][:SEEDS]


def sitting_of(i):
    """Seeds come heaviest first, taste by taste, so dealing them out in turn gives every sitting some of each."""
    return i % SITTINGS + 1


def usable(test, given, side, seed):
    """The songs that count for one seed on one side: the first PER_SEED of its queue that could be fetched and weren't known."""
    songs = test["plan"]["songs"]
    return [k for k in test["plan"]["queues"][side][seed] if not songs[k].get("failed") and not (given.get(k) or {}).get("known")][:PER_SEED]


def in_sitting(test, given, n):
    """The songs of a sitting, in the order they play. A song both sides chose is there once."""
    keys = {k for side in SIDES for seed, at in test["plan"]["sitting"].items() if at == n for k in usable(test, given, side, seed)}
    return sorted(keys, key=lambda k: test["plan"]["songs"][k]["order"])


def ready(key):
    return (songs_folder() / (key + ".mp3")).is_file()


def song_file(key):
    """The song to play, while the test is on; None for anything else. The key comes from the page, so it is only ever compared
    with the names in the folder: the path that is opened is the folder's own."""
    if not on() or not KEY.fullmatch(key or ""):
        return None
    try:
        with os.scandir(songs_folder()) as files:
            return next((Path(f.path) for f in files if f.name == key + ".mp3" and f.is_file(follow_symlinks=False)), None)
    except OSError:
        return None


def progress(test, given, n):
    """How far a sitting is. "missing": songs that still have to be fetched."""
    songs = in_sitting(test, given, n)
    left = [k for k in songs if k not in given]
    missing = [k for k in left if not ready(k)]
    here = [k for k in left if k not in missing]
    return {"n": n, "total": len(songs), "answered": len(songs) - len(left), "next": here[0] if here else None, "missing": missing, "finished": not left}


# ------------------------------------------------------------------------------------------------ counting
def tally(test, given, sittings):
    """{side: {seed: (kept, asked)}} over the first sittings."""
    out = {}
    for side in SIDES:
        out[side] = {}
        for seed, at in test["plan"]["sitting"].items():
            if at <= sittings:
                got = [given[k] for k in usable(test, given, side, seed) if k in given]
                out[side][seed] = (sum(1 for a in got if a["keep"]), len(got))
    return out


def share(rows):
    asked_for = sum(n for _k, n in rows.values())
    return sum(k for k, _n in rows.values()) / asked_for if asked_for else 0.0


def behind(t):
    """(how far Sonomill is ahead of YouTube, the same as far down as 90% sure goes), as shares, worked out over the seeds."""
    d = [t["sonomill"][s][0] / t["sonomill"][s][1] - t["youtube"][s][0] / t["youtube"][s][1]
         for s in t["youtube"] if t["youtube"][s][1] and t["sonomill"][s][1]]
    if len(d) < 6:
        return (sum(d) / len(d) if d else 0.0), -1.0
    m = sum(d) / len(d)
    sd = math.sqrt(sum((x - m) ** 2 for x in d) / (len(d) - 1))
    return m, m - T90.get(len(d) - 1, 1.333) * sd / math.sqrt(len(d))


def decide(t, sittings):
    """"go", "stop" or "between" after the third sitting; "stop" or "" (carry on) before it."""
    you, sono = share(t["youtube"]), share(t["sonomill"])
    if sittings < SITTINGS:
        n = SEEDS / SITTINGS * PER_SEED
        return "stop" if sittings == 1 and (round((you - sono) * n, 6) >= FIRST_BEHIND or round(sono * n, 6) <= FIRST_LOW) else ""
    ahead, low = behind(t)
    if round(ahead, 6) <= -MARGIN or sono < STOP_SHARE:
        return "stop"
    return "go" if sono >= GO_SHARE and low > -MARGIN else "between"


def outcome(test, given):
    """(the sitting that is on or was last, what the limits say so far: "", "go", "stop" or "between")."""
    n = max(1, test.get("open") or 1)
    if not progress(test, given, n)["finished"]:
        return n, ""
    return n, decide(tally(test, given, n), n)


# ------------------------------------------------------------------------------------------------ what the page gets
def view():
    """Everything the page may know. While the test runs that is no name, no side and no count of what was kept."""
    test, j = read("test.json"), job()
    if not test:
        return {"phase": "none", "job": j, "before": _before()}
    out = {"phase": "seeds", "who": test["who"], "round": test["round"], "job": j}
    if not test.get("plan"):
        if test["seeds"]:
            saved = {f.stem for f in (folder() / "mixes").glob("*.json")}
            out.update(phase="save", seeds=[{"id": s["id"], "name": s["name"], "state": s.get("state") or ("saved" if s["id"] in saved else "")}
                                            for s in asked(test)],
                       aside=[{"name": s["name"], "why": s["out"]} for s in test["seeds"] if s.get("out") and s.get("told")])
        return out
    given = answers()
    n, said = outcome(test, given)
    if not test.get("open"):
        return dict(out, phase="fetch", sitting=1)
    if said:
        return dict(out, phase="done", result=result(test, given, n, said))
    p = progress(test, given, n)
    if p["finished"]:
        return dict(out, phase="break", sitting=n)
    return dict(out, phase="sitting", sitting=n, total=p["total"], answered=p["answered"], song=p["next"], waiting=len(p["missing"]),
                back=any(_sitting(test, k) == n for k in given), listen_s=LISTEN_S)


def _sitting(test, key):
    """The first sitting a song can turn up in."""
    p = test["plan"]
    return min((at for seed, at in p["sitting"].items() if any(key in p["queues"][side][seed] for side in SIDES)), default=0)


def answer(test, key, keep, known, heard):
    given = answers()
    if key not in in_sitting(test, given, max(1, test.get("open") or 1)):
        raise ValueError("That song isn't waiting for an answer.")
    _note({"song": key, "keep": bool(keep), "known": bool(known), "heard_s": round(max(0.0, min(float(heard or 0), 3600.0)), 1)})


def take_back(test):
    """Ask the last song again."""
    given, n = answers(), max(1, test.get("open") or 1)
    mine = [k for k in given if _sitting(test, k) == n]
    if not mine or outcome(test, given)[1]:
        raise ValueError("There is no answer to take back.")
    _note({"undo": mine[-1]})


def _pct(x):
    return round(100 * x)


def result(test, given, n, said):
    """The whole answer, sides and names included: only for a test that is over."""
    t, plan = tally(test, given, n), test["plan"]
    ahead, low = behind(t)
    rows = []
    for side in SIDES:
        for seed, at in plan["sitting"].items():
            for k in usable(test, given, side, seed) if at <= n else ():
                if k in given:
                    s = plan["songs"][k]
                    rows.append({"side": side, "seed": seed, "song": k, "vid": s["vid"], "name": _name(s), "keep": given[k]["keep"], "views": s.get("views"), "date": s.get("date")})
    both = {r["song"] for r in rows if r["side"] == "youtube"} & {r["song"] for r in rows if r["side"] == "sonomill"}
    if said == "between" and test["round"] > 1:
        said = "stop"
    return {"verdict": said, "again": said == "between", "sittings": n,
            "sides": {side: {"kept": sum(k for k, _n in t[side].values()), "of": sum(c for _k, c in t[side].values()), "percent": _pct(share(t[side])),
                             **_typical([r for r in rows if r["side"] == side])} for side in SIDES},
            "ahead": _pct(ahead), "at_least": _pct(low) if n == SITTINGS else None, "both": len(both),
            "known": sum(1 for a in given.values() if a.get("known")), "failed": sum(1 for s in plan["songs"].values() if s.get("failed")),
            "sound": plan.get("sound"), "order": plan.get("rank"), "made": plan["at"], "songs": rows}


def _name(s):
    return "%s - %s" % (s["artist"], s["title"]) if s.get("artist") else s["title"]


def _typical(rows):
    mid = lambda v: sorted(v)[len(v) // 2] if v else None
    return {"views": mid([r["views"] for r in rows if r["views"]]), "year": mid([int(r["date"][:4]) for r in rows if r.get("date")])}


def _before():
    """The last finished test, for the page that offers a new one."""
    done = sorted((folder() / "past").glob("*/result.json"))
    try:
        r = json.loads(done[-1].read_text(encoding="utf-8"))
        return {"verdict": r["verdict"], "again": r["again"], "sides": r["sides"], "when": done[-1].parent.name[:10]}
    except (IndexError, OSError, ValueError, KeyError):
        return None


# ------------------------------------------------------------------------------------------------ the end
def report(test, r):
    """result.md: the numbers in words, for people."""
    head = {"go": "Go: build the station.", "stop": "Stop: no player.", "between": "In between: improve the picks, then repeat once with new songs."}[r["verdict"]]
    you, sono = r["sides"]["youtube"], r["sides"]["sonomill"]
    L = ["# Listening test, %s" % time.strftime("%Y-%m-%d"), "", head, "", "| | Kept | Share | Typical year | Typical views |", "|---|---|---|---|---|"]
    for name, s in (("YouTube, your own Mixes", you), ("Sonomill", sono)):
        L.append("| %s | %d of %d | %d%% | %s | %s |" % (name, s["kept"], s["of"], s["percent"], s["year"] or "-", format(s["views"], ",") if s["views"] else "-"))
    L += ["", "%d sitting%s. Sonomill is %+d points from YouTube%s." % (r["sittings"], "" if r["sittings"] == 1 else "s", r["ahead"],
          "" if r["at_least"] is None else ", and 90%% sure to be no lower than %+d" % r["at_least"]),
          "%d songs were on both sides, %d were known already and swapped, %d couldn't be fetched." % (r["both"], r["known"], r["failed"]),
          "Order: %s. Sound check: %s" % (r["order"], r["sound"] or "not used"), "", "| Side | Kept | Song |", "|---|---|---|"]
    for x in sorted(r["songs"], key=lambda x: (x["side"], not x["keep"])):
        L.append("| %s | %s | %s |" % ("YouTube" if x["side"] == "youtube" else "Sonomill", "yes" if x["keep"] else "no", x["name"].replace("|", "/")))
    return "\n".join(L) + "\n"


def clear_songs():
    """Delete the fetched songs. The folder is this test's own."""
    shutil.rmtree(songs_folder(), ignore_errors=True)


def settle():
    """When the test is over: write the result beside it and delete its songs. Safe to call again."""
    test = read("test.json")
    if not test or not test.get("plan") or not test.get("open"):
        return
    given = answers()
    n, said = outcome(test, given)
    if said and not (folder() / "result.json").exists():
        r = result(test, given, n, said)
        (folder() / "result.md").write_text(report(test, r), encoding="utf-8")
        write("result.json", r)
    if said:
        clear_songs()


def end():
    """Put the test away, finished or not: its songs go, the songs that were heard are remembered, its files move to past\\."""
    settle()
    test = read("test.json") or {}
    given = answers()
    if test.get("plan"):
        used = read("used.json", [])
        used += [[s["vid"], s["artist"], s["title"]] for k, s in test["plan"]["songs"].items() if k in given]
        write("used.json", used)
    clear_songs()
    to = folder() / "past" / time.strftime("%Y-%m-%d-%H%M%S")
    to.mkdir(parents=True, exist_ok=True)
    for name in ("answers.jsonl", "job.json", "result.json", "result.md", "mixes", "test.json"):      # test.json last: until then it can be ended again
        if (folder() / name).exists():
            replace_retry(folder() / name, to / name)


def new_key():
    return secrets.token_hex(8)
