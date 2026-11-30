"""Security camera panel: the widget itself is drawn by the page (block type 'camera'); this supplies the header, status and alerts.
It never touches the camera: it only reads the watcher's state, so the camera stays off when nobody armed it or looks at the preview."""
import sys
import time
from datetime import datetime
from pathlib import Path

ID = "camera"
TITLE = "Security camera"
ORDER = 9
TTL = 10
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "server", "camera", "hero", "camera"

_dash = str(Path(__file__).resolve().parent.parent)
if _dash not in sys.path:
    sys.path.append(_dash)


def get():
    try:
        import camwatch
        W = camwatch.get()
        s = W.status()
    except Exception as e:
        return {"status": "warn", "summary": "camera module not loaded", "blocks": [{"type": "text", "text": str(e)[:300], "tone": "warn"}]}
    alerts, status = [], "ok"
    lt = s.get("last_trigger")
    if s["armed"] and lt:
        try:
            age = time.time() - datetime.fromisoformat(lt["time"]).timestamp()
            if age < 900:
                alerts.append({"level": "bad", "text": "Camera: movement detected at %s" % lt["time"][11:19]})
                status = "bad"
        except Exception:
            pass
    if s["phase"] == "error":
        alerts.append({"level": "bad", "text": "Camera is armed but gives no picture: " + (s.get("error") or "unknown")})
        status = "bad"
    summary = {"off": "Camera off (you are here)", "preview": "Live preview only, not watching", "grace": "Armed: leave the room, %d s" % s["grace_left"],
               "watching": "Armed: watching the room", "recording": "MOVEMENT: recording", "error": "Armed but no picture"}.get(s["phase"], s["phase"])
    if status == "ok" and s["armed"]:
        status = "warn"
    return {"status": status, "summary": summary, "alerts": alerts, "wide": True, "blocks": [{"type": "camera"}]}


def feed():
    """Cheap: reads the watcher's state only. Same two alerts as get(), plus the Quick actions entry (Phase 7)."""
    try:
        import camwatch
        s = camwatch.get().status()
    except Exception:
        return {}
    alerts = []
    lt = s.get("last_trigger")
    if s.get("armed") and lt:
        try:
            age = time.time() - datetime.fromisoformat(lt["time"]).timestamp()
            if age < 900:
                alerts.append({"level": "bad", "text": "Camera: movement detected at %s" % lt["time"][11:19]})
        except Exception:
            pass
    if s.get("phase") == "error":
        alerts.append({"level": "bad", "text": "Camera is armed but gives no picture: " + (s.get("error") or "unknown")})
    armed = bool(s.get("armed"))
    return {
        "alerts": alerts,
        "quick": [{"id": "arm", "label": "Disarm camera" if armed else "Arm camera", "icon": "camera",
                   "confirm": "Disarm the camera? It will stop watching the room." if armed else None}],
    }


def act(action, body, ctx):
    try:
        import camwatch
        W = camwatch.get()
    except Exception:
        return 503, {"error": "camera module not loaded"}
    if action == "arm":
        armed = W.is_armed()
        if armed:
            ctx.need_confirm(body, "Disarm the camera? It will stop watching the room.")   # one-tap confirmation (plan Q9)
        W.set_armed(not armed, "dashboard " + ctx.client)
        ctx.log("camera " + ("ARMED" if not armed else "disarmed"))
        return 200, {"ok": True, "message": "Camera ARMED: leave the room" if not armed else "Camera switched off"}
    if action == "test":
        if W.test_alert():
            return 200, {"ok": True, "message": "Test alert sent. Check your phone."}
        return 500, {"error": "Could not send: " + (W.err if W.err else "unknown")}
    return 404, {"error": "unknown action"}
