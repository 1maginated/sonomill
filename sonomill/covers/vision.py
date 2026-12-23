r"""sonomill/covers/vision.py, was cover_vision.py (9 Dec 2026, cover review v2): checks AI covers so an admin reviewing hundreds of them looks at the
right ones first. Two passes, "a big model judges, a check verifies" (docs/HOW-WE-BUILD.md, vault V17):

1. CPU check, every cover waiting for review, about 0.2 s each, no model needed:
   - text in the painted area: the PP-OCRv3 detector (cover_text.py) finds lettering outside the kept picture. AI covers
     must not invent titles or logos.
   - seam: how sharp the step is across the edge of the kept picture compared with the texture next to it. A frame line,
     a white border or a hard colour step shows up here.
   A cover with either gets a "check" flag.
2. Vision model, only flagged covers (an admin flag or a check flag): the original and the AI cover side by side go to
   the configured OpenAI-style server (LM Studio by default) with a short rubric, and the model answers in JSON.
   Its answer is then verified: an issue the CPU check can measure (text, seam) only counts as a confirmed problem when
   the check saw it too. Otherwise the verdict is "unsure", so a model hallucination never hides a cover or passes one.
   Verdicts: fine | problem | unsure.

Results go to <covers>\ai-review.json (cover_ai_review.update_notes). Nothing is written to songs, the queue or the night
job's state. Model: config.json "cover_vision_model", else localmodels' BIG model, else SMALL (qwen/qwen3.5-4b, a
vision model). With ai_backend "off" only the CPU check runs.
AI order (21 Dec 2026, roadmap 63 step 3): when Settings > AI models puts a cloud service in the "Cover checks" row (or the
default order), the pictures go to the services in that order (covers_order): a hosted vision model with its own key,
then this PC with the model above. A refused or used-up key stops for today with one alert, and the next service checks
the same cover. Without a cloud service in the row, nothing changes.

    python -m sonomill.covers.vision run [--ids a,b] [--no-model]     # what the page's "Run checks" button starts
"""
import argparse
import base64
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

import sonomill.covers  # noqa: E402  (puts the app folder on the import path)
HERE = sonomill.covers.app_folder()   # the app folder (was this file's folder before the move)
from sonomill.covers import ai as A  # noqa: E402
from sonomill.covers import ai_review as V  # noqa: E402
from sonomill.covers import router as R  # noqa: E402

CHECK_VERSION = 1
SEAM_RATIO = 3.0          # the step across the edge must be this many times the texture beside it...
SEAM_MIN = 14.0           # ...and at least this many grey levels, to count as a seam
TEXT_MIN_AREA = 0.002     # a text box smaller than this share of the cover is noise
MODEL_ISSUES = ("seam", "text_or_logo", "odd_faces", "wrong_style", "low_quality", "other")
CHECKABLE = {"seam", "text_or_logo"}
RUNNING = "vision-running.json"
RESULT = "vision-result.json"

PROMPT = (
    "You review album covers made by AI outpainting. LEFT: the original video thumbnail. RIGHT: the square cover the AI "
    "made by keeping the original picture in the middle and painting the rest. Judge only the painted area and how it "
    "joins the kept picture. Problems: seam (a visible edge, frame line, border or colour step where the original "
    "ends), text_or_logo (new letters, logos or watermarks the AI painted), odd_faces (deformed or extra faces or "
    "bodies), wrong_style (the painted area does not match the picture's style or colours), low_quality (blurry or "
    "smeared painted area), other. Answer with JSON only: "
    '{"verdict": "ok" or "problem", "issues": [names from the list], "note": "one short sentence"}'
)


