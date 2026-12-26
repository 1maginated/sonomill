import json
import os
import time
import urllib.request
from collections import deque
import common as c

ID = "server_power"
TITLE = "Power and thermals"
ORDER = 21
TTL = 5
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "server", "performance", "side", "zap"

URL = "http://127.0.0.1:8085/data.json"
HIST = deque(maxlen=720)  # about an hour at one sample per 5 s while the page is open

SETUP = ("No reading. Register and start it once from an Administrator PowerShell: "
         "powershell -ExecutionPolicy Bypass -File \"%s\" "
         "(it needs admin to read CPU power; it listens on 127.0.0.1:8085 only)." % (c.NAV / "contrib" / "windows" / "Register-HwMonitorTask.ps1"))
# 26 Dec 2026: Docker and Linux were told to open an Administrator PowerShell
NO_SENSORS = "CPU temperature, power and fan speed are read on Windows only, so there are none here."
_UNIT = {"B/s": 1, "KB/s": 1e3, "MB/s": 1e6, "GB/s": 1e9}


def _walk(n, path, out):
    name = n.get("Text", "")
    p = path + [name]
    if n.get("SensorId"):
        out.append((n["SensorId"], name, n.get("Value"), p))
    for ch in n.get("Children") or []:
        _walk(ch, p, out)


def _num(v):
    try:
        return float(str(v).split()[0].replace(",", "."))
    except Exception:
        return None


def _bps(v):
    try:
        n, u = str(v).split()[:2]
        return float(n.replace(",", ".")) * _UNIT.get(u, 1)
    except Exception:
        return None


def _rate(bps):
    if bps is None:
        return "n/a"
    if bps < 1e3:
        return "%d B/s" % round(bps)
    return ("%.1f kB/s" % (bps / 1e3)) if bps < 1e6 else ("%.1f MB/s" % (bps / 1e6))


def _fetch():
    """The LibreHardwareMonitor sensor list [(id, name, value, path)], or None when it does not answer."""
    try:
        with urllib.request.urlopen(URL, timeout=3) as r:
            data = json.load(r)
    except Exception:
        return None
    sensors = []
    _walk(data, [], sensors)
    return sensors


def _of(sensors, kind):
    return [(nm, _num(v), sid) for sid, nm, v, p in sensors if "/%s/" % kind in sid.lower() and _num(v) is not None]


def _net(sensors):
    dn = [_bps(v) for sid, nm, v, p in sensors if "/throughput/" in sid.lower() and "download" in nm.lower()]
    upl = [_bps(v) for sid, nm, v, p in sensors if "/throughput/" in sid.lower() and "upload" in nm.lower()]
    tot = lambda xs: sum(x for x in xs if x is not None) if any(x is not None for x in xs) else None
    return tot(dn), tot(upl)


def get():
    """Power and thermals. The layout is the same whether or not the sensors answer: the same stat rows, with "n/a" for what is missing (plan 9.1)."""
    sensors = _fetch()
    alerts, status, note = [], "ok", None
    watts, pkg_name = None, "CPU package"
    power, temps, fans, down, up = [], [], [], None, None
    summary = "no reading"
    if sensors is None:
        status, summary, note = "info", "sensors off", SETUP if os.name == "nt" else NO_SENSORS
    else:
        power, temps, fans = _of(sensors, "power"), _of(sensors, "temperature"), _of(sensors, "fan")
        down, up = _net(sensors)
        if not power:
            status, summary = "warn", "running but no power sensors"
            alerts.append({"level": "warn", "text": "LibreHardwareMonitor answers but lists no power sensors (probably started without admin rights)"})
            note = "Restart it through the 'Navidrome HW Monitor' task (runs with highest privileges)."
        else:
            pkg = next((x for x in power if "package" in x[0].lower()), None) or power[0]
            pkg_name, watts = pkg[0], pkg[1]
            summary = "%.1f W" % watts if watts is not None else "no reading"

    now = time.time()
    if watts is not None and (not HIST or now - HIST[-1][0] >= 4):
        HIST.append((now, watts))
    vals = [w for t, w in HIST if now - t <= 3600] if watts is not None else []

    items = [c.stat("CPU package", "%.1f W" % watts if watts is not None else "n/a", pkg_name if watts is not None else None),
             c.stat("Last hour avg", "%.1f W" % (sum(vals) / len(vals)) if vals else "n/a", "%d samples while this page was open" % len(vals) if vals else None),
             c.stat("Last hour peak", "%.1f W" % max(vals) if vals else "n/a"),
             c.stat("Last hour low", "%.1f W" % min(vals) if vals else "n/a")]
    hot = max(temps, key=lambda x: x[1]) if temps else None
    top_fan = max(fans, key=lambda x: x[1]) if fans else None
    thermals = [c.stat("Hottest", "%.0f C" % hot[1] if hot else "n/a", hot[0] if hot else None),
                c.stat("Fan speed", "%.0f rpm" % top_fan[1] if top_fan else "n/a",
                       ("%s (%d fan sensor%s)" % (top_fan[0], len(fans), "" if len(fans) == 1 else "s")) if top_fan else None),
                c.stat("Download", _rate(down)), c.stat("Upload", _rate(up))]
    others = [x for x in power if x[0] != pkg_name]
    rows = [[x[0], "%.1f" % x[1]] for x in others[:12]] or [["n/a", "n/a"]]
    blocks = [{"type": "stats", "items": items}, {"type": "stats", "items": thermals},
              {"type": "table", "title": "All power sensors", "cols": ["Sensor", "Watts"], "rows": rows, "collapse": True},
              {"type": "text", "text": note or "CPU package power only: it excludes fans, drives, RAM and the power supply's losses, so wall power is higher. "
                                                "History fills only while a dashboard page is open."}]
    return {"status": status, "summary": summary, "alerts": alerts, "blocks": blocks}


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def _read():
    sensors = _fetch()
    if sensors is None:
        return {"on": False}
    power, temps = _of(sensors, "power"), _of(sensors, "temperature")
    pkg = next((x for x in power if "package" in x[0].lower()), None) or (power[0] if power else None)
    hot = max(temps, key=lambda x: x[1]) if temps else None
    down, up = _net(sensors)
    return {"on": True, "has_power": bool(power), "watts": pkg[1] if pkg else None, "hot": (hot[0], hot[1]) if hot else None, "down": down, "up": up}


def feed():
    import feedkit as fk
    s = fk.bg("server_power.read", _read, 15)
    if not s:
        return {}
    alerts = []
    if s["on"] and not s["has_power"]:
        alerts.append({"key": "lhm-no-power", "level": "warn", "link": "#/server",
                       "text": "LibreHardwareMonitor answers but lists no power sensors (probably started without admin rights)"})
    return {"alerts": alerts, "metrics": {"sensors_on": s["on"], "cpu_package_w": s.get("watts"), "temp_max_c": s["hot"][1] if s.get("hot") else None,
                                          "temp_max_name": s["hot"][0] if s.get("hot") else None, "net_down_bps": s.get("down"), "net_up_bps": s.get("up")}}
