#!/usr/bin/env python3
r"""automations.py - "when this happens, do that" rules an admin makes in Settings > Schedule (roadmap 41f, 22 Dec 2026).

A rule has one "when" and one or more "then":

  when  songs     new songs arrived in the admin's library. Narrow it by artist, title or album words, genre, or
                  "whole albums only" (the song's album has ALBUM_MIN songs or more)
        job       a job ended (runs.jsonl, so both the built-in scheduler's jobs and Windows scheduled tasks): any job or one, and
                  whether it failed, finished or either. "Failed" fires on the first failure after a good run, not on each retry
  then  playlist  add the new songs to a playlist in Navidrome by name, made if it isn't there. Songs are only ever added. A
                  smart playlist, or one that a list file fills, is refused
        tag       give the new songs one of the admin's activity tags (activity_tags.tag_songs: the same writer, rules for songs
                  Sonomill didn't add, and way back as the nightly tag job). "Take the tag off" on the page undoes the last time
        alert     a message to the phone alerts and webhook set in Settings > Services and keys. It names the songs or the job
        job       start the library sync or the backup (scheduler.RUN_NOW), where the built-in scheduler runs the jobs. A rule starts
                  a job at most once an hour, so two rules can't chase each other

Rules are kept in config.json "automations": {"rules": [...]}. The dashboard checks every CHECK_S seconds (start()), so no scheduled task
is needed on any kind of install; with no rule switched on it does nothing at all. The first check after switching the first
rule on only notes the songs already there, so a rule never fires for old songs.

State: digest\automations-state.json: the songs and job runs already seen, what is still to do (an action that failed is tried again
for a day) and the last LOG_KEEP results, which the page shows. Discovery's trial songs count once they are kept.

  python -m sonomill.ops.automations show     the rules and what they did lately
  python -m sonomill.ops.automations run      one check now
"""
import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths
import json
import re
import secrets
import sys
import threading
import time
from pathlib import Path
from sonomill.core.durable import replace_retry  # noqa: E402

CONFIG = Path(str(sonopaths.CONFIG_FILE))
STATE = Path(str(sonopaths.DIGEST)) / "automations-state.json"
CHECK_S = 300
MAX_RULES, MAX_THEN = 30, 4
ALBUM_MIN = 4
GENRE_WAIT_S = 3 * 86400          # genre rules look at a new song again for this long: its real genres are often written later
RETRY_S = 86400                   # an action that failed is tried again for this long
JOB_GAP_S = 3600
PLAYLIST_MAX = 500                # songs one check adds to a playlist
LOG_KEEP = 40
TODO_MAX = 200                    # alerts and job starts that wait to be tried again
TRIAL = "Discovery Trial/"
WHENS, THENS, OUTCOMES = ("songs", "job"), ("playlist", "tag", "alert", "job"), ("failed", "finished", "any")
WORDS = ("artist", "title", "album", "genre")


# ------------------------------------------------------------------------------------------------ rules
class Unreadable(RuntimeError):
    """config.json is there but can't be read right now, which is not the same as having no rules."""


def _config(strict=False):
    try:
        from sonomill.core.config_lock import read_text_retry
        d = json.loads(read_text_retry(CONFIG) or "{}")
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        if strict:
            raise Unreadable("config.json can't be read: %s" % type(e).__name__) from e
        return {}


def rules(cfg=None):
    """The saved rules that are still valid."""
    block = (_config() if cfg is None else cfg).get("automations")
    out = []
    for r in (block.get("rules") if isinstance(block, dict) else None) or []:
        clean, errors = check(r)
        if not errors:
            out.append(clean)
    return out


def startable():
    try:
        from sonomill.ops import scheduler
        return tuple(scheduler.RUN_NOW)
    except Exception:
        return ()


def job_of(name):
    """The job a name in the run log stands for: the scheduler notes its jobs as "scheduler backup"."""
    return re.sub(r"^scheduler ", "", str(name or ""))


def _text(v, most):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(v or "")).strip()[:most]