# ------------------------------------------------------------------------------------------------- the CPU check
def painted_mask(vid, covers, row=None):
    """(mask L at SIDE, keep box (l, t, r, b)) the way cover_ai.paint built it, or (None, None)."""
    src = R.original_path(vid, covers)
    if src is None:
        return None, None
    row = row or {}
    im = R._rgb(src)
    _, info = R.classify(im, has_title=row.get("shape") == "wide_title", text_only=row.get("shape") == "text_card")
    _, mask = A.canvas(im, row.get("method") or "ai_outpaint", info)
    a = np.asarray(mask) < 128
    ys, xs = np.nonzero(a)
    if not len(xs):
        return mask, None
    return mask, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def seam_score(img, keep, band=6):
    """Largest ratio of (step across an edge of the kept picture) to (texture just beside it), over the edges that touch
    the painted area. -> (ratio, step in grey levels)."""
    g = np.asarray(img.convert("L"), dtype=np.float32)
    h, w = g.shape
    l, t, r, b = keep
    best = (0.0, 0.0)

    def side(outer, inner, inner2):
        step = float(np.mean(np.abs(outer - inner)))
        tex = float(np.mean(np.abs(inner - inner2))) + 1.0
        return step / tex, step

    cands = []
    if t >= band + 1:
        cands.append(side(g[t - 2, l:r], g[t + 1, l:r], g[t + band, l:r]))
    if b <= h - band - 1:
        cands.append(side(g[b + 1, l:r], g[b - 2, l:r], g[b - band - 1, l:r]))
    if l >= band + 1:
        cands.append(side(g[t:b, l - 2], g[t:b, l + 1], g[t:b, l + band]))
    if r <= w - band - 1:
        cands.append(side(g[t:b, r + 1], g[t:b, r - 2], g[t:b, r - band - 1]))
    for c in cands:
        if c[0] > best[0]:
            best = c
    return round(best[0], 2), round(best[1], 1)


def text_in_painted(img, mask, detector=None):
    """Number of text boxes that sit mostly in the painted area, or None without the detector."""
    try:
        from sonomill.covers import text as cover_text
        boxes = cover_text.text_boxes(img, detector)
    except Exception:
        return None
    if boxes is None:
        return None
    m = np.asarray(mask.resize(img.size)) >= 128
    area = img.size[0] * img.size[1]
    n = 0
    for x, y, w, h in boxes:
        if w * h < TEXT_MIN_AREA * area:
            continue
        if m[y:y + h, x:x + w].mean() > 0.6:
            n += 1
    return n


def cpu_check(vid, covers, row=None, detector=None):
    p = covers / "ai-out" / (vid + ".png")
    if not p.exists():
        return None
    img = Image.open(p).convert("RGB")
    mask, keep = painted_mask(vid, covers, row)
    out = {"v": CHECK_VERSION, "t": int(time.time()), "issues": []}
    if mask is None:
        out["note"] = "no original kept, so nothing to compare"
        return out
    if mask.size != img.size:
        mask = mask.resize(img.size)
        if keep:
            k = img.size[0] / A.SIDE
            keep = tuple(int(v * k) for v in keep)
    if keep:
        ratio, step = seam_score(img, keep)
        out["seam"] = {"ratio": ratio, "step": step}
        if ratio >= SEAM_RATIO and step >= SEAM_MIN:
            out["issues"].append("seam")
    n = text_in_painted(img, mask, detector)
    out["text"] = n
    if n:
        out["issues"].append("text_or_logo")
    return out


