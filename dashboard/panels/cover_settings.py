"""Cover settings (2 Dec 2026): Settings > Covers. How new and redone covers are made, chosen by an admin.

Data and rules live in sonomill/covers/settings.py (the "cover_processing" block of config.json); sonomill/covers/router.py makes the covers.
Shown on the Admin tab too (Navidrome admins), so nothing here is owner-only. Saving asks for confirmation first.
Actions: save {changes}; redo {apply}: rebuild covers from the kept original thumbnails in the background
(dry run counts only; apply writes, keeping each old cover in <covers>\\backup first).
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import json, os, subprocess, sys, time

ID = "cover_settings"
TITLE = "Cover settings"
ORDER = 12
TTL = 20
PAGE, TAB, SLOT, ICON = "settings", "covers", "main", "image"
ROOT = _P(__file__).resolve().parents[2]


def _covers():
    try:
        import sonopaths
        return _P(sonopaths.COVERS)
    except Exception:
        return None


def _count(folder, exts=(".jpg", ".jpeg", ".png", ".webp")):
    try:
        return sum(1 for f in os.listdir(folder) if f.lower().endswith(exts))
    except OSError:
        return 0


def _lines(p):
    try:
        with open(p, encoding="utf-8") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def _redo_state(cov):
    if cov is None:
        return None
    res = cov / "redo-result.json"
    run = cov / "redo-running.json"
    out = {}
    try:
        out["last"] = json.loads(res.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        out["last"] = None
    try:
        r = json.loads(run.read_text(encoding="utf-8"))
        if time.time() - r.get("t", 0) < 6 * 3600 and not (out["last"] and out["last"].get("started", 0) >= r.get("t", 0) - 2):
            out["running"] = r
    except (OSError, ValueError):
        pass
    return out


def _ai_status(cov):
    if cov is None:
        return {}
    try:
        from sonomill.covers import ai as cover_ai
        from sonomill.covers import ai_review as V
        out, notes = cover_ai.status(cov), V.load_notes(cov)
        if out.get("review"):                                       # the number Cover review shows under Ready: not the ones an admin flagged
            out["review"] -= sum(1 for v, s in cover_ai.load_state(cov).items() if s.get("status") == "review" and (notes.get(v) or {}).get("flag"))
        return out
    except Exception:
        return {}


def _thumb(p, side=240):
    import base64, io
    from PIL import Image
    im = Image.open(p).convert("RGB")
    im.thumbnail((side, side))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def _previews(cov, limit=24):
    """AI covers waiting for review: the original thumbnail and the painted cover, small, as data URLs."""
    if cov is None:
        return []
    from sonomill.covers import ai as cover_ai
    from sonomill.covers import router as cover_router
    out = []
    for vid, s in cover_ai.load_state(cov).items():
        if s.get("status") != "review":
            continue
        after = cov / "ai-out" / (vid + ".png")
        before = cover_router.original_path(vid, cov)
        if not after.exists():
            continue
        try:
            out.append({"id": vid, "after": _thumb(after), "before": _thumb(before) if before else ""})
        except Exception:
            continue
        if len(out) >= limit:
            break
    return out


def _cloud(cov):
    from sonomill.covers import cloud as C
    out = {"label": C.SERVICE_LABEL, "key_set": C.configured(), "sent_today": 0, "stopped": None}
    if cov:
        u = C.load_usage(cov)
        out["sent_today"] = C.sent_today(cov)
        out["stopped"] = u.get("stopped")
    return out


def _lanes(cov, cfg):
    """What each place that paints is doing (roadmap 77); {} when that can't be read."""
    if cov is None:
        return {}
    try:
        from sonomill.covers import lanes
        return lanes.view(cov, cfg)
    except Exception:
        return {}


def get():
    from sonomill.covers import settings as S
    cfg = S.load(True)
    cov = _covers()
    summ = S.summary(cfg)
    data = {
        "settings": cfg,
        "summary": summ,
        "labels": {"shape": S.SHAPE_LABEL, "method": S.METHOD_LABEL, "preset": S.PRESET_LABEL},
        "methods": {k: list(v) for k, v in S.METHODS.items()},
        "presets": S.PRESETS,
        "choices": {k: list(v) for k, v in S.CHOICES.items()},
        "originals": _count(cov / "orig") if cov else 0,
        "ai_queue": _lines(cov / "ai-queue.jsonl") if cov else 0,
        "comfyui_url": S.comfyui_url(),
        "comfyui_own": str(S._raw().get("comfyui_url") or "").strip(),
        "redo": _redo_state(cov),
        "ai": _ai_status(cov),
        "cloud": _cloud(cov),
        "lanes": _lanes(cov, cfg),
    }
    places = S.places(cfg)
    warn = summ["needs_ai"] and not summ["ai_on"]
    alerts = []
    if ("cloud" in places or (cfg["ai_cloud_fallback"] and places)) and not data["cloud"]["key_set"]:
        alerts.append({"level": "warn", "text": "AI outpaint can use the cloud service, but no Cloudflare account ID and token are set (Settings > Services and keys)"})
    if "remote" in places and not data["comfyui_url"]:
        alerts.append({"level": "warn", "text": "AI outpaint is set to another computer, but no ComfyUI address is set (Settings > Covers)"})
    return {"data": data, "status": "warn" if alerts else "ok",
            "summary": "%s preset%s; official art %s" % (S.PRESET_LABEL[cfg["preset"]],
                                                       ", AI off so CPU fills stand in" if warn else "",
                                                       "off" if cfg["official_art"] == "off" else "on"),
            "alerts": alerts, "blocks": []}


