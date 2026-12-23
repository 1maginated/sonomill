"""AI services (21 Dec 2026, roadmap item 63, step 1): the list of language-model services Sonomill may use, each with a
Test, the default order, and the service each job tries first. Data from sonomill.models.services; shown on
Settings > AI models above the model preset.

Actions (only from the server, its tailnet or the listener page's Admin tab, like the model preset):
  save   {kind, enabled?, app?, url?, model?, daily_limit?}   changing the hosted address asks first and tells the owner
  test   {kind}                                               one GET <address>/models with that service's own key
  order  {job: "default" | <job id>, kinds: [...]}            a job's empty list = "use the default order"
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)
from sonomill.models import services as S

ID = "ai_services"
TITLE = "AI services"
ORDER = 95
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "models", "main", "sparkles"


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def get():
    st = S.status()
    on = [r["label"] for r in st["services"] if r["enabled"]]
    summary = ("%d on: %s" % (len(on), ", ".join(on))) if on else "no AI service is on"
    alerts = [{"level": "warn", "text": "%s: %s" % (r["label"], r["skip_today"])} for r in st["services"] if r["skip_today"]]
    return {"status": "ok", "summary": summary, "alerts": alerts, "blocks": [], "data": st}


def _notify(ctx, what):
    try:
        import admin_alert                                  # dashboard/ is on the path, as for panels/keys.py
        admin_alert.notify(ctx, what)
    except Exception:
        pass


def act(action, body, ctx):
    if not _allowed(ctx):
        return 403, {"error": "AI services can only be changed from the server, its tailnet or the listener page's Admin tab."}
    body = body if isinstance(body, dict) else {}
    kind = body.get("kind")
    try:
        if action == "test":
            if kind not in S.KINDS:
                return 400, {"error": "Unknown service."}
            ok, msg = S.test(kind)
            return 200, {"ok": ok, "message": msg, "data": get()["data"]}
        if action == "save":
            if kind not in S.KINDS:
                return 400, {"error": "Unknown service."}
            fields = {k: body[k] for k in ("enabled", "app", "url", "model", "daily_limit") if k in body}
            if kind == "hosted" and "url" in fields:
                new = S.check_url(fields["url"])
                old = S.load()["services"]["hosted"].get("url", "")
                if new and new != old:
                    from sonomill.core import sonokeys
                    key = " The Hosted AI key saved in Services and keys will be sent there." if sonokeys.get("ai_api_key") else ""
                    ctx.need_confirm(body, "Use %s as the hosted AI service? Jobs that list it send song details there.%s"
                                     % (new, key))
            if fields.get("enabled") is True and kind in S.CLOUD:
                if not S.load()["services"][kind].get("enabled"):
                    ctx.need_confirm(body, "Switch on %s? Jobs that list it first send what they list under \"Sends\" "
                                           "to that service." % S.LABELS[kind])
            before, after = S.save_service(kind, fields)
            if kind in S.CLOUD and (before.get("url") != after.get("url") or before.get("enabled") != after.get("enabled")):
                _notify(ctx, "ai_services.%s" % kind)
            ctx.log("AI service %s saved" % kind)
            return 200, {"ok": True, "message": "Saved.", "data": get()["data"]}
        if action == "order":
            job = body.get("job")
            kinds = body.get("kinds")
            lst = S.set_order(job, kinds if isinstance(kinds, list) else [])
            ctx.log("AI order for %s: %s" % (job, ",".join(lst) or "default"))
            label = "Default order" if job == "default" else S.JOBS[job]["label"]
            msg = "%s: %s." % (label, ", then ".join(S.LABELS[k] for k in lst)) if lst else "%s uses the default order." % label
            return 200, {"ok": True, "message": msg, "data": get()["data"]}
    except S.Invalid as e:
        return 400, {"error": str(e)}
    return 400, {"error": "unknown action"}