def check(rule):
    """-> (the rule with only known, cleaned fields, [what is wrong, as sentences])."""
    errors = []
    if not isinstance(rule, dict):
        return {}, ["That isn't a rule."]
    out = {"id": rule.get("id") if re.fullmatch(r"[a-f0-9]{8}", str(rule.get("id") or "")) else secrets.token_hex(4),
           "on": rule.get("on") is not False}
    w = rule.get("when") if isinstance(rule.get("when"), dict) else {}
    kind = w.get("type")
    when = {"type": kind}
    if kind == "songs":
        for k in WORDS:
            if _text(w.get(k), 80):
                when[k] = _text(w.get(k), 80)
        if w.get("albums") is True:
            when["albums"] = True
    elif kind == "job":
        when["job"] = job_of(_text(w.get("job"), 90))
        when["outcome"] = w.get("outcome") if w.get("outcome") in OUTCOMES else "failed"
        if not when["job"] and when["outcome"] != "failed":
            errors.append("Pick one job to wait for: some jobs finish every few minutes.")
    else:
        errors.append("Pick what the rule waits for.")
    out["when"] = when
    then, seen = [], set()
    for a in (rule.get("then") if isinstance(rule.get("then"), list) else [])[:MAX_THEN]:
        t = a.get("type") if isinstance(a, dict) else None
        if t not in THENS or t in seen:
            continue
        seen.add(t)
        if t == "playlist":
            name = _text(a.get("name"), 100)
            if kind == "job":
                errors.append("Only new songs can go into a playlist.")
            elif not name:
                errors.append("Give the playlist a name.")
            then.append({"type": t, "name": name})
        elif t == "tag":
            name = _text(a.get("name"), 40)
            if kind == "job":
                errors.append("Only new songs can get a tag.")
            elif not name:
                errors.append("Pick an activity tag.")
            then.append({"type": t, "name": name})
        elif t == "job":
            if a.get("job") not in startable():
                errors.append("Only the library sync and the backup can be started by a rule.")
            elif kind == "job" and when.get("job") in ("", a["job"]):
                errors.append("That job would start itself again each time it ends. Pick another job to wait for.")
            then.append({"type": t, "job": a.get("job")})
        else:
            then.append({"type": t})
    if not then:
        errors.append("Pick what the rule does.")
    out["then"] = then
    return out, errors


def tags():
    """The activity tags a rule can give, from Library > Activity tags."""
    from sonomill.tags import activity_tags
    return activity_tags.tag_names(_config())


def tag_gone(rule):
    """What is wrong with a rule's tag, or "" when it is there (or the rule gives none)."""
    name = next((a["name"] for a in rule["then"] if a["type"] == "tag"), None)
    if name is None or name.casefold() in {t.casefold() for t in tags()}:
        return ""
    if name.casefold() == "gym":
        return "Give the Gym tag a playlist or example songs first (Library > Activity tags)."
    return "There is no activity tag “%s”. Make it first (Library > Activity tags)." % name


def save(rule=None, remove=None, path=None, change=False):
    """Add or change one rule (by its id), or remove one. -> (rule or None, [errors]); nothing is written when there are any.
    change: only a rule that is still there, so a form left open can't bring back one that was removed meanwhile."""
    clean = None
    if rule is not None:
        clean, errors = check(rule)
        if errors:
            return None, errors
    from sonomill.core.config_lock import lock_config, read_text_retry
    p = Path(path or CONFIG)
    with lock_config(p):
        try:
            cfg = json.loads(read_text_retry(p) or "{}")
        except FileNotFoundError:
            cfg = {}
        block = cfg.get("automations") if isinstance(cfg.get("automations"), dict) else {}
        rows = [r for r in block.get("rules") or [] if isinstance(r, dict)]
        if remove is not None:
            if not any(r.get("id") == remove for r in rows):
                return None, ["That rule isn't there any more."]
            rows = [r for r in rows if r.get("id") != remove]
        if clean is not None:
            at = next((i for i, r in enumerate(rows) if r.get("id") == clean["id"]), None)
            if at is None and change:
                return None, ["That rule was removed meanwhile. Press New rule to make it again."]
            if at is None and len(rows) >= MAX_RULES:
                return None, ["There can be %d rules at most." % MAX_RULES]
            rows = rows + [clean] if at is None else rows[:at] + [clean] + rows[at + 1:]
        block["rules"] = rows
        cfg["automations"] = block
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(str(tmp), str(p))
    return clean, []


