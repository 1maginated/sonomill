"""Throw-away test module for the action dispatcher (UI redesign, Phase 1).
Not a panel: the loader skips names that start with an underscore, and the dispatcher serves this one only when the
server runs with DASH_TEST_ACTIONS=1 (the test server). It changes nothing anywhere."""


def act(action, body, ctx):
    if action == "ping":
        return 200, {"ok": True, "local": ctx.is_local, "tailnet": ctx.is_tailnet}
    if action == "danger":
        ctx.need_confirm(body, "This would do something disruptive. Send confirmed:true to proceed.")
        return 200, {"ok": True, "done": True}
    if action == "local":
        ctx.require_local()
        return 200, {"ok": True}
    if action == "busy":
        return 409, {"error": "already running", "last": "previous result"}
    return 404, {"error": "unknown action"}
