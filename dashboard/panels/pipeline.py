import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import re
from collections import Counter
from datetime import datetime
import common as c

ID = "pipeline"
TITLE = "Tagging pipeline (genres, artists, ReplayGain)"
ORDER = 30
TTL = 60
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "library", None, "main", "disc-3"   # UI-01 (20 Nov 2026): the hand-built Library page mounts this card
SEARCH_BUDGET = 600  # Tavily searches per month (from the report)
CURRENT_VERDICT = 3  # genre verdict version the scheduled tagger is redoing everything to


def get():
    blocks, alerts = [], []
    status = "ok"

    # ---- genres
    rows = c.read_jsonl(c.NAV / "genre-results.jsonl")
    latest = {}
    for r in rows:
        if r.get("id"):
            latest[r["id"]] = r
    total = len(latest)
    cur = sum(1 for r in latest.values() if (r.get("v") or 0) >= CURRENT_VERDICT)
    gym = sum(1 for r in latest.values() if r.get("gym"))
    lib = c.count_files(c.LIB)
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
    ev = c.read_jsonl(c.NAV / "artist-evidence.jsonl")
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
        ["Auto-write tiers (artist-write-tiers.txt)", ", ".join(written) or "none"],
        ["Web lookup answers", f"{len(web)}  (" + ", ".join(f"{k} {v}" for k, v in wt.most_common(5)) + ")"],
        ["Search budget this month", f"{used} of {SEARCH_BUDGET}"],
    ]})
    if used >= SEARCH_BUDGET:
        blocks.append({"type": "text", "tone": "info",
                       "text": "Search budget used up: the artist lookup stays quiet until the month changes (assumes a monthly reset, unchecked)."})

    # ---- ReplayGain / bad audio
    rg = c.read_json(str(_sp.AI / r"replaygain-cache.json"), {}) or {}
    bad = c.read_json(c.NAV / "replaygain-bad.json", {}) or {}
    gave = 0
    if isinstance(bad, dict):
        gave = sum(1 for v in bad.values() if isinstance(v, dict) and (v.get("gave_up") or v.get("status") == "gave_up"))
    blocks.append({"type": "stats", "title": "ReplayGain", "items": [
        c.stat("Songs measured", len(rg) if hasattr(rg, "__len__") else "?"),
        c.stat("Flagged bad audio", len(bad) if hasattr(bad, "__len__") else "?", f"{gave} given up" if gave else None,
               "warn" if gave else None),
    ]})
    if gave:
        alerts.append({"level": "warn", "text": f"{gave} song(s) have silent/unreadable audio and were given up on (see replaygain-bad.json)"})
        status = "warn"

    # "data" (UI-01, 20 Nov 2026): the figures above, structured for the Library page (this panel stays their owner)
    data = {"library": lib, "verdicts": total, "current": cur, "verdict_version": CURRENT_VERDICT, "gym": gym, "top_genres": top,
            "artist_tiers": dict(tiers), "evidence_songs": len(ev), "web_answers": len(web), "search_used": used, "search_budget": SEARCH_BUDGET,
            "rg_measured": len(rg) if hasattr(rg, "__len__") else None, "bad_audio": len(bad) if hasattr(bad, "__len__") else None, "gave_up": gave}
    return {"status": status, "summary": f"{cur}/{total} genre verdicts current, {tiers.get('verified', 0)} artists verified",
            "blocks": blocks, "alerts": alerts, "data": data}
