import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json
import time
import urllib.error
import urllib.request
from collections import deque
import common as c

ID = "laptop_power"
TITLE = "Laptop power and clocks (pizza)"
ORDER = 8
TTL = 5
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "server", "machines", "main", "zap"

LAPTOP = c.LAPTOP_IP   # 21 Nov 2026: from sonopaths (review item 3)
URL = "http://%s:8189/stats" % LAPTOP
HIST = deque(maxlen=720)   # (time, gpu_w, cpu_w, batt_w): about an hour at one sample per 5 s while a dashboard page is open


def _switch_on():
    """Same switch as the Laptop link panel: when it is off, the laptop is not contacted at all."""
    try:
        import sys
        if str(_sp.NAV) not in sys.path:
            sys.path.append(str(_sp.NAV))
        import laptop_switch as LS
        return bool(LS.enabled())
    except Exception:
        return True


def _fetch():
    """Returns (data, problem). problem is None, 'old' (agent has no /stats yet) or a short reason."""
    try:
        with urllib.request.urlopen(URL, timeout=4) as r:
            return json.loads(r.read().decode("utf-8", errors="replace")), None
    except urllib.error.HTTPError as e:
        return None, "old" if e.code == 404 else "agent answered HTTP %s" % e.code
    except Exception as e:
        return None, "no answer (%s)" % type(e).__name__


def _f(v, fmt="%.1f", unit=""):
    return (fmt % v + unit) if isinstance(v, (int, float)) else "-"


def _lhm_pick(lhm, kind, *words):
    """First LibreHardwareMonitor sensor whose id contains /kind/ and whose name contains every word."""
    for s in lhm or []:
        sid, nm = (s.get("id") or "").lower(), (s.get("name") or "").lower()
        if "/%s/" % kind in sid and all(w in nm for w in words):
            return s
    return None


