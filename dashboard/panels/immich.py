import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json
import urllib.request
import urllib.error

import common as c

ID = "immich"
TITLE = "Immich"
ORDER = 12
TTL = 60

# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "immich", "overview", "hero", "image"

BASE = "http://127.0.0.1:2283"
KEY_FILE = str(_sp.NAV / r"immich.key")
TIMEOUT = 10


def _get_key():
    try:
        import sonokeys                                  # 2 Dec 2026: Settings > Services and keys, or the older immich.key
        return sonokeys.get("immich_api_key") or None
    except Exception:
        return None


def _get(path):
    key = _get_key()
    if not key:
        raise RuntimeError("API key not found")
    req = urllib.request.Request(BASE + path, headers={"x-api-key": key})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _fmt_bytes(n):
    if n is None:
        return "?"
    n = float(n)
    if n >= 1e12:
        return f"{n / 1e12:.2f} TB"
    elif n >= 1e9:
        return f"{n / 1e9:.1f} GB"
    elif n >= 1e6:
        return f"{n / 1e6:.1f} MB"
    else:
        return f"{n:.0f} B"


def get():
    alerts = []
    status = "ok"

    try:
        about = _get("/api/server/about")
    except Exception:
        about = {}

    try:
        storage = _get("/api/server/storage")
    except Exception:
        storage = {}

    try:
        stats = _get("/api/server/statistics")
    except Exception:
        stats = {}

    try:
        jobs = _get("/api/jobs")
    except Exception:
        jobs = {}

    # Check if API is reachable
    api_ok = bool(about) or bool(storage) or bool(stats) or bool(jobs)
    if not api_ok:
        return {
            "status": "bad",
            "summary": "Immich API not answering",
            "alerts": [{"level": "bad", "text": "Immich API not answering on 127.0.0.1:2283"}],
            "blocks": [{"type": "text", "text": "Immich API is not responding.", "tone": "bad"}],
        }

    # Extract data
    photos = stats.get("photos", 0)
    videos = stats.get("videos", 0)
    usage_bytes = stats.get("usage", 0)

    disk_available_raw = storage.get("diskAvailableRaw")
    disk_size_raw = storage.get("diskSizeRaw")
    disk_use_raw = storage.get("diskUseRaw")
    disk_usage_pct = storage.get("diskUsagePercentage")

    version = about.get("version", "unknown")

    # Disk free percentage
    disk_free_pct = None
    if disk_size_raw and disk_available_raw is not None:
        disk_free_pct = (disk_available_raw / disk_size_raw) * 100

    # Check disk warning
    if disk_free_pct is not None and disk_free_pct < 10:
        status = "warn"
        alerts.append({"level": "warn", "text": f"Disk free is under 10% ({disk_free_pct:.1f}%)"})

    # Build stats block
    stat_items = [
        {"label": "Photos", "value": f"{photos:,}"},
        {"label": "Videos", "value": f"{videos:,}"},
        {"label": "Library size", "value": _fmt_bytes(usage_bytes)},
    ]

    if disk_available_raw is not None:
        disk_free_str = _fmt_bytes(disk_available_raw)
        disk_total_str = _fmt_bytes(disk_size_raw) if disk_size_raw else "?"
        tone = "warn" if (disk_free_pct is not None and disk_free_pct < 10) else None
        stat_items.append({
            "label": "Disk free",
            "value": disk_free_str,
            "sub": f"of {disk_total_str}",
            "tone": tone,
        })

    blocks = [{"type": "stats", "items": stat_items}]

    # Bars block for disk used vs size
    if disk_size_raw and disk_use_raw is not None:
        blocks.append({
            "type": "bars",
            "items": [
                {
                    "label": "Disk used",
                    "value": disk_use_raw,
                    "max": disk_size_raw,
                    "text": f"{disk_usage_pct:.1f}%" if disk_usage_pct is not None else "",
                }
            ],
        })

    # KV block: version + job queues
    kv_items = [["Server version", version]]

    # Process job queues
    queue_data = {}
    if isinstance(jobs, dict):
        for qname, qinfo in jobs.items():
            if not isinstance(qinfo, dict):
                continue
            job_counts = qinfo.get("jobCounts", {})
            if not isinstance(job_counts, dict):
                job_counts = {}
            active = job_counts.get("active", 0)
            waiting = job_counts.get("waiting", 0)
            failed = job_counts.get("failed", 0)
            queue_data[qname] = {"active": active, "waiting": waiting, "failed": failed}

    # (the queues are listed once, in the table below; the duplicate key-value lines were removed in UI redesign phase 5)

    blocks.append({"type": "kv", "items": kv_items})

    # Table of every queue; idle ones are muted (UI redesign phase 3), busy and failed ones stay normal
    table_rows = []
    for qname in sorted(queue_data.keys()):
        q = queue_data[qname]
        idle = q["active"] == 0 and q["waiting"] == 0 and q["failed"] == 0
        cells = [qname, str(q["active"]), str(q["waiting"]), str(q["failed"])]
        table_rows.append([{"v": c, "dim": True} for c in cells] if idle else cells)
        if q["failed"] > 0:
            status = "warn" if status == "ok" else status
            alerts.append({"level": "warn", "text": f"Queue {qname} has {q['failed']} failed jobs"})

    if table_rows:
        blocks.append({
            "type": "table",
            "cols": ["Queue", "Active", "Waiting", "Failed"],
            "rows": table_rows,
        })

    blocks.append({"type": "line", "title": "Job queue depth", "source": {"history": ["immich_jobs"], "ranges": ["24h", "7d", "14d"]},
                   "names": {"immich_jobs": "Active and waiting"}, "unit": ""})

    # Summary
    queues_idle = all(q["active"] == 0 and q["waiting"] == 0 for q in queue_data.values())
    queue_txt = "queues idle" if queues_idle else "queues busy"
    summary = f"{photos:,} photos, {videos:,} videos, {queue_txt}"

    return {
        "status": status,
        "summary": summary,
        "alerts": alerts,
        "blocks": blocks,
    }


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import re, feedkit as fk
    if not _get_key():          # 8 Dec 2026 (PRE-13): no Immich set up on this install: nothing to probe, nothing to alert
        return {"alerts": [], "tasks": [], "metrics": {"immich_up": None}}
    res = fk.bg("immich.get", get, 30)
    if not res:
        return {}
    down = "not answering" in str(res.get("summary") or "")
    alerts = fk.alerts_from(ID, res, "#/immich", rename=[("not answering", "immich-down"), ("Disk free is under", "immich-disk-low")])
    for a in alerts:
        m = re.match(r"Queue (\S+) has", a["text"])
        if m:
            a["key"], a["link"] = "immich-queue-failed:" + m.group(1), "#/immich/jobs"
    q = {"active": 0, "waiting": 0, "failed": 0}
    disk = None
    for b in res.get("blocks") or []:
        if b.get("type") == "table" and (b.get("cols") or [""])[0] == "Queue":
            for r in b.get("rows") or []:
                q["active"] += fk.to_int(fk.cell(r[1])); q["waiting"] += fk.to_int(fk.cell(r[2])); q["failed"] += fk.to_int(fk.cell(r[3]))
        if b.get("type") == "bars":
            for i in b.get("items") or []:
                if i.get("label") == "Disk used" and i.get("max"):
                    disk = {"used_pct": round(100.0 * i["value"] / i["max"], 1)}
    free = fk.find_stat(res, "Disk free")
    if disk is not None and free:
        disk["free"], disk["total"] = free.get("value"), str(free.get("sub") or "").replace("of ", "")
    val = lambda label: (fk.find_stat(res, label) or {}).get("value")
    tasks = []
    if q["active"] or q["waiting"]:
        tasks.append(fk.task("immich-jobs", "Immich jobs", "immich", "running" if q["active"] else "waiting",
                             detail="%d active, %d waiting, %d failed" % (q["active"], q["waiting"], q["failed"]), link="#/immich/jobs"))
    return {"alerts": alerts, "tasks": tasks, "metrics": {"immich_up": not down, "immich_photos": fk.to_int(val("Photos")), "immich_videos": fk.to_int(val("Videos")),
                                                          "immich_library": val("Library size"), "immich_queue": q, "immich_disk": disk}}