# ------------------------------------------------------------------------------------------------- the vision model
def pair_image(vid, covers, side=512):
    """The original (fitted into a square) and the AI cover side by side, as JPEG bytes."""
    src = R.original_path(vid, covers)
    ai = covers / "ai-out" / (vid + ".png")
    canvas = Image.new("RGB", (side * 2 + 16, side), (128, 128, 128))
    if src:
        o = R._rgb(src)
        o.thumbnail((side, side))
        canvas.paste(o, ((side - o.size[0]) // 2, (side - o.size[1]) // 2))
    a = Image.open(ai).convert("RGB").resize((side, side))
    canvas.paste(a, (side + 16, 0))
    b = io.BytesIO()
    canvas.save(b, "JPEG", quality=85)
    return b.getvalue()


def model_name(cfg=None):
    import sonopaths
    raw = cfg if cfg is not None else sonopaths.CFG
    m = (raw.get("cover_vision_model") or "").strip()
    if m:
        return m
    try:
        from sonomill.models import local as localmodels
        r = localmodels.roles()
        return r.get("BIG") or r.get("SMALL") or ""
    except Exception:
        return ""


def ask(jpeg, model, base, timeout=180, post=None, headers=None, cloud=False):
    """The model's raw answer text. post(url, body) -> dict is replaced in tests. headers: the service's own key. cloud: a
    hosted service looks."""
    body = {"model": model, "temperature": 0, "max_tokens": 300, "messages": [{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}]}]}
    body["reasoning_effort"] = "none"          # thinking counts in max_tokens and can use up all of it: an empty answer
    url = base.rstrip("/") + "/chat/completions"

    def real(url, b):
        req = urllib.request.Request(url, json.dumps(b).encode(), dict({"Content-Type": "application/json"}, **(headers or {})))
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    from sonomill.models import chatcall
    res = chatcall.send(lambda b: (post or real)(url, b), body, base, cloud)
    return (((res.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()


def _alert(text):
    try:
        from sonomill.ops import health_alerts
        health_alerts.send(health_alerts.targets(), "Sonomill: cover checks switched AI service", text, "warn")
    except Exception:                          # no alert targets, offline: the log line is enough
        pass


def covers_order(local_base, local_model, log=print, conf=None):
    """services.Chain("covers") when the cover checks' order has a cloud service in it, else None (as before). "This PC"
    and "the Worker" there use the cover vision model (model_name); this PC's address is the configured model server."""
    try:
        from sonomill.models import services as S
        conf = conf or S.load()
        if not any(k in S.CLOUD for k in S.order_for("covers", conf)):
            return None
        ch = S.Chain("covers", conf=conf, log=log, alert=_alert, wait=90)
    except Exception:
        return None
    for e in list(ch.left):
        if e["kind"] == "local":
            if not (local_base and local_model):
                ch.left.remove(e)
                continue
            e.update(base=local_base.rstrip("/"), model=local_model)
        elif e["kind"] == "worker" and not e.get("model"):
            if not local_model:
                ch.left.remove(e)
                continue
            e["model"] = local_model
    return ch if ch.left else None


def parse_answer(text):
    """The model's JSON answer, cleaned: {"verdict": ok|problem, "issues": [...], "note"} or None when it is unusable."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    verdict = str(d.get("verdict", "")).lower().strip()
    if verdict not in ("ok", "problem"):
        return None
    issues = [i for i in (d.get("issues") or []) if isinstance(i, str) and i in MODEL_ISSUES]
    if verdict == "problem" and not issues:
        issues = ["other"]
    if verdict == "ok":
        issues = []
    return {"verdict": verdict, "issues": issues, "note": str(d.get("note") or "")[:200]}


def combine(answer, check):
    """The model judges, the check verifies. -> {"verdict": fine|problem|unsure, "issues", "confirmed", "why"}."""
    seen = set((check or {}).get("issues") or [])
    measured = check is not None and (check.get("text") is not None or "seam" in check)
    if answer is None:
        return {"verdict": "unsure", "issues": sorted(seen), "confirmed": [], "why": "the model gave no usable answer"}
    issues = answer["issues"]
    if answer["verdict"] == "ok":
        if seen:
            return {"verdict": "unsure", "issues": sorted(seen), "confirmed": [],
                    "why": "the model saw no problem, but the check found %s" % ", ".join(sorted(seen))}
        return {"verdict": "fine", "issues": [], "confirmed": [], "why": "the model and the check agree"}
    confirmed = [i for i in issues if i in CHECKABLE and i in seen]
    unverified = [i for i in issues if i in CHECKABLE and i not in seen]
    model_only = [i for i in issues if i not in CHECKABLE]
    if confirmed or model_only and not unverified:
        why = "confirmed by the check" if confirmed else "the model's call; the check cannot measure this"
        return {"verdict": "problem", "issues": confirmed + model_only, "confirmed": confirmed, "why": why}
    return {"verdict": "unsure", "issues": issues, "confirmed": [],
            "why": "the model saw %s, but the check did not%s" % (", ".join(unverified), "" if measured else " (check unavailable)")}


# ------------------------------------------------------------------------------------------------- the run
def _progress(covers, **kv):
    p = covers / RUNNING
    try:
        p.write_text(json.dumps(dict(kv, t=int(time.time()))), encoding="utf-8")
    except OSError:
        pass


def run(covers=None, ids=None, use_model=True, log=print, post=None, detector=None, cfg=None, base="auto", order="auto"):
    """CPU check on every cover waiting for review that has no current check, then the vision model on the flagged ones
    (or on `ids`, always). -> summary dict. order: a covers_order() chain, None, or "auto" (read Settings > AI models when
    base is "auto" too)."""
    covers = A.covers_dir(covers)
    rows = A.queue_rows(covers)
    st = A.load_state(covers)
    notes = V.load_notes(covers)
    ready = [v for v, s in st.items() if s.get("status") == "review"]
    want = [v for v in (ids or []) if v in st] if ids else None
    to_check = [v for v in (want or ready) if want or ((notes.get(v) or {}).get("check") or {}).get("v") != CHECK_VERSION]
    summary = {"checked": 0, "check_flags": 0, "asked": 0, "fine": 0, "problem": 0, "unsure": 0, "started": int(time.time())}
    total = len(to_check)
    for i, vid in enumerate(to_check):
        if i % 10 == 0:
            _progress(covers, step="check", done=i, total=total)
        try:
            c = cpu_check(vid, covers, rows.get(vid), detector)
        except Exception as e:
            c = {"v": CHECK_VERSION, "t": int(time.time()), "issues": [], "note": "check failed: %s" % str(e)[:100]}
        if c is None:
            continue
        notes = V.update_notes(covers, {vid: {"check": c}})
        summary["checked"] += 1
        summary["check_flags"] += bool(c["issues"])
    auto = base == "auto"
    if auto:                               # the configured model server; None = no server (CPU check only)
        import sonopaths
        base = sonopaths.LLM_BASE
    model = model_name(cfg) if use_model and base else ""
    if order == "auto":
        order = covers_order(base, model, log) if (auto and use_model) else None
    if order is not None:
        summary["model"] = order.first()
        log("AI for cover checks: %s first" % order.first())
        from sonomill.models import services as S
        targets = want if want else [v for v in ready if V.flag_of(notes.get(v)) and not (notes.get(v) or {}).get("vision")]
        for i, vid in enumerate(targets):
            _progress(covers, step="vision", done=i, total=len(targets), model=order.first())
            note = notes.get(vid) or {}
            used = {}
            try:
                jpeg = pair_image(vid, covers)

                def one(svc):
                    used["model"] = svc["model"]
                    text = ask(jpeg, svc["model"], svc["base"], post=post, headers=svc.get("headers"), cloud=svc["cloud"])
                    if not text:
                        raise S.NoAnswer("an empty answer")
                    return text
                ans = parse_answer(order.call(one))
            except S.NoService:
                log("vision: no AI service left in the order; %d cover(s) not asked" % (len(targets) - i))
                break
            except (S.NoAnswer, urllib.error.HTTPError) as e:   # every service was busy or said nothing: ask next time
                log("vision %s: %s; asked again on the next run" % (vid, e))
                summary["no_answer"] = summary.get("no_answer", 0) + 1
                continue
            except Exception as e:
                log("vision %s: %s" % (vid, e))
                ans = None
            res = combine(ans, note.get("check"))
            res.update(model=used.get("model", ""), t=int(time.time()), note=(ans or {}).get("note", ""))
            notes = V.update_notes(covers, {vid: {"vision": res}})
            summary["asked"] += 1
            summary[res["verdict"]] += 1
    elif not model:
        summary["model"] = None
        log("vision model: none configured (or ai_backend off); CPU check only")
    else:
        summary["model"] = model
        targets = want if want else [v for v in ready if V.flag_of(notes.get(v)) and not (notes.get(v) or {}).get("vision")]
        for i, vid in enumerate(targets):
            _progress(covers, step="vision", done=i, total=len(targets), model=model)
            note = notes.get(vid) or {}
            try:
                ans = parse_answer(ask(pair_image(vid, covers), model, base, post=post))
            except Exception as e:
                log("vision %s: %s" % (vid, e))
                ans = None
            res = combine(ans, note.get("check"))
            res.update(model=model, t=int(time.time()), note=(ans or {}).get("note", ""))
            notes = V.update_notes(covers, {vid: {"vision": res}})
            summary["asked"] += 1
            summary[res["verdict"]] += 1
    summary["finished"] = int(time.time())
    try:
        (covers / RESULT).write_text(json.dumps(summary), encoding="utf-8")
        (covers / RUNNING).unlink()
    except OSError:
        pass
    log(json.dumps(summary))
    return summary


def running(covers):
    """The progress of a run in the last 2 hours, or None."""
    try:
        d = json.loads((Path(covers) / RUNNING).read_text(encoding="utf-8"))
        return d if time.time() - d.get("t", 0) < 7200 else None
    except (OSError, ValueError):
        return None


def last_result(covers):
    try:
        return json.loads((Path(covers) / RESULT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--ids", default="")
    r.add_argument("--no-model", action="store_true")
    a = ap.parse_args(argv)
    ids = [x for x in a.ids.split(",") if x.strip()] or None
    run(ids=ids, use_model=not a.no_model)
    return 0


if __name__ == "__main__":
    sys.exit(main())
