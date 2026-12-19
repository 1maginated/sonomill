r"""brainreg.py - the brain's playlist registry (brain stage 3, phase 2, 31 Oct 2026).  Plan: BRAIN_CURATOR_PLAN.md.

The registry is digest\brain-playlists.json.  It remembers, per list, what the brain proposed (key = the recipe: "artist:Odetari", "late",
"sound:C6" ...), whether you KEPT it, its name (a name you typed is locked), the songs it had, how many days it has been shown and how
the songs did afterwards.  It also holds the Freeze switch, the "dropped" cooldown (14 days) and the "resting" list (experiments rest 4 days
after 3 days on the slate, so the assortment changes).

Used by
  curator.py            reads pins, drops, rests and the Freeze switch; writes the registry after each build (after_build)
  dashboard\panels\brain_slate.py   its Keep / Drop / Rename / Freeze / Rebuild actions call act() (keep, unkeep, drop, undrop, rename, freeze, rebuild)

SAFETY: this module touches only digest\brain-playlists.json (atomic replace) and starts curator.py for "rebuild".  It writes nothing to
Navidrome and has no login.  Nothing takes a path or a command from a request: a key must already exist in the registry, a name is
checked, and "rebuild" always runs the same fixed command.  Playlists named FULL PLAYLIST V2 can never be created or renamed to.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
import users as _users   # multi-user slice 3: per-user registry; the owner's path is unchanged (users.state_dir)
PATH = _users.state_dir() / "brain-playlists.json"
CURATOR = "sonomill.discovery.curator"   # 19 Dec 2026: curator.py moved; run as a module from the app folder
REBUILD_LOG = _users.state_dir() / "curator-rebuild.log"
PY = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Python313", "python.exe")   # falls back to sys.executable
NOWIN, DETACHED = (0x08000000, 0x00000008) if os.name == "nt" else (0, 0)
DAY = 86400.0
DROP_DAYS = 14                  # a dropped concept is not proposed again for this long
REST_DAYS = 4                   # an experiment that has been on the slate EXPERIMENT_DAYS days rests this long
EXPERIMENT_DAYS = 3
UNSEEN_KEEP_DAYS = 14           # an unkept list not proposed for this long is forgotten
OUTCOME_MIN_AGE = 6 * 3600      # a slate is judged once it is this old
OUTCOME_WINDOW = 48 * 3600
PROTECTED = {"full playlist v2", _sp.MAIN_NAME.lower()}
BAD_CHARS = set('[]\\/:*?<>|"')
_lock = threading.Lock()
NDB = str(_sp.NDB)
CAP = int(_users.get(_users.current())["budgets"].get("playlist_cap") or 30)                                                      # most playlists you want to see at once (31 Oct 2026)
ADOPTED = ["Focus", "Hype Mode", "Wind Down", "Rediscover"]    # approved 31 Oct 2026: the brain refreshes these by id at go-live (phase 4)


def live_names():
    """Names of the playlists Navidrome holds now (read-only copy of the question; [] when the database cannot be read)."""
    try:
        import ndread   # 26 Nov 2026 (OPS-08): a fresh snapshot, not a direct read of the live file (which can miss the WAL)
        con = ndread.connect(max_age=0, row_factory=None)
        try:
            # multi-user slice 6: only this run's user's lists count against their cap
            return [r[0] for r in con.execute("select name from playlist where owner_id = ?", (ndread.user_id(None, con),))]
        finally:
            con.close()
    except Exception:
        return []


def slots(reg=None):
    """How many playlists the brain may propose under the cap: cap minus the lists that stay as fixed rules or hand-made lists, minus the
    adopted ones. The three [Brain] lists count as brain slots (they are renamed and adopted at go-live)."""
    names = live_names()
    mine = {o.get("name") for o in ((reg or load()).get("owned") or {}).values()}
    fixed = [n for n in names if not n.startswith("[Brain] ") and n not in ADOPTED and n not in mine]
    n_fixed = len(fixed) if names else 20
    return {"cap": CAP, "live": len(names), "fixed": n_fixed, "adopted": len(ADOPTED), "brain_slots": max(0, CAP - n_fixed - len(ADOPTED))}


def _default():
    return {"version": 1, "freeze": False, "lists": {}, "dropped": {}, "rest": {}, "rebuild": {}, "updated": 0}


def load():
    """The registry (a fresh empty one when missing; a damaged file is set aside as .bad and an empty one is used)."""
    try:
        reg = json.loads(PATH.read_text(encoding="utf-8"))
        if not isinstance(reg, dict) or not isinstance(reg.get("lists"), dict):
            raise ValueError("not a registry")
    except FileNotFoundError:
        return _default()
    except (ValueError, OSError):
        try:
            os.replace(PATH, PATH.with_name(PATH.name + ".bad"))
        except OSError:
            pass
        return _default()
    base = _default()
    for k, v in base.items():
        reg.setdefault(k, v)
    return reg


def save(reg):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    reg["updated"] = int(time.time())
    tmp = PATH.with_name(PATH.name + ".tmp")
    tmp.write_text(json.dumps(reg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for _ in range(5):
        try:
            os.replace(tmp, PATH)
            return
        except OSError:
            time.sleep(0.2)
    raise OSError("could not replace %s" % PATH)


def _date(ts):
    return time.strftime("%d %b", time.localtime(ts))


def name_error(name, reg, key=""):
    """Why a typed name is not allowed ('' when fine)."""
    low = name.lower()
    if not 3 <= len(name) <= 34:
        return "A name needs 3 to 34 characters."
    if any(ch in BAD_CHARS for ch in name) or any(ord(ch) < 32 for ch in name):
        return "A name cannot contain [ ] \\ / : * ? < > | or a quote."
    if low in PROTECTED or low.startswith(("daily -", "daily-", "[brain]")):
        return "That name is reserved (%s, Daily mixes and [Brain] lists are not the brain's to name)." % _sp.MAIN_NAME
    for k, e in reg["lists"].items():
        if k != key and (e.get("name") or "").lower() == low and e.get("status") != "dropped":
            return "Another list already has that name."
    return ""


# ----------------------------------------------------------------------------------------------- what the curator asks
def blocked(reg, now):
    """{concept key: why} for concepts that must not be proposed today (dropped or resting, and not kept)."""
    out = {}
    for k, until in reg.get("dropped", {}).items():
        if until > now and not (reg["lists"].get(k) or {}).get("pinned"):
            out[k] = "you dropped it (back after %s)" % _date(until)
    for k, until in reg.get("rest", {}).items():
        if until > now and k not in out and not (reg["lists"].get(k) or {}).get("pinned"):
            out[k] = "resting after %d days on the slate (back after %s)" % (EXPERIMENT_DAYS, _date(until))
    return out


def pinned_entries(reg):
    return [e for e in reg["lists"].values() if e.get("pinned") and e.get("status") != "dropped"]


def type_bonus(reg, now):
    """Score multiplier per kind of list from how its songs were played after it was proposed (about +-15%, needs 3 checks per kind).
    The signal is approximate: Navidrome does not log which playlist a song was played from, only that it was played."""
    pulls = {}
    for e in reg["lists"].values():
        for o in e.get("outcomes", []):
            if o.get("pull") is not None and now - o.get("at", 0) <= 14 * DAY:
                pulls.setdefault(e.get("type"), []).append(o["pull"])
    out = {}
    for t, v in pulls.items():
        if len(v) >= 3:
            m = sum(v) / len(v)
            out[t] = round(1 + 0.15 * max(-1.0, min(1.0, math.log2(max(m, 0.05)))), 3)
    return out


# ----------------------------------------------------------------------------------------------- after each build
def evaluate_outcomes(reg, now, events, lib_size):
    """Judge each list last shown at least 6 h ago: of the starts in the next 48 h, how many were its songs (pull = share vs the share a
    random song set of that size would get), and how often they were finished versus the library average."""
    done = 0
    ev = [e for e in events if e.get("outcome") in ("completed", "skipped")]
    for e in reg["lists"].values():
        t0 = e.get("last_seen")
        songs = set(e.get("songs") or [])
        if not t0 or not songs or e.get("outcome_for") == t0 or now - t0 < OUTCOME_MIN_AGE:
            continue
        t1 = min(now, t0 + OUTCOME_WINDOW)
        win = [x for x in ev if t0 <= x["t"] <= t1]
        mine = [x for x in win if x["id"] in songs]
        c = sum(1 for x in mine if x["outcome"] == "completed")
        k = len(mine) - c
        bc = sum(1 for x in win if x["outcome"] == "completed")
        rec = {"day": time.strftime("%Y-%m-%d", time.localtime(t0)), "at": t0, "plays": c, "skips": k, "starts_in_window": len(win)}
        if len(win) >= 10:
            rec["finish"] = round(c / (c + k), 3) if mine else None
            rec["baseline"] = round(bc / len(win), 3)
            rec["pull"] = round((len(mine) / len(win)) / (len(songs) / max(lib_size, 1)), 2)
        else:
            rec["pull"] = rec["finish"] = rec["baseline"] = None          # too little listening in the window to say anything
        e.setdefault("outcomes", []).append(rec)
        e["outcomes"] = e["outcomes"][-30:]
        e["outcome_for"] = t0
        done += 1
    return done


def record(reg, doc, now):
    """Fold a finished build into the registry: new and seen lists, days seen, rests, forgetting old unkept lists."""
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    shown = set()
    for c in doc["slate"]:
        k = c["key"]
        shown.add(k)
        e = reg["lists"].setdefault(k, {"key": k, "first_seen": now, "days_seen": 0, "outcomes": [], "pinned": False})
        if e.get("last_day") != today:
            e["days_seen"] = e.get("days_seen", 0) + 1
            e["last_day"] = today
        e.update(type=c["type"], slot=c["slot"], last_seen=now, status="active", stale=bool(c.get("stale")),
                 songs=[s["id"] for s in c["song_rows"]], facts=c.get("facts") or {})
        if not (e.get("name_locked") or e.get("pinned")) or not e.get("name"):
            e["name"] = c["name"]
        if not e.get("pinned") or not e.get("last_reason"):
            e["last_reason"] = c.get("blurb") or c["reason"]
        if (c["slot"] == "experiment" and not e.get("pinned") and e["days_seen"] >= EXPERIMENT_DAYS):
            reg["rest"][k] = now + REST_DAYS * DAY
            e["days_seen"] = 0
    for k in list(reg["lists"]):
        e = reg["lists"][k]
        if not e.get("pinned") and k not in shown and now - e.get("last_seen", 0) > UNSEEN_KEEP_DAYS * DAY:
            del reg["lists"][k]
    for table in ("dropped", "rest"):
        reg[table] = {k: v for k, v in reg[table].items() if v > now}
    return reg


def after_build(doc, now, events, lib_size):
    """Called by curator.py after it saved the slate. Re-reads the registry first so a click made during the build is not lost."""
    with _lock:
        reg = load()
        n = evaluate_outcomes(reg, now, events, lib_size)
        record(reg, doc, now)
        save(reg)
    return ["registry updated: %d lists known, %d kept, %d outcome checks added" % (
        len(reg["lists"]), len(pinned_entries(reg)), n)]


# ----------------------------------------------------------------------------------------------- what the dashboard asks
def _ok(msg):
    return 200, {"ok": True, "message": msg}


def _no(code, msg):
    return code, {"ok": False, "error": msg, "message": msg}


def act(action, body):
    """One dashboard click. Returns (http code, {"ok", "message"|"error"})."""
    key = str(body.get("key") or "")[:160]
    now = time.time()
    with _lock:
        reg = load()
        L = reg["lists"]
        if action == "freeze":
            v = body.get("value")
            if not isinstance(v, bool):
                return _no(400, "send value true or false")
            reg["freeze"] = v
            save(reg)
            return _ok("Brain frozen: the nightly slate and this registry stop changing until you unfreeze it." if v else "Brain unfrozen: the next build updates the slate again.")
        if action == "rebuild":
            if reg["freeze"]:
                return _no(409, "The brain is frozen. Unfreeze it first.")
            st = reg.get("rebuild") or {}
            if now - st.get("started", 0) < 300:
                return _no(409, "A rebuild started %d s ago and may still be running." % (now - st.get("started", 0)))
            try:
                log = open(REBUILD_LOG, "w", encoding="utf-8")
                subprocess.Popen([PY if os.path.exists(PY) else sys.executable, "-m", CURATOR], cwd=str(HERE), stdout=log, stderr=subprocess.STDOUT,
                                 creationflags=NOWIN | DETACHED)
            except OSError as e:
                return _no(500, "Could not start the rebuild: %s" % type(e).__name__)
            reg["rebuild"] = {"started": now}
            save(reg)
            return _ok("Rebuild started. It takes about 30 to 150 seconds (model naming can wait on the cloud); the panel updates when it finishes.")
        if action not in ("keep", "unkeep", "drop", "undrop", "rename"):
            return _no(404, "unknown action")
        e = L.get(key)
        if e is None:
            return _no(404, "That list is not in the registry. Rebuild the slate and try again.")
        label = e.get("name") or key
        if action == "keep":
            e["pinned"], e["pinned_at"], e["status"] = True, now, "active"
            reg["dropped"].pop(key, None)
            reg["rest"].pop(key, None)
            save(reg)
            return _ok("Kept \"%s\": from the next build it is rebuilt with the same meaning and the same name, with fresh songs." % label)
        if action == "unkeep":
            e["pinned"] = False
            save(reg)
            return _ok("\"%s\" is no longer kept; it can rest or be replaced like any other list." % label)
        if action == "drop":
            e["pinned"], e["status"] = False, "dropped"
            reg["dropped"][key] = now + DROP_DAYS * DAY
            save(reg)
            return _ok("Dropped \"%s\": it will not be proposed for %d days (from the next build)." % (label, DROP_DAYS))
        if action == "undrop":
            reg["dropped"].pop(key, None)
            e["status"] = "active"
            save(reg)
            return _ok("\"%s\" may be proposed again." % label)
        name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()
        if not name:
            e["name_locked"] = False
            save(reg)
            return _ok("\"%s\" goes back to being named by the brain at the next build." % label)
        why = name_error(name, reg, key)
        if why:
            return _no(400, why)
        e["name"], e["name_locked"] = name, True
        save(reg)
        return _ok("Renamed to \"%s\". The name sticks, also when the brain rebuilds the list." % name)
