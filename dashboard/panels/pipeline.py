import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import os
import re
import time
from collections import Counter
from datetime import datetime
import common as c

ID = "pipeline"
TITLE = "Tagging pipeline (genres, artists, ReplayGain)"
ORDER = 30
TTL = 60
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "library", None, "main", "disc-3"   # UI-01 (20 Nov 2026): the hand-built Library page mounts this card
OTHERS_KEY = "tag_others"   # roadmap 48c: Library > Overview's switch, kept in config.json (sonomill/tags/ownership.py)
SEARCH_BUDGET = 600  # Tavily searches per month (from the report)
CURRENT_VERDICT = 3  # genre verdict version the scheduled tagger is redoing everything to


_keys = {"at": 0.0, "root": "", "keys": []}


def library_keys(ttl=300):
    """The key of every song file in the library, in the formats Sonomill tags (one per file). 22 Dec 2026: the measured
    songs and the verdicts are kept after a song leaves the library, so counting those lists whole said "ReplayGain
    measured 110%"; every count on this page now looks only at songs that are here."""
    from sonomill.core import songkey
    from sonomill.tags import formats
    root = str(c.LIB)
    if _keys["root"] == root and time.time() - _keys["at"] < ttl:
        return _keys["keys"]
    out = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        rel = os.path.relpath(folder, root)
        for f in files:
            if not f.startswith(".") and os.path.splitext(f)[1].lower() in formats.EXTS:
                out.append(songkey.of(f if rel == "." else os.path.join(rel, f)))
    _keys.update(at=time.time(), root=root, keys=out)
    return out


def get():
    blocks, alerts = [], []
    status = "ok"
    keys = library_keys()
    here = set(keys)
    read = bool(here) or os.path.isdir(str(c.LIB))    # a library folder that is there and empty holds no songs; one that is away says nothing

    # ---- genres
    rows = c.read_jsonl(c.NAV / "genre-results.jsonl")
    latest = {}
    for r in rows:
        if r.get("id"):
            latest[r["id"]] = r
    if read:                                         # verdicts of songs that left the library don't count
        latest = {k: r for k, r in latest.items() if k in here}
    total = len(latest)
    cur = sum(1 for r in latest.values() if (r.get("v") or 0) >= CURRENT_VERDICT)
    gym = sum(1 for r in latest.values() if r.get("gym"))
    lib = len(keys)
    blocks.append({"type": "stats", "title": "Genres", "items": [
        c.stat("With a verdict", total),
        c.stat(f"At verdict v{CURRENT_VERDICT}", cur, f"{total - cur} still on older verdicts" if total else None),
        c.stat("Gym songs", gym, f"{gym * 100 / total:.0f}% of verdicts" if total else None),
    ]})
    if total:
        blocks.append({"type": "bars", "items": [
            {"label": f"Redone at v{CURRENT_VERDICT} (current model)", "value": cur, "max": total, "text": f"{cur} of {total}"},
            {"label": "Library with any verdict", "value": min(total, lib) if lib else total, "max": lib or total,
             "text": f"{total} of {lib or total}"}]})
    top = Counter(g for r in latest.values() for g in (r.get("genres") or [])[:1]).most_common(8)
    if top:
        blocks.append({"type": "bars", "title": "Top primary genres", "items": [
            {"label": g, "value": n, "max": top[0][1], "text": str(n)} for g, n in top]})

    # ---- artists
    ev = [r for r in c.read_jsonl(c.NAV / "artist-evidence.jsonl") if not read or r.get("id") in here]
    tiers = Counter(r.get("tier") or "?" for r in ev)
    tiers_file = c.NAV / "artist-write-tiers.txt"
    if not tiers_file.exists():
        tiers_file = c.NAV / "artist-write-tiers.default.txt"
    written = [l for l in c.read_lines(tiers_file) if re.fullmatch(r"[a-z]+:[a-z0-9]+", l)]
    order = ["verified", "likely2", "likely1", "conflict", "weak", "unknown"]
    tier_items = [{"label": t, "value": tiers[t], "max": len(ev) or 1, "text": str(tiers[t])} for t in order if tiers.get(t)]
    tier_items += [{"label": t, "value": n, "max": len(ev) or 1, "text": str(n)} for t, n in tiers.items() if t not in order]
    blocks.append({"type": "bars", "title": f"Artist evidence tiers ({len(ev)} songs)", "items": tier_items})
    web = c.read_jsonl(c.NAV / "artist-web.jsonl")
    wt = Counter(str(r.get("tier_v2") or r.get("tier") or "?") for r in web)
    state = c.read_json(c.NAV / "artist-web-run-state.json", {}) or {}
    month = datetime.now().strftime("%Y-%m")
    used = (state.get("by_month") or {}).get(month, 0)
    blocks.append({"type": "kv", "items": [
        ["Artist answers written without asking", ", ".join(written) or "none"],
        ["Web lookup answers", f"{len(web)}  (" + ", ".join(f"{k} {v}" for k, v in wt.most_common(5)) + ")" if web else "none yet"],
        ["Search budget this month", f"{used} of {SEARCH_BUDGET}"],
    ]})
    if used >= SEARCH_BUDGET:
        blocks.append({"type": "text", "tone": "info",
                       "text": "Search budget used up: the artist lookup stays quiet until the month changes (assumes a monthly reset, unchecked)."})

    # ---- ReplayGain / bad audio
    rg = c.read_json(str(_sp.AI / r"replaygain-cache.json"), {}) or {}
    measured = sum(1 for k in keys if k in rg) if hasattr(rg, "__contains__") else None
    bad = c.read_json(c.NAV / "replaygain-bad.json", {}) or {}
    gave = 0
    if isinstance(bad, dict):
        bad = {k: v for k, v in bad.items() if k in here} if read else bad
        gave = sum(1 for v in bad.values() if isinstance(v, dict) and (v.get("gave_up") or v.get("status") == "gave_up"))
    blocks.append({"type": "stats", "title": "ReplayGain", "items": [
        c.stat("Songs measured", measured if measured is not None else "?"),
        c.stat("Flagged bad audio", len(bad) if hasattr(bad, "__len__") else "?", f"{gave} given up" if gave else None,
               "warn" if gave else None),
    ]})
    if gave:
        alerts.append({"level": "warn", "text": f"{gave} song(s) have silent/unreadable audio and were given up on (see replaygain-bad.json)"})
        status = "warn"

    # "data" (UI-01, 20 Nov 2026): the figures above, structured for the Library page (this panel stays their owner)
    data = {"library": lib, "verdicts": total, "current": cur, "verdict_version": CURRENT_VERDICT, "gym": gym, "top_genres": top,
            "artist_tiers": dict(tiers), "evidence_songs": len(ev), "web_answers": len(web), "search_used": used, "search_budget": SEARCH_BUDGET,
            "rg_measured": measured, "bad_audio": len(bad) if hasattr(bad, "__len__") else None, "gave_up": gave}
    data.update(others())
    try:                                             # 25 Dec 2026: Settings shows Navidrome's count, which has the listeners' songs too
        from sonomill.core import ndread
        songs, libraries = ndread.song_count()
        data["everyone"] = {"songs": songs, "libraries": libraries}
    except Exception:
        data["everyone"] = None
    return {"status": status, "summary": f"{cur}/{total} genre verdicts current, {tiers.get('verified', 0)} artists verified",
            "blocks": blocks, "alerts": alerts, "data": data}