def job_title(name):
    """A job's name as Settings > Schedule shows it."""
    name = job_of(name)
    try:
        from sonomill.settings import schedule
        for j, _d in schedule.merged():
            if j.get("name") == name:
                return j.get("title") or name
    except Exception:
        pass
    return name


def describe(rule):
    """One sentence for a rule."""
    w = rule["when"]
    if w["type"] == "songs":
        bits = ["%s has “%s”" % (k, w[k]) for k in ("artist", "title", "album") if w.get(k)]
        if w.get("genre"):
            bits.append("genre is %s" % w["genre"])
        head = "When %s arrive%s" % ("new albums" if w.get("albums") else "new songs", " and " + ", ".join(bits) if bits else "")
    else:
        head = "When %s %s" % (job_title(w["job"]) if w.get("job") else "any job",
                               {"failed": "fails", "finished": "finishes", "any": "ends"}[w["outcome"]])
    does = {"playlist": lambda a: "add them to “%s”" % a["name"], "tag": lambda a: "tag them “%s”" % a["name"], "alert": lambda a: "send a phone alert",
            "job": lambda a: "start %s" % job_title(a["job"])}
    return "%s, %s." % (head, " and ".join(does[a["type"]](a) for a in rule["then"]))


# ------------------------------------------------------------------------------------------------ what happened
def _state():
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(st):
    from sonomill.core import durable
    durable.atomic_write_json(str(STATE), st)


def nothing_yet():
    """True when Navidrome holds no song at all, also none it misses. A drive that is off leaves every song in there as missing, so an
    empty library_songs() alone can't tell a new library from one that is away."""
    from sonomill.core import ndread
    con = ndread.connect(row_factory=None)
    try:
        return con.execute("select 1 from media_file limit 1").fetchone() is None
    finally:
        con.close()


def library_songs():
    """{song key: {id, title, artist, album, albumartist, genres}} of the owner's own library, without Discovery's trial songs."""
    from sonomill.core import ndread
    from sonomill.mixes import playlistbox
    from sonomill.core import songkey
    from sonomill.core import users
    con = ndread.connect(row_factory=None)
    try:
        lib, args = ndread.lib_sql("", users.OWNER_UID, con, own_only=True)
        rows = con.execute("select id, path, title, artist, album, album_artist, tags, genre from media_file where missing = 0 and" + lib,
                           args).fetchall()
    finally:
        con.close()
    out = {}
    for sid, path, title, artist, album, aa, tags, genre in rows:
        if TRIAL in str(path).replace("\\", "/"):
            continue
        out[songkey.of(path)] = {"id": sid, "title": title or "", "artist": artist or "", "album": album or "",
                                 "albumartist": aa or "", "genres": playlistbox.genres_of(tags, genre)}
    return out


def matches(when, song, album_sizes):
    """Does one new song fit a "songs" rule?"""
    from sonomill.mixes import playlistbox
    norm = playlistbox.norm
    for k in ("artist", "title", "album"):
        if when.get(k):
            text = " ".join((song["artist"], song["albumartist"])) if k == "artist" else song[k]
            if not norm(when[k]) or norm(when[k]) not in norm(text):
                return False
    if when.get("genre") and norm(when["genre"]) not in {norm(g) for g in song["genres"]}:
        return False
    return not when.get("albums") or album_sizes.get(_album(song), 0) >= ALBUM_MIN


def _album(song):
    return (song["album"].strip().lower(), (song["albumartist"] or song["artist"]).strip().lower()) if song["album"].strip() else None


def _words(song):
    return [song[k] for k in ("artist", "title", "album", "albumartist")]


