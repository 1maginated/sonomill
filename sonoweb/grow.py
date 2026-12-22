r"""Nightly "growing your library" (30 Nov 2026): a few new songs a night per listener from outside the server.

For each Sonomill listener who has used the listener page (finished onboarding), take their top artists (onboarding
artist picks first, then the artists their taste profile weighs most), ask YouTube Music for related songs (each top
artist's songs, then a related artist's songs), drop anything already on the server or requested before, and file up to
grow_per_night requests (grow_per_night_new during the first new_user_days) with kind "grow". They count against the
person's daily quota, land in their "New for you" playlist and skip approval unless grow_needs_approval is on.

    python -m sonoweb.grow [--dry-run] [--uid u2]

Run from run-digest.ps1 after the taste layer. Does nothing while requests.enabled or requests.grow_enabled is false.
"""
import argparse, json, random, sys, time
from pathlib import Path

if __package__ in (None, ""):              # run as a script (run-digest.ps1): python C:\navidrome\sonoweb\grow.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonoweb import catalog, onboarding, reqqueue, settings as S, songsearch  # noqa: E402


def top_artists(uid, picks, n=6):
    out = [a for a in (picks.get("artists") or []) + (picks.get("online_artists") or [])]
    try:
        from sonomill.listening import taste
        from sonomill.listening import digest
        prof = taste.profile(uid)
        if prof and prof.get("tracks"):
            songs = {s["sid"]: s for s in catalog.load(uid, "own")}
            weight = {}
            for sid, (_cid, short, long_) in prof["tracks"].items():
                a = (songs.get(sid) or {}).get("artist")
                if a:
                    weight[a] = weight.get(a, 0.0) + 0.3 * short + 0.7 * long_
            out += [a for a, _w in sorted(weight.items(), key=lambda kv: -kv[1])]
    except Exception:
        pass
    seen, res = set(), []
    for a in out:
        k = catalog._fold(a)
        if k and k not in seen:
            seen.add(k); res.append(a)
    return res[:n]


def candidates(artists, local, known, per_artist=4, rng=None):
    """Pure-ish: online songs by these artists that the person doesn't have and nobody asked for yet."""
    rng = rng or random.Random()
    pool = []
    for a in artists:
        _name, songs = songsearch.artist_top(a, n=10)
        rng.shuffle(songs)
        get, _here = songsearch.fold(songs, local)
        pool += [s for s in get if reqqueue.item_key(s) not in known][:per_artist]
    rng.shuffle(pool)
    return pool


def run(dry=False, only=None, log=print, now=None):
    cfg = S.requests()
    if not (cfg["enabled"] and cfg["grow_enabled"]):
        log("grow: switched off (requests.enabled / requests.grow_enabled)")
        return 0
    if not reqqueue.db_path().exists():
        log("grow: nobody has used the listener page yet")
        return 0
    now = now or time.time()
    onb = S.onboarding()
    con = onboarding.connect()
    try:
        rows = con.execute("select * from onboarding where finished is not null and uid != ''").fetchall()
        known = {r[0] for r in con.execute("select key from requests")}
        for r in rows:
            if only and r["uid"] != only:
                continue
            user = {"id": r["nd_user"], "username": r["username"], "uid": r["uid"], "is_admin": r["uid"] == "u1"}
            new = now - (r["finished"] or 0) < onb["new_user_days"] * 86400
            budget = cfg["grow_per_night_new"] if new else cfg["grow_per_night"]
            done_today = con.execute("select count(*) from wants where nd_user = ? and kind = 'grow' and created >= ?",
                                     (user["id"], now - 20 * 3600)).fetchone()[0]
            budget -= done_today
            q = reqqueue.quota_left(con, user, now, cfg)
            if q["day"] is not None:
                budget = min(budget, q["day"])
            if budget <= 0:
                log("grow %s: nothing to do (budget used)" % r["uid"]); continue
            arts = top_artists(r["uid"], json.loads(r["data"] or "{}"))
            if not arts:
                log("grow %s: no artists to start from" % r["uid"]); continue
            picks = candidates(arts, catalog.load(r["uid"], "own"), known, rng=random.Random("%s-%d" % (r["uid"], now // 86400)))
            filed = 0
            for it in picks:
                if filed >= budget:
                    break
                if dry:
                    log("  would request %s - %s" % (it["artist"], it["title"])); filed += 1; continue
                ok, res = reqqueue.submit(user, it, kind="grow", now=now, con=con)
                if ok:
                    filed += 1; known.add(reqqueue.item_key(it))
            log("grow %s: %s %d new song(s) from %d artist(s)" % (r["uid"], "would file" if dry else "filed", filed, len(arts)))
    finally:
        con.close()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sonoweb.grow")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--uid")
    a = ap.parse_args(argv)
    return run(dry=a.dry_run, only=a.uid)


if __name__ == "__main__":
    sys.exit(main())