def _spawn(apply, cov):
    args = [sys.executable, "-m", "sonomill.covers.router", "redo", "--result", str(cov / "redo-result.json")]     # runs in ROOT
    if apply:
        args.append("--apply")
    cov.mkdir(parents=True, exist_ok=True)
    (cov / "redo-running.json").write_text(json.dumps({"t": int(time.time()), "apply": bool(apply)}), encoding="utf-8")
    kw = {"cwd": str(ROOT), "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen(args, **kw)


def act(action, body, ctx):
    from sonomill.covers import settings as S
    if action == "save":
        changes = body.get("changes") or {}
        if not isinstance(changes, dict):
            return 400, {"error": "bad changes"}
        cur = S.load(True)
        probe = S.clean(dict(cur, **{k: v for k, v in changes.items() if k in S.EDITABLE and k != "shapes"},
                             shapes=dict(cur["shapes"], **(changes.get("shapes") or {}))))
        if probe.get("preset") in S.PRESETS and probe["preset"] != cur["preset"]:
            probe["shapes"] = dict(S.PRESETS[probe["preset"]])
        diff = sorted(k for k in S.EDITABLE if probe[k] != cur[k])
        if not diff:
            return 200, {"ok": True, "message": "Nothing changed."}
        ctx.need_confirm(body, "Save the cover settings (%s)? New songs use them from now on; covers already made stay as they "
                               "are until you press Redo." % ", ".join(d.replace("_", " ") for d in diff))
        _, diff = S.save(changes)
        ctx.log("cover settings: %s" % ", ".join(diff))
        return 200, {"ok": True, "message": "Saved."}
    if action == "comfyui":                                     # 24 Dec 2026 (roadmap 78f): only the file had it before
        from sonomill.models import services
        from sonomill.settings import storage
        try:
            url = services.check_url(body.get("url"))
        except ValueError as e:
            return 400, {"error": str(e)}
        if url == str(S._raw().get("comfyui_url") or "").strip().rstrip("/"):
            return 200, {"ok": True, "message": "Nothing changed."}
        ctx.need_confirm(body, "Paint AI covers at %s? The pictures of your covers are sent there." % url if url
                         else "Take the ComfyUI address out? Sonomill then uses the Worker's own, if there is one.")
        storage._write(S.CONFIG, lambda raw: raw.update(comfyui_url=url), "covers")
        try:
            import admin_alert                                  # dashboard/ is on the path, as for panels/keys.py
            admin_alert.notify(ctx, "comfyui_url")
        except Exception:
            pass
        ctx.log("cover settings: ComfyUI address %s" % ("set" if url else "taken out"))
        return 200, {"ok": True, "message": "Saved." if url else "Taken out."}
    if action == "redo":
        cov = _covers()
        if cov is None:
            return 400, {"error": "the covers folder isn't set"}
        st = _redo_state(cov) or {}
        if st.get("running"):
            return 409, {"error": "a redo is already running"}
        apply = bool(body.get("apply"))
        if apply:
            ctx.need_confirm(body, "Redo every cover from its original thumbnail with these settings? Each song's current cover "
                                   "is kept in the covers backup folder first. This runs in the background and can take a while.")
        _spawn(apply, cov)
        ctx.log("cover redo started (%s)" % ("apply" if apply else "preview"))
        return 200, {"ok": True, "message": "Started. Results show here when it finishes."}
    if action == "ai_previews":
        return 200, {"ok": True, "items": _previews(_covers())}
    if action in ("approve_ai", "reject_ai") and body.get("id"):
        from sonomill.covers import ai as cover_ai
        cov, vid = _covers(), str(body["id"])
        st = cover_ai.load_state(cov)
        if (st.get(vid) or {}).get("status") != "review":
            return 400, {"error": "that cover isn't waiting for review"}
        if action == "reject_ai":
            st[vid] = dict(st[vid], status="rejected", t=int(time.time()))
            cover_ai.save_state(cov, st)
            ctx.log("AI cover %s rejected" % vid)
            return 200, {"ok": True, "message": "Skipped. The song keeps its current cover."}
        n = cover_ai.approve(vid, cov, log=lambda *_: None)
        ctx.log("AI cover %s approved" % vid)
        return 200, {"ok": True, "message": "Written." if n else "The song wasn't found in the library."}
    if action == "approve_ai":
        cov = _covers()
        n = (_ai_status(cov) or {}).get("review", 0)
        if not n:
            return 200, {"ok": True, "message": "No AI covers are waiting for review."}
        ctx.need_confirm(body, "Write the %d AI covers waiting for review into their songs? Each song's current cover is kept "
                               "in the covers backup folder first." % n)
        from sonomill.covers import ai as cover_ai
        done = cover_ai.approve("all", cov, log=lambda *_: None)
        ctx.log("approved %d AI covers" % done)
        return 200, {"ok": True, "message": "%d AI covers written." % done}
    return 404, {"error": "unknown action"}