def new_songs(st, songs, now):
    """-> (new keys, keys of lately arrived songs to look at again). Updates what the state has seen.

    A YouTube song usually arrives with the genre "Music" and gets its real ones that night, and its artist, title or album can be put
    right later too. So every new song is kept in "waiting" for GENRE_WAIT_S as {since, genres, words, done: the rules that took it},
    and is looked at again when one of these changes, or when another song of its album arrives."""
    if not isinstance(st.get("songs"), list):                 # the first check: what is here already isn't new
        st["songs"], st["waiting"] = sorted(songs), {}
        return [], []
    seen, waiting, changed = set(st["songs"]), {}, []
    for k, w in (st.get("waiting") or {}).items():
        w = w if isinstance(w, dict) else {"since": w, "genres": [], "done": []}      # 41f step 1 kept only the time
        if k not in songs or now - float(w["since"]) >= GENRE_WAIT_S:
            continue
        if songs[k]["genres"] != w["genres"] or _words(songs[k]) != w.get("words", _words(songs[k])):
            changed.append(k)
        waiting[k] = dict(w, genres=songs[k]["genres"], words=_words(songs[k]))
    fresh = [k for k in songs if k not in seen]
    grown = {_album(songs[k]) for k in fresh + changed} - {None}
    changed += [k for k in waiting if k not in changed and _album(songs[k]) in grown]
    waiting.update({k: {"since": now, "genres": songs[k]["genres"], "words": _words(songs[k]), "done": []} for k in fresh})
    st["songs"], st["waiting"] = sorted(seen | set(fresh)), waiting
    return fresh, changed


def _from_now_on(st, on, fresh):
    """A rule switched on or made just now gets only what arrives from now on, not the songs still kept from the days before."""
    known = st.get("rules")
    if isinstance(known, list):
        late = [r["id"] for r in on if r["id"] not in known]
    else:                                                     # until 1 Jan 2027 only genre rules were noted under "done"
        late = [r["id"] for r in on if not r["when"].get("genre")]
    for k in set(st["waiting"]) - set(fresh):
        w = st["waiting"][k]
        w["done"] = w["done"] + [r for r in late if r not in w["done"]]
    st["rules"] = [r["id"] for r in on]


def _taken(st, rule, keys):
    """The keys a rule hasn't had yet, noted as had."""
    out = []
    for k in keys:
        w = st["waiting"].get(k)
        if w is None or rule in w["done"]:
            continue
        w["done"] = w["done"] + [rule]
        out.append(k)
    return out


def ended_jobs(st, last=None):
    """[(job, ok, note, was ok before)], each run that ended since the last check, oldest first. The first check only notes the last run
    of each job. last: {job: its end rows, oldest first, or only the last one}."""
    if last is None:
        from sonomill.ops import runlog
        last = runlog.ends()
    last = {n: [r] if isinstance(r, dict) else r for n, r in last.items()}
    seen, first = st.get("runs") or {}, not isinstance(st.get("runs"), dict)
    out = []
    for n, rows in last.items():
        t, ok = seen.get(n) or [None, True]
        at = next((i for i in range(len(rows) - 1, -1, -1) if rows[i].get("t") == t), None)
        for r in [] if first else rows[at + 1:] if at is not None else rows[-1:]:      # a run that isn't in the log any more: only the last
            out.append((n, r.get("ok") is True, _text(r.get("error"), 160), ok))
            ok = r.get("ok") is True
    st["runs"] = {n: [rows[-1].get("t"), rows[-1].get("ok") is True] for n, rows in last.items() if rows}
    return out


# ------------------------------------------------------------------------------------------------ doing it
class NotNow(RuntimeError):
    """An action that can't work until the admin changes something; the text says what."""


