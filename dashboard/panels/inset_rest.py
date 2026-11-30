import json, os, re, time
import common as c

ID = "inset_rest"
TITLE = "Covers: inset pass over the other 1,698 (server / laptop / cloud lanes)"
ORDER = 12
TTL = 20
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "workbench", "covers", "main", "image"   # UI-01 (20 Nov 2026): trial panels live on the Workbench
SEGMENT = "Inset pass"

ANS = c.COVERS / "inset-local-rest-answers.json"
VER = c.COVERS / "inset-local-rest.json"
LOG = c.NAV / "inset-split-run.out.txt"   # stdout of covers-inset-split.py (30 Oct); older runs: inset-rest-run2.out.txt
MODEL = "qwen3.6-35b-a3b"


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _dur(s):
    s = int(s)
    return "%dh %02dm" % (s // 3600, (s % 3600) // 60) if s >= 3600 else "%d min" % max(1, s // 60)



def _lanes():
    """Per-lane activity from the latest launch in inset-split-run.out.txt."""
    try:
        lines = open(LOG, encoding="utf-8", errors="replace").read().splitlines()
    except Exception:
        return [c.stat("Lanes", "no log", None, "bad")]
    start = 0
    for n, l in enumerate(lines):
        if "launch ====" in l:
            start = n
    seg = lines[start:]
    t = time.localtime()
    nowsec = t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec
    out = []
    for lane in ("server", "laptop", "cloud"):
        done = [l for l in seg if re.match(r"\d\d:\d\d:\d\d %s \d+/\d+ " % lane, l)]
        state = [l for l in seg if re.match(r"(\d\d:\d\d:\d\d )?%s lane" % lane, l)]
        last_state = state[-1][:110] if state else ""
        ago = None
        if done:
            try:
                tt = time.strptime(done[-1][:8], "%H:%M:%S")
                ago = nowsec - (tt.tm_hour * 3600 + tt.tm_min * 60 + tt.tm_sec)
                if ago < 0:
                    ago += 86400
            except Exception:
                ago = None
        active = ago is not None and ago < 300
        off = "OFF" in last_state or "ended" in last_state
        sub = ("last answer " + c.ago(ago) if ago is not None else "no answers yet") + ((" | " + last_state) if last_state else "")
        out.append(c.stat(lane + " lane", "%d covers" % len(done), sub, None if active else ("bad" if off else None)))
    return out


def get():
    ans, ver = _load(ANS), _load(VER)
    total = 1698
    good, bad, secs = 0, 0, []
    for i, d in ans.items():
        x = d.get(MODEL) if isinstance(d, dict) else None
        if not x:
            continue
        if x.get("layout") == "error":
            bad += 1
        else:
            good += 1
            if x.get("secs"):
                secs.append(x["secs"])
    left = max(0, total - good)
    per = sorted(secs[-50:])[len(secs[-50:]) // 2] if secs else 29
    counts = {}
    for v in ver.values():
        k = v.get("verdict") if isinstance(v, dict) else None
        counts[k] = counts.get(k, 0) + 1
    try:
        age = time.time() - os.path.getmtime(LOG)
        last = c.read_lines(LOG)[-1] if c.read_lines(LOG) else ""
    except Exception:
        age, last = None, ""
    lanes = _lanes()
    stopped = os.path.exists(c.COVERS / "STOP-inset-rest")
    running = age is not None and age < 900 and not stopped
    state = "stopped (STOP-inset-rest)" if stopped else ("running" if running else "not running (start covers-inset-rest.py run)")
    blocks = [
        {"type": "stats", "title": "Progress", "items": [
            c.stat("Real verdicts", "%d / %d" % (good, total), "~" + _dur(left * per) + " of runtime left (about %ds each; quiet window 2-5 AM, pauses while the pipeline runs)" % per),
            c.stat("Failed (retried on next run)", bad, None, "bad" if bad > 100 else None),
            c.stat("Status", state, c.ago(age) if age is not None else None, None if running else "bad")]},
        {"type": "bars", "items": [{"label": "answered", "value": good, "max": total, "text": "%d of %d" % (good, total)}]},
        {"type": "stats", "title": "Verdicts so far", "items": [c.stat(k or "none", v, None) for k, v in sorted(counts.items(), key=lambda kv: str(kv[0]))]},
        {"type": "stats", "title": "Lanes (this run)", "items": lanes},
        {"type": "text", "text": "Last log line: " + last},
    ]
    alerts = []
    if bad > 100:
        alerts.append("%d covers still have an error answer and are waiting for the run to retry them" % bad)
    return {"status": "ok" if running else "warn", "summary": "%d of %d covers judged, %s" % (good, total, state), "blocks": blocks, "alerts": alerts}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import re, feedkit as fk
    res = fk.sync("inset_rest.get", get, 20)
    out = {"alerts": fk.alerts_from(ID, res, "#/workbench/covers"), "tasks": []}
    vs, stt = fk.find_stat(res, "Real verdicts"), fk.find_stat(res, "Status")
    if vs and stt and str(stt.get("value", "")).startswith("running"):
        m = re.match(r"\s*(\d+)\s*/\s*(\d+)", str(vs.get("value", "")))
        left = re.search(r"~([^ ]+(?: \d+m| min)?) of runtime left", str(vs.get("sub") or ""))
        out["tasks"].append(fk.task("covers-inset", "Covers inset pass", "navidrome", "running", int(m.group(1)) if m else None, int(m.group(2)) if m else None,
                                    "~" + left.group(1) if left else None, "server, laptop and cloud lanes", "#/workbench/covers"))
    return out
