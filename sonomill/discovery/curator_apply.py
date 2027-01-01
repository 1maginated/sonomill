#!/usr/bin/env python3
r"""curator_apply.py (31 Oct 2026): brain stage 3, phase 4 - turns the day's slate (digest\brain-slate.json) into real Navidrome playlists.

SAFETY MODEL
  * DRY RUN by default: prints what it would do. Nothing is written without --apply, and --apply needs the login (python -m sonomill.accounts.set_login, once).
  * The brain only touches playlists it created itself: their Navidrome ids are in digest\brain-playlists.json under "owned". Every other playlist
    (FULL PLAYLIST V2, Daily mixes, rule lists, Focus, Hype Mode, Wind Down, Rediscover, the [Brain] lists) is never written, renamed or deleted here.
  * Playlists are made through Navidrome's own API (createPlaylist / updatePlaylist / deletePlaylist), never as files.
  * At most `apply_limit` brain playlists (stored in the registry with --limit; since 20 Nov 2026 the default is every brain slot the
    cap leaves, brainreg.slots) and at most 6 changes a night. A new list lives at least MIN_KEEP_DAYS; legacy lists are retired when stale.
  * The cap of 30 playlists is checked against what Navidrome holds now; a create that would pass it is skipped.
  * A snapshot of every playlist is saved before any write (digest\playlist-snapshots, newest 14 kept). --restore puts the brain's lists back.
  * Refuses a slate older than 36 h, and does nothing while the brain is frozen (dashboard switch).
Usage:  python -m sonomill.discovery.curator_apply                dry run
        python -m sonomill.discovery.curator_apply --apply        write (nightly: --apply --if-login)
        python -m sonomill.discovery.curator_apply --limit 6      change the trial limit (applies with --apply)
        python -m sonomill.discovery.curator_apply --restore latest | <snapshot.json>      (dry run unless --apply)
        python -m sonomill.discovery.curator_apply --release      forget ownership (the playlists stay in Navidrome as ordinary playlists)"""
import sonomill.discovery  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

from sonomill.mixes import brain_lists as brainreg
from sonomill.listening import digest
from sonomill.discovery.recommend_apply import ND, KEYFILE, SNAPS

HERE = Path(str(_sp.NAV))
from sonomill.core import users as _users   # multi-user slice 3: per-user state; the owner's paths are unchanged (users.state_dir)
SLATE = _users.state_dir() / "brain-slate.json"
LOG = _users.state_dir() / "curator-apply.log"
PROTECTED = {"full playlist v2"}
MAX_AGE_H = 36
MAX_CHANGES = 6
DEFAULT_LIMIT = 3
MIN_SONGS = 10
MIN_KEEP_DAYS = 3        # 20 Nov 2026 (docs/BACKLOG.md PL-01): a new brain list lives at least 3 days (Night Shift Groove lived one)
LEGACY_STALE_DAYS = 14   # adopted legacy lists that the brain never refreshes are retired after this long