def add_to_playlist(name, ids, nd=None, api=None):
    """Add songs to the owner's playlist `name` (made if missing). -> how many were added."""
    from sonomill.core import users
    from sonomill.accounts import navidrome as nd_admin
    owner = users.nd_user_id(users.OWNER_UID)
    owner_name = users.nd_user_name(users.OWNER_UID)
    if nd is None:
        lg = nd_admin.admin_login()
        if not lg:
            raise NotNow("Sonomill has no Navidrome sign-in of its own yet (Settings > Get started)")
        from sonomill.discovery.recommend_apply import ND
        nd = ND(sonopaths.NAVIDROME_URL, *lg)
    mine = [p for p in nd.playlists() if p.get("name") == name and p.get("owner") == owner_name]
    api = api or nd_admin.connect()
    if mine:
        pid = mine[0]["id"]
        info = api.playlist(pid) or {}
        if info.get("rules"):
            raise NotNow("“%s” is a smart playlist, so songs can't be added to it" % name)
        if info.get("path") and info.get("sync"):
            raise NotNow("“%s” is filled from a list file, which would take the songs out again" % name)
        have = set(nd.songs(pid))
        add = [i for i in ids if i not in have]
        for k in range(0, len(add), 50):
            nd.call("updatePlaylist", playlistId=pid, songIdToAdd=add[k:k + 50])
        return len(add)
    r = nd.call("createPlaylist", name=name, songId=ids[:50])
    pid = ((r or {}).get("playlist") or {}).get("id")
    if not pid:
        raise RuntimeError("Navidrome did not return the new playlist")
    for k in range(50, len(ids), 50):
        nd.call("updatePlaylist", playlistId=pid, songIdToAdd=ids[k:k + 50])
    if api.playlist(pid).get("ownerId") != owner:
        api.set_owner(pid, owner, public=False)
    return len(ids)


def send_alert(text, level):
    from sonomill.ops import health_alerts
    t = health_alerts.targets()
    if not (t.get("ntfy") or t.get("webhook")):
        raise NotNow("no phone alert address is set (Settings > Notifications)")
    if not health_alerts.send(t, "Sonomill", text, level):
        raise RuntimeError("the alert didn't go through")


def builtin_scheduler():
    try:
        from sonomill.settings import schedule
        return schedule.scheduler_running()
    except Exception:
        return False


def switched_on(name):
    """Is this job on in Settings > Schedule? The scheduler only notes a request for one that is off, and nobody reads that."""
    from sonomill.settings import schedule
    return next((j.get("enabled", True) is not False for j, _d in schedule.merged() if j.get("name") == name), True)


def start_job(name):
    from sonomill.ops import scheduler
    if not builtin_scheduler():
        raise NotNow("Sonomill's own scheduler isn't running here, so a rule can't start jobs")
    if not switched_on(name):
        raise NotNow("%s is switched off (Settings > System > Schedule)" % job_title(name))
    scheduler.request_run(name)


def _songs_text(songs):
    names = ["%s - %s" % (s["artist"], s["title"]) if s["artist"] else s["title"] for s in songs[:5]]
    more = len(songs) - len(names)
    return "%d new song%s: %s%s" % (len(songs), "" if len(songs) == 1 else "s", ", ".join(names), " and %d more" % more if more else "")


def tag_songs(name, keys):
    from sonomill.tags import activity_tags
    try:
        got = activity_tags.tag_songs(name, keys, cfg=_config())
    except LookupError:
        raise NotNow(tag_gone({"then": [{"type": "tag", "name": name}]}) or "that tag isn't there") from None
    n, alone, failed = got["changed"], got["alone"], got.get("failed") or 0
    return "%d song%s tagged “%s”%s%s" % (n, "" if n == 1 else "s", name,
                                         ". %d left alone: Sonomill didn't add them (Library > Overview)" % alone if alone else "",
                                         ". %d couldn't be written; the nightly run tries again" % failed if failed else "")


def last_tagged(st, rule):
    """The newest result of a rule that gave a tag and hasn't been taken back, or None."""
    return next((r for r in st.get("log") or [] if isinstance(r, dict) and r.get("rule") == rule and r.get("tagged")), None)


def untag(rule, at=None):
    """Take the tag off the songs a rule tagged last, only where Sonomill wrote it. -> (how many files, the tag), or None.
    at: when the batch the admin said yes to was tagged; None is returned when the rule has tagged others since."""
    from sonomill.tags import activity_tags
    from sonomill.core.config_lock import lock_config
    with lock_config(STATE):
        st = _state()
        row = last_tagged(st, rule)
        if row is None or at is not None and row.get("at") != at:
            return None
        name, keys = row["tagged"]["tag"], row["tagged"]["keys"]
        n = activity_tags.tag_songs(name, keys, on=False, cfg=_config())["changed"]
        row.pop("tagged")
        _log(st, time.time(), rule, "“%s” taken off %d song%s again" % (name, n, "" if n == 1 else "s"), True)
        _write_state(st)
    return n, name