# ---- roadmap 48c (18 Dec 2026): "Write tags into songs Sonomill didn't add"
_others_cache = {}


def _own():
    import importlib
    from sonomill.tags import ownership
    return importlib.reload(ownership)


def others(ttl=600):
    """{"tag_others": bool, "tag_others_chosen": bool, "others_songs": n or None}. others_songs counts the audio files
    outside Sonomill's own folders (walked at most every ttl seconds)."""
    try:
        own = _own()
    except Exception:
        return {"tag_others": None, "tag_others_chosen": False, "others_songs": None}
    on = own.write_others()
    chosen = OTHERS_KEY in own._read(own._config_file())
    hit = _others_cache.get("n")
    if not hit or time.time() - hit[0] > ttl:
        n = None
        try:
            import os
            from sonomill.tags import formats
            n, own_dirs = 0, own.folders()
            for top in _P(_sp.LIB).iterdir():
                if top.is_dir() and top.name.lower() in own_dirs:
                    continue
                if top.is_file():
                    n += top.suffix.lower() in formats.EXTS
                    continue
                for _d, _s, fs in os.walk(top):
                    n += sum(1 for f in fs if _P(f).suffix.lower() in formats.EXTS)
        except OSError:
            n = None
        hit = _others_cache["n"] = (time.time(), n)
    return {"tag_others": on, "tag_others_chosen": chosen, "others_songs": hit[1]}


def act(action, body, ctx):
    """tag_others {value: on|off}: Library > Overview's switch. Asks first (ctx.need_confirm)."""
    if action != "tag_others":
        return 404, {"error": "unknown action"}
    v = body.get("value") if isinstance(body, dict) else None
    if v not in (True, False, "on", "off"):
        return 400, {"error": "Pick on or off."}
    on = v in (True, "on")
    own = _own()
    if own.write_others() == on and OTHERS_KEY in own._read(own._config_file()):
        return 200, {"ok": True, "changed": False, "tag_others": on, "message": "Nothing changed."}
    n = others().get("others_songs")
    songs = ("the %d songs" % n) if n else "the songs"
    if on:
        sentence = ("Write tags into %s Sonomill didn't add? From the next run, genres, ReplayGain, tempo and activity tags "
                    "are written into those files too. Each tag job keeps its own undo." % songs)
    else:
        sentence = ("Stop writing tags into %s Sonomill didn't add? Tags already written stay; each tag job's undo can still "
                    "put them back." % songs)
    ctx.need_confirm(body, sentence)
    changed = own.set_write_others(on)
    _others_cache.pop("n", None)
    ctx.log("library tagging: write tags into songs Sonomill didn't add %s" % ("on" if on else "off"))
    if on and changed:                 # roadmap 66 A4 (20 Dec 2026): Sonomill may now change the owner's own files
        import admin_alert
        admin_alert.notify(ctx, "\"Write tags into songs Sonomill didn't add\" (switched on)")
    return 200, {"ok": True, "changed": changed, "tag_others": on,
                 "message": "Sonomill now writes tags into your own songs too." if on else
                 "Sonomill now leaves your own songs as they are."}