def log(msg):
    print(msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except OSError:
        pass


def login():
    """ND_USER/ND_PASS, else the service admin (MU-02), else the owner's key file (nd_admin.admin_login)."""
    from sonomill.accounts import navidrome as nd_admin
    return nd_admin.admin_login()


def _owner_name():
    """Navidrome login of this run's user (users.current()); None if it cannot be read. With multi-user on, main() then writes
    nothing (22 Nov 2026, MU-06: fail closed); with one account None still means every playlist is this user's."""
    try:
        return _users.nd_user_name(_users.current())
    except Exception:
        return None


def db_playlists():
    """[(id, name)] of this run's user's playlists from a consistent snapshot (dry run; needs no login).
    21 Nov 2026 (multi-user slice 6): ndread snapshot instead of opening the live file, and only this user's lists."""
    from sonomill.core import ndread
    con = ndread.connect(row_factory=None)
    try:
        return [(r[0], r[1]) for r in con.execute("select id, name from playlist where owner_id = ?", (ndread.user_id(None, con),))]
    finally:
        con.close()


def nd_ids():
    db = digest.load_db()
    _s, nd2vid = digest.build_songs(db)
    out = {}
    for nid, vid in nd2vid.items():
        out.setdefault(vid, nid)
    return out


def clean_name(n):
    """Navidrome file names cannot hold / \\ | : and a few more; a rule name such as 'Pop / Anime' becomes 'Pop & Anime'. At most 34 characters."""
    n = n.replace(" / ", " & ").replace("/", "-").replace("\\", "-").replace("|", "-").replace(":", " -")
    n = re.sub(r'[\[\]*?<>"]', "", n)
    return re.sub(r"\s+", " ", n).strip()[:34].strip()


def plan(slate, reg, existing, limit):
    """-> (actions, notes). existing = [(id, name)]. An action is a dict: op create | refresh | rename | retire, plus what it needs."""
    notes, acts = [], []
    owned = {i: o for i, o in (reg.get("owned") or {}).items()}
    live = dict(existing)
    for i in [i for i in owned if i not in live]:
        notes.append("%s was deleted outside the brain; ownership forgotten" % owned[i].get("name"))
        del owned[i]
    by_key = {o["key"]: i for i, o in owned.items()}
    pending_keys = {p.get("key") for p in (reg.get("pending_creates") or [])
                    if isinstance(p, dict) and p.get("key") not in by_key}
    pinned = {e["key"] for e in brainreg.pinned_entries(reg)}
    ordered = sorted(slate["slate"], key=lambda c: (c["key"] not in pinned, c["rank"]))
    wanted = ordered[:limit]
    wkeys = {c["key"] for c in wanted}
    taken = {n.lower() for i, n in existing if i not in owned}
    count = len(existing)
    for i, n in existing:                            # the old "[Brain] ..." lists: drop the tag (rename in place) and let the brain own them
        if n.startswith("[Brain] ") and i not in owned:
            new = n[len("[Brain] "):].strip()
            bad = brainreg.name_error(new, reg, "")
            if bad or new.lower() in taken:
                notes.append("left %s alone (%s)" % (n, bad or "a playlist already has the name without the tag"))
                continue
            taken.add(new.lower())
            live[i] = new
            owned[i] = {"key": "legacy:" + new.lower().replace(" ", "-"), "name": new, "created": int(time.time()), "legacy": True}
            acts.append({"op": "adopt", "id": i, "name": new, "old": n, "key": owned[i]["key"]})
    # 24 Nov 2026 (top-20 item 3): when a slate list comes back under a new key but the same name (24 Nov: "Phonk & Brazilian Funk,
    # ~112 BPM"), the old list was retired and an identical-name list created, so its playlist id changed and players lost it.
    # Now the brain's existing list with that name takes the new key and is refreshed in place. One list per name at most.
    new_by_name = {}
    for c in wanted:
        if c["key"] not in by_key and c["key"] not in pending_keys:
            new_by_name.setdefault(clean_name(c["name"]).lower(), c)
    rekeyed = set()
    for i, o in owned.items():                       # retire what is no longer wanted (never a kept list)
        age_d = (time.time() - float(o.get("refreshed") or o.get("created") or 0)) / 86400
        same = new_by_name.get((live.get(i) or "").lower())
        if not o.get("legacy") and o["key"] not in wkeys and o["key"] not in pinned and same and same["key"] not in by_key:
            notes.append("kept %s under its new slate key (same name; refreshed in place instead of retire + create)" % live[i])
            by_key[same["key"]] = i
            rekeyed.add(same["key"])
            continue
        if o.get("legacy"):                          # adopted old lists: retire when stale (never refreshed), else only to make room
            if o["key"] not in pinned and age_d > LEGACY_STALE_DAYS:
                acts.append({"op": "retire", "id": i, "name": live[i], "key": o["key"], "why": "legacy list not refreshed for %d days" % age_d})
                count -= 1
            continue
        if o["key"] not in wkeys and o["key"] not in pinned:
            made_d = (time.time() - float(o.get("created") or 0)) / 86400
            if made_d < MIN_KEEP_DAYS:
                notes.append("kept %s: made %.1f days ago, lists live at least %d days" % (live[i], made_d, MIN_KEEP_DAYS))
                continue
            acts.append({"op": "retire", "id": i, "name": live[i], "key": o["key"], "why": "not on today's slate within the limit of %d" % limit})
            count -= 1
    # 23 Nov 2026 (owner saw two "Phonk & Hardstyle, ~112 BPM" in AmpSonic): `taken` holds only lists the brain does not own, so a
    # rename could reuse the name of another brain list kept for MIN_KEEP_DAYS. Names of the brain's own lists that stay are taken too.
    retiring = {a["id"] for a in acts if a["op"] == "retire"}
    own_names = {i: live[i].lower() for i in owned if i not in retiring}

    def used_by_other(name, me=None):
        return name.lower() in taken or any(n == name.lower() for j, n in own_names.items() if j != me)

    vid2nd = nd_ids()
    for c in wanted:
        ids = list(dict.fromkeys(vid2nd[s["id"]] for s in c["song_rows"] if s["id"] in vid2nd))
        name = clean_name(c["name"])
        if len(ids) < MIN_SONGS:
            notes.append("skipped %s: only %d of its songs are in Navidrome" % (name, len(ids)))
            continue
        if c["key"] in pending_keys:
            notes.append("waiting for %s's playlist id to become visible before retrying creation" % name)
            continue
        if c["key"] in by_key:
            i = by_key[c["key"]]
            acts.append(dict({"op": "refresh", "id": i, "name": name, "key": c["key"], "songs": ids},
                             **({"rekey": True} if c["key"] in rekeyed else {})))
            if live[i] != name:
                bad = brainreg.name_error(name, reg, c["key"])
                if bad or used_by_other(name, i):
                    notes.append("kept the old name of %s (%s)" % (live[i], bad or "name already used"))
                else:
                    acts.append({"op": "rename", "id": i, "name": name, "old": live[i], "key": c["key"]})
                    own_names[i] = name.lower()
            continue
        bad = brainreg.name_error(name, reg, c["key"])
        if bad or used_by_other(name) or name.lower() in PROTECTED:
            notes.append("skipped %s: %s" % (name, bad or "another playlist already has that name"))
            continue
        if count + 1 > brainreg.CAP:
            old = next((i for i, o in owned.items() if o.get("legacy") and not any(x.get("id") == i and x["op"] == "retire" for x in acts)), None)
            if old:
                acts.append({"op": "retire", "id": old, "name": live[old], "key": owned[old]["key"], "why": "made room for %s under the cap of %d" % (name, brainreg.CAP)})
                count -= 1
        if count + 1 > brainreg.CAP:
            notes.append("skipped %s: the cap of %d playlists would be passed" % (name, brainreg.CAP))
            continue
        count += 1
        taken.add(name.lower())
        acts.append({"op": "create", "name": name, "key": c["key"], "songs": ids})
    if len(acts) > MAX_CHANGES:
        # 1 Jan 2027: refreshes came first and could take every change each night, so a new list was never made. What is left waits
        # one night: new lists go before refreshes, and the list refreshed longest ago goes first.
        rank = {"retire": 0, "adopt": 0, "rename": 1, "create": 2}
        acts.sort(key=lambda a: (rank.get(a["op"], 3), float((owned.get(a.get("id")) or {}).get("refreshed") or 0) if a["op"] == "refresh" else 0))
        notes.append("%d changes planned; only the first %d are made tonight" % (len(acts), MAX_CHANGES))
        acts = acts[:MAX_CHANGES]
    return acts, notes


def show(acts, notes):
    for a in acts:
        extra = " (%d songs)" % len(a["songs"]) if "songs" in a else (" <- " + a["old"] if a["op"] in ("rename", "adopt") else "")
        log("  %-8s %s%s%s" % (a["op"].upper(), a["name"], extra, ("  - " + a["why"]) if a.get("why") else ""))
    for n in notes:
        log("  note: " + n)
    if not acts:
        log("  nothing to change")


def snapshot(nd, existing):
    SNAPS.mkdir(parents=True, exist_ok=True)
    snap = SNAPS / ("%s.json" % time.strftime("%Y%m%d-%H%M%S"))
    json.dump([{"id": i, "name": n, "songs": nd.songs(i)} for i, n in existing], open(snap, "w", encoding="utf-8"))
    for old in sorted(SNAPS.glob("*.json"))[:-14]:
        try:
            old.unlink()
        except OSError:
            pass
    return snap


def save_registry(**kw):
    with brainreg._lock:
        reg = brainreg.load()
        reg.update(kw)
        brainreg.save(reg)


def reconcile_pending_creates(reg, existing, persist=True):
    """Recover successful creates whose id was not visible in the immediate API listing."""
    pending = reg.get("pending_creates") or []
    if not pending:
        return reg
    owned = dict(reg.get("owned") or {})
    remaining, recovered = [], False
    for item in pending:
        if not isinstance(item, dict) or not item.get("name") or not item.get("key"):
            continue
        if any(o.get("key") == item["key"] for o in owned.values()):
            recovered = True
            continue
        before = {str(x) for x in item.get("before_ids", [])}
        candidates = [(pid, name) for pid, name in existing
                      if name == item["name"] and str(pid) not in before and str(pid) not in {str(x) for x in owned}]
        if len(candidates) == 1:
            pid, name = candidates[0]
            owned[pid] = {"key": item["key"], "name": name,
                          "created": item.get("created", int(time.time())), "refreshed": int(time.time())}
            log("recovered ownership of newly created playlist %s" % name)
            recovered = True
        elif int(time.time()) - int(item.get("created", 0) or 0) > 7 * 86400:
            log("expired unresolved playlist ownership record for %s; a later run may retry it" % item["name"])
            recovered = True
        else:
            remaining.append(item)
    if recovered:
        if persist:
            save_registry(owned=owned, pending_creates=remaining)
        reg = dict(reg, owned=owned, pending_creates=remaining)
    return reg


def execute(nd, acts, reg):
    owned = dict(reg.get("owned") or {})
    now = int(time.time())
    for a in acts:
        try:
            if a["op"] == "retire":
                nd.call("deletePlaylist", id=a["id"])
                owned.pop(a["id"], None)
                log("retired %s (%s)" % (a["name"], a["why"]))
            elif a["op"] == "adopt":
                nd.call("updatePlaylist", playlistId=a["id"], name=a["name"])
                owned[a["id"]] = {"key": a["key"], "name": a["name"], "created": now, "legacy": True}
                log("adopted %s as %s (tag removed, now brain-owned)" % (a["old"], a["name"]))
            elif a["op"] == "rename":
                nd.call("updatePlaylist", playlistId=a["id"], name=a["name"])
                owned[a["id"]]["name"] = a["name"]
                log("renamed %s -> %s" % (a["old"], a["name"]))
            elif a["op"] == "refresh":
                nd.call("createPlaylist", playlistId=a["id"], songId=a["songs"])
                got = len(nd.songs(a["id"]))
                owned[a["id"]]["refreshed"] = now
                if a.get("rekey"):              # same-name list that moved to a new slate key (top-20 item 3)
                    owned[a["id"]]["key"] = a["key"]
                log("refreshed %s: %d/%d songs verified%s" % (a["name"], got, len(a["songs"]), "" if got == len(a["songs"]) else "  WARNING: count differs"))
            elif a["op"] == "create":
                before = nd.playlists()
                before_ids = {str(p["id"]) for p in before}
                response = nd.call("createPlaylist", name=a["name"], songId=a["songs"])
                playlist = response.get("playlist") if isinstance(response, dict) else None
                pid = playlist.get("id") if isinstance(playlist, dict) else None
                if pid is not None and (str(pid) in before_ids or str(pid) in {str(x) for x in owned}):
                    pid = None
                if pid is None:
                    for delay in (0.25, 0.5, 1.0):
                        time.sleep(delay)
                        candidates = [p for p in nd.playlists()
                                      if p["name"] == a["name"] and str(p["id"]) not in before_ids
                                      and str(p["id"]) not in {str(x) for x in owned}]
                        if len(candidates) == 1:
                            pid = candidates[0]["id"]
                            break
                        if len(candidates) > 1:
                            break
                if pid is None:
                    pending = list(reg.get("pending_creates") or [])
                    pending.append({"key": a["key"], "name": a["name"], "created": now,
                                    "before_ids": sorted(before_ids)})
                    save_registry(pending_creates=pending)
                    reg["pending_creates"] = pending
                    log("created %s, but its id is not visible yet; ownership recovery is queued" % a["name"])
                    continue
                owned[pid] = {"key": a["key"], "name": a["name"], "created": now, "refreshed": now}
                reg["pending_creates"] = [x for x in (reg.get("pending_creates") or [])
                                           if not (isinstance(x, dict) and x.get("key") == a["key"] and x.get("name") == a["name"])]
                got = len(nd.songs(pid))
                log("created %s: %d/%d songs verified%s" % (a["name"], got, len(a["songs"]), "" if got == len(a["songs"]) else "  WARNING: count differs"))
        except Exception as e:
            log("FAILED %s %s: %s: %s" % (a["op"], a["name"], type(e).__name__, e))
        save_registry(owned=owned, pending_creates=reg.get("pending_creates", []))  # after every step, preserve ownership recovery
    _give_to_user(owned)
    return owned


def _give_to_user(owned):
    """Multi-user slice 7: this login is the owner's admin account, so Subsonic creates every playlist as the owner's. For
    another user's run, hand each brain list to that user through the native API (an admin may set ownerId; verified on
    Navidrome 0.64.2 on 21 Nov 2026). Later refreshes by this admin still work. Retried every night until done."""
    me = _users.current()
    from sonomill.accounts import navidrome as nd_admin
    # MU-02: once the service admin writes, the owner's new lists belong to that account too, so hand them to the owner
    if (me == _users.OWNER_UID and not nd_admin.service_in_use()) or not owned:
        return
    try:
        api = nd_admin.connect()
        target = _users.nd_user_id(me)
        n = 0
        for pid in list(owned):
            if api.playlist(pid).get("ownerId") != target:
                api.set_owner(pid, target, public=False); n += 1
        if n:
            log("gave %d brain playlist(s) to %s" % (n, me))
    except Exception as e:
        log("could not hand brain playlists to %s yet (%s); next run retries" % (me, type(e).__name__))


def restore(nd, arg, apply_):
    snap = max(SNAPS.glob("*.json")) if arg == "latest" else Path(arg)
    data = {p["id"]: p for p in json.load(open(snap, encoding="utf-8"))}
    reg = brainreg.load()
    owned = dict(reg.get("owned") or {})
    now = {p["id"]: p["name"] for p in nd.playlists()}
    log("restore from %s (%s)" % (snap.name, "APPLY" if apply_ else "DRY RUN"))
    for i, o in list(owned.items()):
        if i in data and i in now:
            log("  put back songs of %s (%d)" % (o["name"], len(data[i]["songs"])))
            if apply_:
                nd.call("createPlaylist", playlistId=i, songId=data[i]["songs"])
        elif i in now:
            log("  delete %s (did not exist in the snapshot)" % o["name"])
            if apply_:
                nd.call("deletePlaylist", id=i)
                owned.pop(i)
        elif i in data:
            log("  recreate %s (%d songs)" % (data[i]["name"], len(data[i]["songs"])))
            if apply_:
                nd.call("createPlaylist", name=data[i]["name"], songId=data[i]["songs"])
                pid = next((p["id"] for p in nd.playlists() if p["name"] == data[i]["name"] and p["id"] not in owned), None)
                if pid is None:   # audit: do not crash the whole rollback if the new playlist is not listed yet
                    log("  could not find the recreated playlist %s; registry entry kept" % data[i]["name"])
                    continue
                owned[pid] = dict(o)
                owned.pop(i)
    if apply_:
        save_registry(owned=owned)


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--if-login", action="store_true", help="nightly mode: exit quietly when no login exists")
    ap.add_argument("--limit", type=int, help="how many brain playlists at most (trial default 3)")
    ap.add_argument("--restore", metavar="SNAPSHOT|latest")
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--nd-url", default=__import__("sonopaths").NAVIDROME_URL)
    a = ap.parse_args()
    me = _users.current()
    if me != _users.OWNER_UID and _users.get(me).get("delivery") is None:
        # Multi-user: this login is the owner's admin account, so a playlist created here would belong to the owner until
        # _give_to_user() hands it over. Another user's lists are written only once their record has "delivery" set.
        log("curator_apply: %s has no playlist delivery yet; nothing written (the slate is in their own folder)" % me)
        return
    reg = brainreg.load()
    if a.release:
        n = len(reg.get("owned") or {})
        if a.apply:
            save_registry(owned={})
        log("release: %d brain playlists %s" % (n, "are now ordinary playlists" if a.apply else "would become ordinary playlists (add --apply)"))
        return
    if reg.get("freeze") and not a.restore:
        log("curator_apply: the brain is frozen; nothing changed")
        return
    lg = login()
    if a.apply and not lg:
        if a.if_login:
            log("curator_apply: no Navidrome login yet (run python -m sonomill.accounts.set_login once); nothing written")
            return
        sys.exit("No Navidrome login. Run python -m sonomill.accounts.set_login once. Nothing was written.")
    nd = None
    if lg:
        nd = ND(a.nd_url, *lg)
        nd.call("ping")
    if a.restore:
        if not nd:
            sys.exit("restore needs the login")
        return restore(nd, a.restore, a.apply)
    # 20 Nov 2026: without a stored limit, use every brain slot the cap leaves (brainreg.slots), not a fixed 3
    limit = a.limit or int(reg.get("apply_limit") or 0) or max(DEFAULT_LIMIT, brainreg.slots(reg)["brain_slots"])
    if not SLATE.exists():                                      # 21 Nov 2026: a new listener has no slate until they have plays
        log("curator_apply: no slate for %s yet; nothing written" % me)
        return
    slate = json.loads(SLATE.read_text(encoding="utf-8-sig"))
    age = (time.time() - slate.get("generated", 0)) / 3600
    if age > MAX_AGE_H:
        log("curator_apply: refused, the slate is %.0f h old (limit %d h)" % (age, MAX_AGE_H))
        return
    # Multi-user: an admin's getPlaylists returns EVERY user's playlists (Navidrome 0.64), so the cap and the name checks
    # count only this user's own lists. With one account this is every playlist, as before.
    mine = _owner_name()
    multi = _users.multiuser()
    if nd and multi and not mine:
        # 22 Nov 2026 (MU-06): fail closed. Without this user's login name the filter below would keep every user's
        # playlists, so other listeners' lists would count as this user's (cap, names, legacy "[Brain] " adoption).
        log("curator_apply: could not read the Navidrome login of %s; nothing written (multi-user, fail closed)" % me)
        return
    if nd and multi:
        existing = [(p["id"], p["name"]) for p in nd.playlists() if p.get("owner") == mine]
    else:
        existing = [(p["id"], p["name"]) for p in nd.playlists() if not mine or p.get("owner", mine) == mine] if nd else db_playlists()
    if nd:
        reg = reconcile_pending_creates(reg, existing, persist=a.apply)
    acts, notes = plan(slate, reg, existing, limit)
    log("curator_apply: %s | limit %d | %d playlists in Navidrome, cap %d" % ("APPLY" if a.apply else "DRY RUN (nothing is written)", limit, len(existing), brainreg.CAP))
    show(acts, notes)
    if not a.apply or not acts:
        return
    log("snapshot saved: %s" % snapshot(nd, existing))
    if a.limit:
        save_registry(apply_limit=a.limit)
    execute(nd, acts, reg)


if __name__ == "__main__":
    main()
