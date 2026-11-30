r"""model_notes.py (30 Oct 2026): labels and recommendations for the prompt box's model pickers, built from the model bench.
Reads C:\navidrome\model-bench\leaderboard-adjusted.json (one row per source and model: adjusted score, range, confidence, per-category scores,
seconds per call) and leaderboard.json (only for the `router` flag). Read-only; each file is re-read when it changes, so a new bench run shows up
on the next page load without touching anything. Standard library only.

Rules (plain thresholds, on purpose): strong coding >= 0.85, strong reasoning >= 0.95, reliable tagging and JSON >= 0.95 (mean of the json and
format tasks), reads pictures well >= 0.90; weak <= 0.60; fast <= 3 s per call, slow >= 20 s, very slow >= 100 s. A model with low confidence
(few tasks measured, the rest estimated) is labelled unproven and is never recommended; routers (auto, claude-* slots, free-router, fusion)
hand each call to another model, so they are labelled but not recommended. A model the bench never ran has no label ("not benchmarked").
Scores are the bench's own tasks (tagging, formats, reasoning, four Python functions, long context, three picture tasks), not your use."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os

BENCH = str(_sp.NAV / r"model-bench\leaderboard-adjusted.json")
BENCH_RAW = str(_sp.NAV / r"model-bench\leaderboard.json")
SRC = {"freellm": "freellm", "lmstudio": "server", "laptop": "laptop"}      # prompt-box backend -> bench source
TASK_METRIC = {"code": "coding", "quick": "fast", "fast": "fast", "plan": "reasoning", "docs": "overall", "vision": "vision",
               "laptop": "overall", "private": "overall"}
_c = {}


def _load(path):
    """The JSON list in `path`, re-read when the file changes; the last good copy (or []) when it cannot be read."""
    try:
        m = os.path.getmtime(path)
        if _c.get(path, (None, []))[0] != m:
            with open(path, encoding="utf-8-sig") as f:
                _c[path] = (m, json.load(f))
    except Exception:
        pass
    return _c.get(path, (None, []))[1]


def rows():
    return _load(BENCH)


def routers():
    return {(r.get("source"), r.get("model")) for r in _load(BENCH_RAW) if r.get("router")}


def _num(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def metrics(r):
    c = r.get("cats") or {}
    t = [x for x in (_num(c.get("json")), _num(c.get("format"))) if x is not None]
    return {"overall": _num(r.get("adjusted")), "coding": _num(c.get("code")), "reasoning": _num(c.get("reasoning")),
            "tagging": sum(t) / len(t) if t else None, "vision": _num(r.get("vision")), "secs": _num(r.get("secs"))}


def labels(m):
    out = []
    if m["coding"] is not None:
        if m["coding"] >= 0.85:
            out.append("strong coding")
        elif m["coding"] <= 0.6:
            out.append("weak coding")
    if m["reasoning"] is not None:
        if m["reasoning"] >= 0.95:
            out.append("strong reasoning")
        elif m["reasoning"] <= 0.6:
            out.append("weak reasoning")
    if m["tagging"] is not None:
        if m["tagging"] >= 0.95:
            out.append("reliable tagging and JSON")
        elif m["tagging"] <= 0.6:
            out.append("poor at strict formats")
    v = m["vision"]
    if v is not None:
        if v >= 0.9:
            out.append("reads pictures well")
        elif v < 0.1:
            out.append("cannot read pictures")
        elif v <= 0.6:
            out.append("weak with pictures")
    s = m["secs"]
    if s is not None:
        if s <= 3:
            out.append("fast")
        elif s >= 100:
            out.append("very slow")
        elif s >= 20:
            out.append("slow")
    return out


def _s(s):
    return None if s is None else (round(s, 1) if s < 10 else int(round(s)))


def describe(r, m, router=False):
    lab, conf = labels(m), r.get("confidence") or "unknown"
    lo, hi = _num(r.get("low")), _num(r.get("high"))
    rng = " (range %.2f to %.2f)" % (lo, hi) if lo is not None and hi is not None and hi - lo > 0.005 else ""
    meas, est = r.get("measured"), r.get("estimated") or 0
    strengths = [x for x in lab if x.startswith(("strong", "reliable", "reads"))]
    bits = ["%.2f" % m["overall"]] + strengths[:2]
    if conf == "low":
        bits.append("unproven")
    elif "fast" in lab or "slow" in lab or "very slow" in lab:
        bits.append(next(x for x in lab if x in ("fast", "slow", "very slow")))
    if router:
        bits.append("router")
    parts = {"coding": m["coding"], "tagging": m["tagging"], "reasoning": m["reasoning"], "pictures": m["vision"]}
    scores = ", ".join("%s %.2f" % (k, v) for k, v in parts.items() if v is not None)
    text = "overall %.2f%s, %s confidence (%s of 15 text tasks measured%s)" % (
        m["overall"], rng, conf, meas if meas is not None else "?", ", %s estimated" % est if est else "")
    if scores:
        text += "; " + scores
    if m["secs"] is not None:
        text += "; %s s per call" % _s(m["secs"])
    if lab:
        text += ". " + ", ".join(lab)
    if router:
        text += ". It is a router: each call is handed to another model"
    if conf == "low":
        text += ". Unproven: most of its score is estimated"
    return {"short": ", ".join(bits), "text": text, "overall": round(m["overall"], 2), "low": lo, "high": hi, "conf": conf,
            "measured": meas, "estimated": est, "secs": _s(m["secs"]), "labels": lab, "router": router,
            "coding": m["coding"], "tagging": m["tagging"], "reasoning": m["reasoning"], "vision": m["vision"]}


def _base(s):
    return str(s).lower().split("/")[-1]


def find(source, mid):
    """The bench row for this model on this machine: exact id, else the same name without its publisher (qwen/x = x) when that is unambiguous."""
    pool = [r for r in rows() if r.get("source") == source]
    hit = next((r for r in pool if r.get("model") == mid), None)
    if hit:
        return hit
    same = [r for r in pool if _base(r.get("model")) == _base(mid)]
    return same[0] if len(same) == 1 else None


def _recs(found):
    ok = [(mid, r, m) for mid, r, m, rt in found if not rt and r.get("confidence") != "low" and m["overall"] is not None]

    def pick(score, need=lambda m: True, by_speed=False):
        c = [t for t in ok if score(t[2]) is not None and need(t[2])]
        inf = 9e9
        if by_speed:
            c.sort(key=lambda t: (t[2]["secs"] if t[2]["secs"] is not None else inf, -t[2]["overall"]))
        else:
            c.sort(key=lambda t: (-score(t[2]), -t[2]["overall"], t[2]["secs"] if t[2]["secs"] is not None else inf))
        return [{"model": mid, "score": round(score(m), 2), "overall": round(m["overall"], 2), "secs": _s(m["secs"]), "conf": r.get("confidence")}
                for mid, r, m in c[:3]]
    return {"overall": pick(lambda m: m["overall"]),
            "coding": pick(lambda m: m["coding"], lambda m: m["coding"] >= 0.6),
            "tagging": pick(lambda m: m["tagging"], lambda m: m["tagging"] >= 0.6),
            "reasoning": pick(lambda m: m["reasoning"], lambda m: m["reasoning"] >= 0.6),
            "vision": pick(lambda m: m["vision"], lambda m: m["vision"] >= 0.5),
            "fast": pick(lambda m: m["overall"], lambda m: m["overall"] >= 0.85 and m["secs"] is not None and m["secs"] <= 10, by_speed=True)}


def build(lists):
    """lists = {backend: [model ids the picker shows]}. Returns (notes, recs): notes["backend|id"] for each benchmarked id, and per backend
    the top three by strength among the ids shown (so a recommendation is always something you can actually pick right now)."""
    notes, recs, rt = {}, {}, routers()
    for b, ids in lists.items():
        src = SRC.get(b)
        if not src:
            continue
        found = []
        for mid in ids:
            r = find(src, mid)
            if not r:
                continue
            m = metrics(r)
            if m["overall"] is None:
                continue
            is_rt = (r.get("source"), r.get("model")) in rt
            notes[b + "|" + mid] = describe(r, m, is_rt)
            found.append((mid, r, m, is_rt))
        recs[b] = _recs(found)
    return notes, recs


def pick_for(task_id, backend, recs):
    """The bench's top two for what a task preset is for (coding, reasoning, speed, pictures, overall)."""
    k = TASK_METRIC.get(task_id, "overall")
    return [dict(x, metric=k) for x in (recs.get(backend) or {}).get(k, [])[:2]]