def _do(action, item, st, now):
    """Run one action. -> a sentence for the log."""
    if action["type"] == "tag":
        return tag_songs(action["name"], item.get("keys") or [])
    if action["type"] == "playlist":
        n = add_to_playlist(action["name"], item["ids"][:PLAYLIST_MAX])
        return "%d song%s added to “%s”" % (n, "" if n == 1 else "s", action["name"])
    if action["type"] == "alert":
        send_alert(item["text"], item.get("level") or "ok")
        return "Alert sent: %s" % item["text"]
    started = st.setdefault("started", {})
    if now - float(started.get(item["rule"]) or 0) < JOB_GAP_S:
        return "%s not started again: this rule started it less than an hour ago" % job_title(action["job"])
    start_job(action["job"])
    started[item["rule"]] = now
    return "%s asked to start" % job_title(action["job"])


def _log(st, now, rule, text, ok, **more):
    rows = st.get("log") if isinstance(st.get("log"), list) else []
    st["log"] = ([dict(more, at=int(now), rule=rule, text=text[:300], ok=ok)] + rows)[:LOG_KEEP]


def run(now=None, songs=None, last=None, do=None):
    """One check: what is new, which rules it fits, and what they do. -> how many actions worked."""
    now = float(now if now is not None else time.time())
    do = do or _do
    from sonomill.core.config_lock import lock_config
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with lock_config(STATE):
        st = _state()
        on = [r for r in rules(_config(strict=True)) if r["on"]]      # unreadable: this check is left out, and what was seen stays
        for kind, keys in (("songs", ("songs", "waiting", "rules")), ("job", ("runs",))):
            if not any(r["when"]["type"] == kind for r in on):
                for k in keys:                                # nobody waits for these now, so a later rule starts fresh
                    st.pop(k, None)
        todo = []
        if any(r["when"]["type"] == "songs" for r in on):
            read = songs is None
            songs = library_songs() if read else songs
            if read and not songs and not isinstance(st.get("songs"), list) and nothing_yet():
                st["songs"], st["waiting"] = [], {}           # a library before its first song: that song is new
            if songs:                                         # an empty answer is a library that isn't there, not a deleted one
                fresh, changed = new_songs(st, songs, now)
                _from_now_on(st, [r for r in on if r["when"]["type"] == "songs"], fresh)
                sizes = {}
                for s in songs.values():
                    sizes[_album(s)] = sizes.get(_album(s), 0) + 1
                for r in on:
                    if r["when"]["type"] != "songs":
                        continue
                    hit = _taken(st, r["id"], [k for k in fresh + changed if matches(r["when"], songs[k], sizes)])
                    if hit:
                        got = [songs[k] for k in hit]
                        item = {"rule": r["id"], "ids": [s["id"] for s in got], "keys": hit, "text": _songs_text(got), "level": "ok"}
                        todo += [dict(item, action=a, since=now) for a in r["then"]]
        if any(r["when"]["type"] == "job" for r in on):
            for name, ok, why, was_ok in ended_jobs(st, last):
                for r in on:
                    w = r["when"]
                    if w["type"] != "job" or w["job"] not in ("", job_of(name)) or w["outcome"] == ("failed" if ok else "finished"):
                        continue
                    if w["outcome"] == "failed" and not was_ok:
                        continue
                    how = " " + why if why.startswith("in the step ") else ": " + why if why else ""
                    text = "%s %s" % (job_title(name), "finished" if ok else "failed" + how)
                    todo += [{"rule": r["id"], "ids": [], "text": text, "level": "ok" if ok else "warn", "action": a, "since": now}
                             for a in r["then"]]
        live, left, done = {r["id"] for r in on}, [], 0
        for item in [t for t in st.get("todo") or [] if isinstance(t, dict) and t.get("rule") in live] + todo:
            try:
                a = item["action"]
                more = {"tagged": {"tag": a["name"], "keys": item.get("keys") or []}} if a["type"] == "tag" else {}
                _log(st, now, item["rule"], do(a, item, st, now), True, **more)
                done += 1
                if a["type"] == "playlist" and len(item["ids"]) > PLAYLIST_MAX:      # the rest at the next check
                    left.append(dict(item, ids=item["ids"][PLAYLIST_MAX:], since=now, told=False))
            except Exception as e:
                why = str(e) if isinstance(e, NotNow) else "%s: %s" % (type(e).__name__, str(e)[:120])
                if now - float(item.get("since") or now) < RETRY_S:
                    if not item.get("told"):
                        _log(st, now, item["rule"], "Not done yet, trying again for a day: " + why, False)
                    left.append(dict(item, told=True))
                else:
                    _log(st, now, item["rule"], "Given up after a day: " + why, False)
        other = [t for t in left if not t["ids"]]                # songs are always kept; of the rest only the newest TODO_MAX
        if len(other) > TODO_MAX:
            drop = {id(t) for t in other[:-TODO_MAX]}
            for rule in dict.fromkeys(t["rule"] for t in left if id(t) in drop):
                _log(st, now, rule, "Given up on %d older ones: too many are waiting" % sum(1 for t in left if id(t) in drop and t["rule"] == rule), False)
            left = [t for t in left if id(t) not in drop]
        st["todo"], st["checked"] = left, int(now)
        _write_state(st)
    return done


