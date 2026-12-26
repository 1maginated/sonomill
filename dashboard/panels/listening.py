import sys
from datetime import datetime, timedelta
import common as c

ID = "listening"
TITLE = "Listening profile"
ORDER = 40
TTL = 60
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "navidrome", "listening", "hero", "headphones"
# 13 Dec 2026 (roadmap item 22, bug 5): two play counts exist and both stay, each with its own label, so nobody compares
# them as if they were one number. This one is the nightly digest: all listening, browser plays included, counted when
# the digest last ran (with server-off estimates: the last 7 calendar days). The listener page's big number is Navidrome's
# own plays over the 7 x 24 hours up to now.
LAST7 = "Last 7 days, all listening"
LAST7_SUB = "counted last night, browser plays included"


def get():
    d = c.read_json(c.DIGEST / "digest.json", None)
    if not d:
        return {"status": "warn", "summary": "no digest yet",
                "blocks": [{"type": "text", "tone": "warn", "text": "digest\\digest.json not found."}], "alerts": []}
    h, lib, sk = d.get("history", {}), d.get("library", {}), d.get("skips", {})
    blocks, alerts = [], []
    age = c.file_age(c.DIGEST / "digest.json")

    ge = {}
    byday = dict(h.get("plays_by_day") or {})
    gapnote = None
    try:                                   # days the server was off: estimates from AmpSonic's own statistics (listening-gap-ampsonic-2026-11.json)
        g = c.read_json(c.NAV / "listening-gap-ampsonic-2026-11.json", None) or {}
        ge = g.get("gap_days_estimate") or {}
        for day, v in ge.items():
            if not byday.get(day):
                byday[day] = v["plays_est"]
        if ge:
            tot = g.get("gap_totals_estimate") or {}
            gapnote = (f"{min(ge)} to {max(ge)} are estimates from AmpSonic's on-device statistics (about {tot.get('plays')} plays, {tot.get('hours')} h), "
                       "because the server was off and Navidrome has no scrobbles for those days. They are not in the database or the taste model.")
    except Exception:
        gapnote = None

    # ---- real scrobbles + estimated gap days (headline numbers only; the database, digest and taste model stay real)
    est_days = {d: v["plays_est"] for d, v in ge.items() if d not in (h.get("plays_by_day") or {})} if ge else {}
    est_plays = sum(est_days.values())
    real_plays = h.get("plays") or 0
    browser_plays = h.get("plays_browser") or 0   # 30 Nov 2026: digest.py counts matched browser plays (Web Scrobbler) too
    real_text = f"{h.get('plays_navidrome', real_plays - browser_plays)} in Navidrome + {browser_plays} in the browser" if browser_plays else f"{real_plays} scrobbled"
    import sonopaths                      # 10 Dec 2026: the install's time zone, as digest.py counts days
    today = datetime.now(sonopaths.TZ).date()
    last7 = sum(byday.get((today - timedelta(days=i)).isoformat(), 0) for i in range(7))
    active_real = h.get("active_days") or 0
    active_all = active_real + sum(1 for v in est_days.values() if v > 0)
    if est_plays:
        plays_stat = c.stat("Plays", real_plays + est_plays,
                            f"{real_text} + about {est_plays} estimated (server off, see note)")
        last7_stat = c.stat(LAST7, last7, f"7 calendar days, browser plays and estimates included; about {round((real_plays + est_plays) / max(active_all, 1), 1)} per active day")
    else:
        plays_stat = c.stat("Plays", real_plays, f"{h.get('first')} to {h.get('last')}" + (f" ({real_text})" if browser_plays else ""))
        last7_stat = c.stat(LAST7, h.get("plays_last_7d"), f"{LAST7_SUB}; {h.get('plays_per_active_day')} per active day")
    blocks.append({"type": "stats", "items": [
        plays_stat,
        c.stat("Distinct songs", h.get("distinct_songs")),
        last7_stat,
        c.stat("Never played", f"{lib.get('never_played', 0) * 100 // max(lib.get('songs', 1), 1)}%",
               f"{lib.get('never_played')} of {lib.get('songs')}"),
        c.stat("Skip rate", f"{(sk.get('skip_rate') or 0) * 100:.0f}%", f"{sk.get('skipped')} of {sk.get('starts')} starts (since {sk.get('first')})" if sk.get("starts") else "no starts recorded yet"),
    ]})
    if h.get("ready") is False:
        blocks.append({"type": "text", "tone": "info",
                       "text": f"Taste-model history bars not met yet; the digest estimates about {h.get('eta_days')} more days."})
    elif h.get("ready"):
        blocks.append({"type": "text", "tone": "ok", "text": "History bars for the first taste-model pass are met."})

    days = sorted(byday)[-30:]
    if days:
        blocks.append({"type": "spark", "title": "Plays per day (last 30 days)", "labels": days, "values": [byday[k] for k in days]})
        if gapnote:
            blocks.append({"type": "text", "tone": "info", "text": gapnote})
    byhour = h.get("by_hour") or []
    if byhour:
        blocks.append({"type": "spark", "title": "Plays by hour of day", "labels": [f"{i:02d}h" for i in range(len(byhour))], "values": byhour})

    gl = (d.get("genres") or {}).get("genres") or []
    gl = sorted(gl, key=lambda g: -g.get("plays", 0))[:8]
    if gl:
        blocks.append({"type": "bars", "title": "Top genres by plays (lift vs library)", "items": [
            {"label": g["genre"], "value": g["plays"], "max": gl[0]["plays"] or 1,
             "text": f"{g['plays']}  x{g.get('lift')}"} for g in gl]})

    arts = ((d.get("artists") or {}).get("top") or [])[:6]
    if arts:
        blocks.append({"type": "table", "title": "Top artists", "cols": ["Artist", "Plays", "Songs played", "In library"],
                       "rows": [[a["artist"], a["plays"], a["songs_played"], a["library_songs"]] for a in arts]})
    sig = d.get("signals") or []
    if sig:
        blocks.append({"type": "list", "title": "Standout signals", "items": sig[:6]})

    # ---- latest starts from the Now Playing capture
    # 20 Nov 2026: AmpSonic starts come from the getNowPlaying poll (nowplaying-api.jsonl), not the log capture
    np = sorted(c.read_jsonl(c.DIGEST / "nowplaying.jsonl")[-200:] + c.read_jsonl(c.DIGEST / "nowplaying-api.jsonl")[-200:],
                key=lambda r: float(r.get("t") or 0))
    try:   # the dashboard is the owner's: only the owner's starts (multi-user slice 2; no-op with one account)
        if str(c.NAV) not in sys.path:
            sys.path.append(str(c.NAV))
        from sonomill.core import users
        mine = users.feed_filter()
        np = [r for r in np if mine(r)]
    except Exception:
        pass
    np = np[-5:][::-1]
    rows = []
    for r in np:
        try:
            t = datetime.fromtimestamp(float(r["t"])).strftime("%a %H:%M")
        except Exception:
            t = "?"
        rows.append([t, str(r.get("artist", ""))[:30], str(r.get("title", ""))[:50], str(r.get("player", ""))[:24]])
    if rows:
        blocks.append({"type": "table", "title": "Latest track starts captured", "cols": ["When", "Artist", "Title", "Player"], "rows": rows})

    status = "ok"
    if age is not None and age > 36 * 3600:
        status = "warn"
        alerts.append({"level": "warn", "text": f"Listening digest is {c.ago(age)}: the 3:30 AM Library Digest may not be running"})
    # 20 Nov 2026: these are all-time totals from the digest; the old text called them "today"
    # 21 Nov 2026 (dashboard redesign): the same figures as named values, for the Today and Listening pages
    data = {"plays": real_plays + est_plays, "plays_real": real_plays, "plays_est": est_plays, "plays_browser": browser_plays, "last7": last7,
            "distinct": h.get("distinct_songs"), "never_played": lib.get("never_played"), "songs": lib.get("songs"),
            "skip_rate": sk.get("skip_rate"), "skipped": sk.get("skipped"), "starts": sk.get("starts"), "skips_since": sk.get("first"),
            "days": [[k, byday[k], k in est_days] for k in days], "by_hour": byhour,
            "genres": [{"genre": g["genre"], "plays": g["plays"], "lift": g.get("lift")} for g in gl],
            "artists": [{"artist": a["artist"], "plays": a["plays"], "songs_played": a["songs_played"], "library_songs": a["library_songs"]} for a in arts],
            "signals": sig[:6], "taste_ready": h.get("ready"), "taste_eta_days": h.get("eta_days"), "gap_note": gapnote, "digest_age_s": age}
    return {"status": status, "summary": f"{h.get('plays') or 0} plays, {sk.get('skipped') or 0} skips in all, digest {c.ago(age) if age else '?'}",
            "blocks": blocks, "alerts": alerts, "data": data}
