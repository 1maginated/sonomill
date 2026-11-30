import time
import common as c
import gitsync as G

ID = "git_sync"
TITLE = "Git sync (server and laptop)"
ORDER = 9
TTL = 15
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "project", "git", "hero", "git-branch"


def _when(t):
    return time.strftime("%H:%M:%S", time.localtime(t)) if t else ""


def get():
    s = G.status()
    alerts, status = [], "ok"
    dirty, unp = s.get("dirty"), s.get("unpushed")
    items = [
        c.stat("Server latest commit", (s.get("head") or "-")[:60]),
        c.stat("Not committed yet", "-" if dirty is None else str(dirty), "files changed on the server since the last commit", "warn" if dirty else None),
        c.stat("Not pushed yet", "-" if unp is None else str(unp), "commits waiting to reach the remote", "warn" if unp else None),
    ]
    if not s.get("switch_on"):
        agent = c.stat("Laptop agent", "switch OFF", "this PC is not contacting the laptop", "warn")
    elif s.get("agent"):
        agent = c.stat("Laptop agent", "answers", "version " + str(s.get("agent_ver") or "?"), None if s.get("pull_ready") else "warn")
    else:
        agent = c.stat("Laptop agent", "no answer", "laptop asleep, on battery or off Tailscale", "warn")
    items.append(agent)
    # "gitbtns" is the legacy page's button block; the new app hides legacy blocks and draws the generic "actions" block instead (Phase 7)
    blocks = [{"type": "stats", "items": items},
              {"type": "gitbtns", "legacy": True},
              {"type": "actions", "items": [
                  {"id": "commit", "label": "Commit now (server)", "icon": "git-commit"},
                  {"id": "pull", "label": "Pull now (laptop)", "icon": "git-branch"}
              ]}]
    for kind, label in (("commit", "Commit now"), ("pull", "Pull now")):
        r = G.LAST.get(kind)
        if r:
            blocks.append({"type": "text", "tone": "" if r["ok"] else "warn",
                           "text": "%s at %s: %s" % (label, _when(r["at"]), r["message"])})
            if not r["ok"]:
                status = "warn"
    if s.get("agent") and not s.get("pull_ready"):
        status = "warn"
        blocks.append({"type": "text", "tone": "warn", "text":
                       "Pull now needs laptop agent v2.2. On the laptop: let the next pull bring down laptop-helper\\laptop-agent-v2.py (or copy it into the "
                       "folder the agent runs from), stop the agent (Stop-Process on whatever listens on port 8189), then run Start-ScheduledTask "
                       "'Cover Helper Power Sync'. The automatic 15-minute pull works without this."})
    blocks.append({"type": "text", "text":
                   "Commit now runs the same script as the 30-minute task on this PC (commit and push, with its safety checks). Pull now asks the laptop to "
                   "fetch and fast-forward its clone right away, ignoring the free-laptop gate. A pull never overwrites anything on the laptop."})
    summary = "%s uncommitted, %s unpushed" % ("?" if dirty is None else dirty, "?" if unp is None else unp)
    return {"status": status, "summary": summary, "alerts": alerts, "blocks": blocks}


def feed():
    return {"quick": [
        {"id": "commit", "label": "Git: Commit now (server)", "icon": "git-commit"},
        {"id": "pull", "label": "Git: Pull now (laptop)", "icon": "git-branch"}
    ]}


def act(action, body, ctx):
    # same functions the old /api/git/* routes call; both return (http code, {"ok", "message"}) and answer 409 while another git action runs
    if action == "commit":
        return G.commit()
    if action == "pull":
        return G.pull()
    return 404, {"error": "unknown action"}