def idle(st=None):
    """True when no rule is on and nothing is kept from one, so a check would do nothing."""
    if any(r["on"] for r in rules(_config(strict=True))):
        return False
    st = _state() if st is None else st
    return not any(k in st for k in ("songs", "runs")) and not st.get("todo")


def choices():
    """What the page offers to pick from: genres in the library (most used first), the playlists songs can be added to and the jobs
    that ran lately. Each list is empty when it can't be read; typing a name works all the same."""
    out = {"genres": [], "playlists": [], "jobs": [], "tags": [], "start": [{"name": n, "title": job_title(n)} for n in startable()]}
    try:
        count = {}
        for s in library_songs().values():
            for g in s["genres"]:
                count[g] = count.get(g, 0) + 1
        out["genres"] = sorted(count, key=lambda g: (-count[g], g.lower()))[:200]
    except Exception:
        pass
    try:
        from sonomill.core import ndread
        from sonomill.core import users
        con = ndread.connect(row_factory=None)
        try:
            out["playlists"] = [r[0] for r in con.execute(
                "select name from playlist where owner_id = ? and coalesce(rules, '') = '' and coalesce(path, '') = '' order by name collate nocase",
                (ndread.user_id(users.OWNER_UID, con),))]
        finally:
            con.close()
    except Exception:
        pass
    try:
        out["tags"] = tags()
    except Exception:
        pass
    try:
        from sonomill.ops import runlog
        out["jobs"] = sorted(({"name": n, "title": job_title(n)} for n in {job_of(x) for x in runlog.last()}), key=lambda j: j["title"].lower())
    except Exception:
        pass
    return out


def status():
    st = _state()
    return {"checked": st.get("checked"), "log": [r for r in st.get("log") or [] if isinstance(r, dict)], "waiting": len(st.get("todo") or [])}


_started = threading.Event()


def start(log=lambda s: None):
    """The dashboard's thread: one check every CHECK_S seconds."""
    if _started.is_set():
        return
    _started.set()

    def loop():
        time.sleep(60)
        told = ""
        while True:
            try:
                if not idle():
                    run()
                told = ""
            except Exception as e:                            # Navidrome's database away for a moment: say so once, try again
                if type(e).__name__ != told:
                    told = type(e).__name__
                    log("automations: check failed (%s)" % told)
            time.sleep(CHECK_S)
    threading.Thread(target=loop, name="automations", daemon=True).start()


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cmd = (list(sys.argv[1:] if argv is None else argv) or ["show"])[0]
    if cmd == "run":
        print("%d action(s) done" % run())
    elif cmd != "show":
        print(__doc__)
        return 2
    for r in rules():
        print("%s %s" % ("on " if r["on"] else "off", describe(r)))
    for row in status()["log"][:10]:
        print("  %s  %s" % (time.strftime("%Y-%m-%d %H:%M", time.localtime(row.get("at") or 0)), row.get("text")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
