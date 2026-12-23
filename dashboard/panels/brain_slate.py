import sys
import time
import common as c

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))
try:
    from sonomill.mixes import brain_lists as R
except Exception:           # the panel must still draw if the registry module is broken
    R = None

ID = "brain_slate"
TITLE = "Brain playlists (shadow slate)"
ORDER = 41
TTL = 60
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "navidrome", "listening", "main", "shuffle"


def _short(s, n):
    s = str(s or "")
    return s if len(s) <= n else s[: n - 1] + "..."


def _day(ts):
    return time.strftime("%d %b", time.localtime(ts))


def _outcome(e):
    done = [x for x in (e or {}).get("outcomes", []) if x.get("pull") is not None]
    if not done:
        return "No result yet: needs a day of listening after the list was proposed."
    x = done[-1]
    fin = "" if x.get("finish") is None else ", finished %d%% of its starts (library %d%%)" % (round(100 * x["finish"]), round(100 * (x.get("baseline") or 0)))
    return "Last check %s: its songs got %.1fx their fair share of plays%s." % (x.get("day"), x["pull"], fin)


def get():
    from sonomill.core import sounddata
    path = c.DIGEST / "brain-slate.json"
    d = c.read_json(path, None)
    if not d and sounddata.why():
        return {"status": "info", "summary": "not on this install yet", "alerts": [],
                "blocks": [{"type": "text", "tone": "info", "text": "Lists that Sonomill makes from your taste. " + sounddata.why() +
                            " Your Daily mixes don't need it."}]}
    if not d:
        return {"status": "warn", "summary": "no slate yet", "alerts": [],
                "blocks": [{"type": "text", "tone": "warn", "text": "digest\\brain-slate.json not found yet. The weekly curator writes it; to run it now: sonomill script curator.py"}]}
    age = c.file_age(path)
    slate, rejected = d.get("slate", []), d.get("rejected", [])
    songs = sum(len(x.get("song_rows", [])) for x in slate)
    ev = d.get("evidence", {})
    reg = R.load() if R else {"freeze": False, "lists": {}, "dropped": {}}
    sl = d.get("slots") or {}
    items = [
        c.stat("Lists in today's slate", len(slate), "room for %s under the cap of %s playlists" % (sl.get("brain_slots", "?"), sl.get("cap", "?"))),
        c.stat("Songs across them", songs),
        c.stat("Kept by you", sum(1 for e in reg["lists"].values() if e.get("pinned"))),
        # 20 Nov 2026 (UI-01): short values in the tiles; the full date and the model name move into the line underneath,
        # because a long value such as "Sat 31 Oct 2026, 11:56 PM" broke the card's layout
        c.stat("Built", c.ago(age) if age is not None else "?", "%s · %s plays, %s active days" % (d.get("built_at", "?"), ev.get("plays"), ev.get("active_days"))),
        c.stat("Named by", "model" if (d.get("naming") or {}).get("model") else "rules",
               ((d.get("naming") or {}).get("model") or "no model") + "; a model only names and sanity-checks, the maths picks the songs"),
    ]
    if reg.get("freeze"):
        items.append(c.stat("Brain", "FROZEN", "the nightly slate is not rebuilt until you unfreeze it", "warn"))
    blocks = [{"type": "stats", "items": items}]
    here = {x.get("key") for x in slate}
    lists = []
    for x in slate:
        e = reg["lists"].get(x.get("key")) or {}
        lists.append({"key": x.get("key"), "rank": x.get("rank"), "name": x.get("name"), "kind": "%s, %s" % (x.get("slot"), x.get("type")),
                      "songs": len(x.get("song_rows", [])), "why": _short(x.get("blurb") or x.get("reason"), 150), "outcome": _outcome(e),
                      "sample": "; ".join(_short(s.get("title"), 28) for s in x.get("song_rows", [])[:3]),
                      "pinned": bool(e.get("pinned")), "locked": bool(e.get("name_locked"))})
    now = time.time()
    # Freeze and Rebuild as a generic "actions" block (Phase 7)
    blocks.append({"type": "actions", "items": [
        {"id": "freeze", "label": "Unfreeze brain" if reg.get("freeze") else "Freeze brain", "icon": "lock", "toggle": True, "state": bool(reg.get("freeze"))},
        {"id": "rebuild", "label": "Rebuild slate now", "icon": "refresh-cw"},
    ]})
    blocks.append({"type": "brainlists", "frozen": bool(reg.get("freeze")), "lists": lists,
                   "kept_absent": [{"key": e["key"], "name": e.get("name") or e["key"]} for e in reg["lists"].values()
                                   if e.get("pinned") and e["key"] not in here],
                   "dropped": [{"key": k, "name": (reg["lists"].get(k) or {}).get("name") or k, "until": _day(u)}
                               for k, u in reg.get("dropped", {}).items() if u > now]})
    notes = ["%s" % n for n in (d.get("naming") or {}).get("notes", [])]
    notes += ["Model doubt about %s (%s): %s" % (v.get("name"), v.get("issue"), v.get("action")) for v in d.get("vetoes", [])]
    if notes:
        blocks.append({"type": "list", "title": "Naming and checks", "items": notes})
    if rejected:
        blocks.append({"type": "list", "title": "Considered but not chosen",
                       "items": ["%s: %s" % (r.get("name"), r.get("why")) for r in rejected[:8]]})
    blocks.append({"type": "text", "tone": "info", "text":
                   "This is the slate: the playlists the brain plans for today. The nightly run writes them to Navidrome and the brain owns the ones it makes. Keep = the list is rebuilt with the same meaning and name, with fresh songs. "
                   "Drop = not proposed for 14 days. Rename = your name sticks. Freeze stops the nightly rebuild. A click changes the slate at the next "
                   "build (Rebuild slate now takes 30 to 150 seconds). Full songs: digest\\brain-slate.md."})
    status = "ok"
    if age is not None and age > 36 * 3600:
        status = "warn"
        blocks.insert(0, {"type": "text", "tone": "warn", "text": "The slate is older than 36 hours (%s)." % c.ago(age)})
    for e in d.get("errors", []):
        status = "warn"
        blocks.append({"type": "text", "tone": "warn", "text": "Generator error: " + str(e)})
    return {"status": status, "summary": "%d lists, %d songs%s" % (len(slate), songs, ", frozen" if reg.get("freeze") else ""), "alerts": [], "blocks": blocks}


def act(action, body, ctx):
    """Keep / Unkeep / Drop / Undrop / Rename / Freeze / Rebuild: the same brainreg.act the old /api/brain/* route calls (writes only digest\brain-playlists.json)."""
    if action not in ("keep", "unkeep", "drop", "undrop", "rename", "freeze", "rebuild"):
        return 404, {"error": "unknown action"}
    if R is None:
        return 503, {"error": "brain registry module not loaded"}
    body = dict(body or {})
    if action == "freeze":
        body["value"] = not R.load().get("freeze", False)      # the button is a toggle; brainreg wants an explicit true or false
    return R.act(action, body)