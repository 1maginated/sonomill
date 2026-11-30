"""Cover review on the main dashboard: approve or skip each new outpaint and apply the approved ones.
The interactive part is drawn by static/index.html (block type 'covreview'); this panel only supplies the counts and status.
Decisions are written by cover_review.py (the same module as the /review page); no music file changes until the Apply button is pressed."""
import cover_review as CR

ID = "review"
TITLE = "Cover review (approve, skip, apply)"
ORDER = 1
TTL = 15
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "covers", None, "hero", "image"   # UI-01 (20 Nov 2026): the hand-built Covers page mounts this card


def get():
    L = CR.listing()
    A = CR.apply_status()
    last = A.get("last") or {}
    pend = A.get("pending", 0)
    undec = L["undecided"]
    running = bool(A.get("running"))
    if running:
        status, state = "warn", "writing covers into the mp3 files now"
    elif pend:
        status, state = "warn", "%d approved but not applied yet" % pend
    elif undec:
        status, state = "warn", "%d still to review" % undec
    else:
        status, state = "ok", "all reviewed and applied"
    summary = "%d approved, %d skipped, %d undecided of %d | %s" % (L["approved"], L["skipped"], undec, L["total"], state)
    if last.get("result") and not running:
        summary += " | last: " + str(last["result"])[:90]
    # "data" (UI-01, 20 Nov 2026): the counts above, structured for the Covers page's flow strip
    data = {"approved": L["approved"], "skipped": L["skipped"], "undecided": undec, "total": L["total"], "pending_apply": pend,
            "applied": sum(1 for it in L.get("items", []) if it.get("applied")), "applying": running}
    return {"status": status, "summary": summary, "wide": True, "blocks": [{"type": "covreview"}], "data": data}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import feedkit as fk
    A = CR.apply_status()
    tasks = []
    if A.get("running"):
        tasks.append(fk.task("review-apply", "Cover review: writing approved covers", "navidrome", "running",
                             detail="%d approved covers are being written into the MP3 files" % (A.get("pending") or 0), link="#/covers"))
    return {"tasks": tasks}