def get():
    if not _switch_on():
        return {"status": "info", "summary": "laptop switched off", "alerts": [],
                "blocks": [{"type": "text", "text": "The laptop switch is off, so the laptop is not being contacted."}]}
    d, problem = _fetch()
    if problem == "old":
        return {"status": "info", "summary": "laptop agent needs the new version", "alerts": [],
                "blocks": [{"type": "text", "text": "The agent on the laptop does not have the /stats page yet. Copy C:\\navidrome\\laptop-helper\\laptop-agent-v2.py "
                                                    "to the laptop's helper folder and restart the agent (on the laptop: Start-ScheduledTask 'Cover Helper Power Sync' after stopping the old "
                                                    "agent on port 8189). Nothing else needs to change. Do this when no laptop benchmark is running, because the gate reads the agent too."}]}
    if problem:
        return {"status": "info", "summary": "laptop " + problem, "alerts": [],
                "blocks": [{"type": "text", "text": "No reading. The agent only runs while the laptop is on AC power and awake."}]}

    gpu = d.get("gpu") or {}
    cpu = d.get("cpu") or {}
    clk = cpu.get("clocks") or {}
    bat = d.get("battery") or {}
    lhm = d.get("lhm")
    alerts, status = [], "ok"

    cpu_w_s = _lhm_pick(lhm, "power", "package") or _lhm_pick(lhm, "power", "cpu")
    cpu_w = c._num(cpu_w_s.get("value")) if cpu_w_s and hasattr(c, "_num") else None
    if cpu_w_s and cpu_w is None:
        try:
            cpu_w = float(str(cpu_w_s.get("value")).split()[0].replace(",", "."))
        except Exception:
            cpu_w = None
    gpu_w = gpu.get("power_w")
    batt_w = bat.get("discharge_w") if bat.get("discharging") else None
    now = time.time()
    if not HIST or now - HIST[-1][0] >= 4:
        HIST.append((now, gpu_w, cpu_w, batt_w))
    hist = [h for h in HIST if now - h[0] <= 3600]

    # ---- GPU ----
    thr = gpu.get("throttle")
    limit = gpu.get("power_limit_w")
    serious = [t for t in (thr or []) if "thermal" in t or "hardware" in t]     # a software power cap under load is normal, so it is shown but does not raise a warning
    g_tone = "warn" if serious else None
    if serious:
        status = "warn"
        alerts.append({"level": "warn", "text": "GPU is being held back: " + ", ".join(serious)})
    temp = gpu.get("temp_c")
    if isinstance(temp, (int, float)) and temp > 85:
        status = "warn"
        alerts.append({"level": "warn", "text": "GPU temperature high: %.0f C" % temp})
    gpu_items = [
        c.stat("GPU power", _f(gpu_w, "%.1f", " W"), ("limit %s W" % _f(limit, "%.0f")) if limit else None, g_tone),
        c.stat("GPU core clock", _f(gpu.get("sm_mhz"), "%.0f", " MHz"), ("max %s MHz" % _f(gpu.get("sm_max_mhz"), "%.0f")) if gpu.get("sm_max_mhz") else None),
        c.stat("GPU memory clock", _f(gpu.get("mem_mhz"), "%.0f", " MHz"), ("max %s MHz" % _f(gpu.get("mem_max_mhz"), "%.0f")) if gpu.get("mem_max_mhz") else None),
        c.stat("GPU fan", _f(gpu.get("fan_pct"), "%.0f", " %") if gpu.get("fan_pct") is not None else "not reported",
               "laptop fans are often controlled by the firmware and read as not reported" if gpu.get("fan_pct") is None else None),
    ]
    gpu_items2 = [
        c.stat("GPU state", gpu.get("pstate") or "-", "P0 is full speed, P8 is idle"),
        c.stat("GPU temperature", _f(temp, "%.0f", " C")),
        c.stat("GPU load", _f(gpu.get("util_pct"), "%.0f", " %"), "memory controller %s %%" % _f(gpu.get("mem_util_pct"), "%.0f")),
        c.stat("Limited by", ", ".join(thr) if thr else ("nothing" if thr == [] else "not reported"), None, g_tone),
    ]

    # ---- CPU ----
    cpu_items = [
        c.stat("CPU clock (avg)", _f(clk.get("mhz_avg"), "%.0f", " MHz"), ("base %s MHz, fastest core %s MHz" % (_f(clk.get("mhz_base"), "%.0f"), _f(clk.get("mhz_top_core"), "%.0f"))) if clk else None),
        c.stat("CPU package", _f(cpu_w, "%.1f", " W") if cpu_w is not None else "needs LibreHardwareMonitor",
               None if cpu_w is not None else "optional, see the note below"),
    ]
    ct = _lhm_pick(lhm, "temperature", "cpu", "package") or _lhm_pick(lhm, "temperature", "cpu")
    if ct:
        try:
            cpu_items.append(c.stat("CPU temperature", "%.0f C" % float(str(ct.get("value")).split()[0].replace(",", ".")), ct.get("name")))
        except Exception:
            pass
    if clk.get("mhz_limit") and clk.get("mhz_base") and clk["mhz_limit"] < clk["mhz_base"]:
        cpu_items.append(c.stat("Clock cap", "%s MHz" % clk["mhz_limit"], "Windows is limiting the CPU below its base clock", "warn"))
        status = "warn"

    # ---- battery / whole-laptop draw ----
    bat_items = []
    if bat:
        if bat.get("discharging"):
            bat_items.append(c.stat("Laptop draw (battery)", _f(bat.get("discharge_w"), "%.1f", " W"), "whole laptop, read from the battery"))
        elif bat.get("charging"):
            bat_items.append(c.stat("Battery charging", _f(bat.get("charge_w"), "%.1f", " W"), "on AC: wall draw is not measurable from the laptop"))
        else:
            bat_items.append(c.stat("Battery", "idle", "on AC and full"))
        if bat.get("volts") is not None:
            bat_items.append(c.stat("Battery voltage", _f(bat.get("volts"), "%.2f", " V")))
    else:
        bat_items.append(c.stat("Battery", "no reading", "this laptop does not expose battery watts"))
    if d.get("battery_pct") is not None:
        bat_items.append(c.stat("Charge", "%s %%" % d["battery_pct"], "AC" if d.get("ac") else "on battery"))

    blocks = [{"type": "stats", "items": gpu_items}, {"type": "stats", "items": gpu_items2},
              {"type": "stats", "items": cpu_items}, {"type": "stats", "items": bat_items}]

    # ---- last hour ----
    gw = [h[1] for h in hist if h[1] is not None]
    if gw:
        blocks.append({"type": "stats", "items": [
            c.stat("GPU watts, hour avg", "%.1f W" % (sum(gw) / len(gw)), "%d samples while this page was open" % len(gw)),
            c.stat("GPU watts, hour peak", "%.1f W" % max(gw)),
            c.stat("GPU watts, hour low", "%.1f W" % min(gw))]})
    if lhm:
        rows = []
        for s in lhm[:40]:
            v = s.get("value")
            rows.append([s.get("name") or s.get("id"), "-" if v is None else str(v)])
        blocks.append({"type": "table", "title": "All LibreHardwareMonitor sensors on the laptop (power, temperature, clock, fan)", "cols": ["Sensor", "Value"], "rows": rows})
    notes = ("GPU numbers come from nvidia-smi on the laptop. CPU clocks come from Windows and often show the base clock instead of the real boost clock. "
             "Whole-laptop watts exist only on battery. For CPU package watts, temperature and fan speed, run LibreHardwareMonitor on the laptop as administrator "
             "with its web server on port 8085; until then those rows say so. History fills only while a dashboard page is open.")
    if lhm is None:
        notes = "LibreHardwareMonitor is not answering on the laptop. " + notes
    blocks.append({"type": "text", "text": notes})

    parts = []
    if gpu_w is not None:
        parts.append("GPU %.0f W" % gpu_w)
    if cpu_w is not None:
        parts.append("CPU %.0f W" % cpu_w)
    if batt_w:
        parts.append("laptop %.0f W" % batt_w)
    if gpu.get("sm_mhz") is not None:
        parts.append("%.0f MHz" % gpu["sm_mhz"])
    return {"status": status, "summary": ", ".join(parts) or "no readings", "alerts": alerts, "blocks": blocks}
