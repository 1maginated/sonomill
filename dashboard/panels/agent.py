"""Prompt box panel: the widget itself is drawn by the page (block type 'agent'); this only supplies the header and the approval alert."""
import sys
from pathlib import Path

ID = "agent"
TITLE = "Prompt box (LM Studio / FreeLLMAPI)"
ORDER = 8
TTL = 15
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "project", "prompt", "hero", "bot"

_dash = str(Path(__file__).resolve().parent.parent)
if _dash not in sys.path:
    sys.path.append(_dash)


def get():
    import common
    if not common.prompt_box_enabled():                          # 1 Dec 2026: off by default (security audit)
        return {"status": "ok", "summary": "switched off", "blocks": [{"type": "text", "text":
                "The prompt box is off. To use it, set \"prompt_box\": {\"enabled\": true} in dashboard/config.json."}]}
    try:
        import agentcore
        n = agentcore.pending_count()
        jobs = len(agentcore.JOBS)
    except Exception as e:
        return {"status": "warn", "summary": "agent engine not loaded", "blocks": [{"type": "text", "text": str(e)[:300], "tone": "warn"}]}
    alerts = [{"level": "warn", "text": f"{n} file change{'s' if n != 1 else ''} from the prompt box waiting for your approval"}] if n else []
    return {"status": "warn" if n else "ok", "summary": f"{n} waiting for approval" if n else f"{jobs} job(s) this session, none waiting",
            "alerts": alerts, "wide": True, "blocks": [{"type": "agent"}]}
