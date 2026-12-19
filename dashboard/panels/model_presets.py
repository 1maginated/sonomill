"""AI models (14 Dec 2026, roadmap item 38): the standard or light model preset, and which one suits this computer. Data from
model_presets.py; shown on Settings > AI models.

Actions: apply {preset: "standard" | "light"} (asks to confirm first). Only from the server, its tailnet or the listener
page's Admin tab.
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)
from sonomill.models import presets as model_presets

ID = "model_presets"
TITLE = "AI models"
ORDER = 96
TTL = 600          # nvidia-smi and the memory check are cheap, but the answer only changes when the hardware does
PAGE, TAB, SLOT, ICON = "settings", "models", "main", "cpu"


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def get():
    s = model_presets.status()
    return {"status": "ok", "summary": "%s models (suggested: %s)" % (s["current"], s["suggested"]), "alerts": [],
            "blocks": [], "data": s}


def act(action, body, ctx):
    if not _allowed(ctx):
        return 403, {"error": "AI model settings can only be changed from the server, its tailnet or the listener page's Admin tab."}
    if action != "apply":
        return 400, {"error": "unknown action"}
    name = str((body or {}).get("preset") or "")
    if name not in model_presets.NAMES:
        return 400, {"error": "Pick standard or light."}
    if name == model_presets.current():
        return 200, {"ok": True, "message": "Already using the %s models." % name, "data": get()["data"]}
    if name == "light":
        msg = ("Switch to the light models? Tagging, the playlist box and the Ask box use one 2 B model, and cover AI turns off. "
               "Playlist answers get weaker. Your current choices are kept, so you can switch back.")
    else:
        msg = "Switch back to the standard models? The models and cover AI setting you had before the light preset come back."
    ctx.need_confirm(body, msg)
    model_presets.apply(name)
    ctx.log("model preset set to %s" % name)
    d = get()["data"]
    tip = ""
    if name == "light":
        m = model_presets.LIGHT_MODEL[d["backend"]]
        tip = (" Load %s in LM Studio." % m) if d["backend"] == "lmstudio" else " Sonomill downloads %s through Ollama." % m
    return 200, {"ok": True, "message": "Now using the %s models.%s" % (name, tip), "data": d}
