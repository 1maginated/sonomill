import shutil
import os
import subprocess
import time
from datetime import datetime, timezone
import common as c

ID = "serverhealth"
TITLE = "Server health"
ORDER = 6
TTL = 20

# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "server", "performance", "hero", "gauge"

import serverdata as sd

from sonomill.models import inram

_gather = sd.gather      # one 15 s cache shared with server_storage (UI redesign phase 5)


def _ram_look():
    """Which AI model fills the memory and which job uses it, from the last look. Asked for only while memory is high."""
    import feedkit as fk
    return fk.bg("serverhealth.models", inram.seen, 60, wait=0)


def get():
    alerts = []
    status = "ok"

    def _worse(current, new):
        order = {"ok": 0, "info": 1, "warn": 2, "bad": 3}
        return new if order.get(new, 0) > order.get(current, 0) else current

    data = _gather()

    # CPU
    cpu = data["cpu"]
    if cpu is not None and cpu > 90:
        status = _worse(status, "warn")
        alerts.append({"level": "warn", "text": f"CPU load high: {cpu:.0f}%"})

    # RAM
    ram_total_kb = data["ram_total_kb"]
    ram_free_kb = data["ram_free_kb"]
    ram_used_pct = None
    ram_used_gb = None
    ram_total_gb = None
    if ram_total_kb and ram_free_kb is not None and ram_total_kb > 0:
        ram_used_kb = ram_total_kb - ram_free_kb
        ram_used_pct = (ram_used_kb / ram_total_kb) * 100
        ram_used_gb = ram_used_kb / (1024 * 1024)
        ram_total_gb = ram_total_kb / (1024 * 1024)
        if ram_used_pct > 90:
            level, text = inram.words((ram_used_pct, ram_used_gb, ram_total_gb), _ram_look())
            status = _worse(status, level)
            alerts.append({"level": level, "text": text})

    # Containers
    containers = data["containers"]
    n_total = len(containers)
    n_up = sum(1 for ct in containers if ct["status"].startswith("Up"))
    for ct in containers:
        st = ct["status"]
        if not st.startswith("Up"):
            status = _worse(status, "bad")
            alerts.append({"level": "bad", "text": f"Container {ct['name']} not up: {st}"})
        elif "(unhealthy)" in st:
            status = _worse(status, "warn")
            alerts.append({"level": "warn", "text": f"Container {ct['name']} unhealthy: {st}"})

    if data["docker_ok"] is False and sd.docker_used(containers):          # None = no docker command here (PRE-14)
        status = _worse(status, "warn")
        alerts.append({"level": "warn", "text": "Docker not available or failed to query"})

    # Disks: the thresholds moved here from the retired system panel (C: 15 GB, D: 50 GB)
    for d in data["disks"]:
        floor, free_gb = sd.LOW_GB.get(d["drive"][0]), d["free"] / 1e9
        if floor is not None and free_gb < floor:
            status = _worse(status, "warn")
            alerts.append({"level": "warn", "text": f"{d['drive'][0]}: has only {free_gb:.0f} GB free"})

    # Services
    for svc in data["services"]:
        if not svc["open"]:
            level = svc["alert_level"]
            if level:
                status = _worse(status, level)
                alerts.append({"level": level, "text": f"{svc['name']} port {svc['port']} closed"})

    # Build stats block
    items = []
    if cpu is not None:
        tone = "warn" if cpu > 90 else None
        items.append(c.stat("CPU", f"{cpu:.0f}%", tone=tone))
    else:
        items.append(c.stat("CPU", "n/a", tone="warn"))

    if ram_used_pct is not None:
        tone = "warn" if ram_used_pct > 90 else None
        sub = f"{ram_used_gb:.1f} of {ram_total_gb:.1f} GB"
        items.append(c.stat("RAM", f"{ram_used_pct:.0f}%", sub=sub, tone=tone))
    else:
        items.append(c.stat("RAM", "n/a", tone="warn"))

    if data["uptime_str"]:
        items.append(c.stat("Uptime", data["uptime_str"]))
    else:
        items.append(c.stat("Uptime", "n/a"))

    items.append(c.stat("Containers", f"{n_up} of {n_total}"))

    # Rings (phase 5): the three gauges of Server > Performance. The services, containers and disk tables moved to server_storage.
    # 15 Dec 2026 (roadmap 44d): the third ring is the music library's disk, on every OS (it was the D: drive, empty off Windows).
    dd = data.get("music_disk") or next((d for d in data["disks"] if d["drive"][0] == "D"), None)
    d_pct = (100.0 * dd["used"] / dd["total"]) if dd and dd["total"] else None
    rings = [
        {"label": "CPU", "value": cpu, "max": 100, "text": f"{cpu:.0f}%" if cpu is not None else None},
        {"label": "RAM", "value": ram_used_pct, "max": 100, "text": f"{ram_used_pct:.0f}%" if ram_used_pct is not None else None,
         "sub": f"{ram_used_gb:.1f} of {ram_total_gb:.1f} GB" if ram_total_gb else ""},
        {"label": "Music disk", "value": d_pct, "max": 100, "text": f"{d_pct:.0f}%" if d_pct is not None else None,
         "sub": f"{(dd['free'] / 1e9):.0f} GB free" if dd else ""},
    ]
    blocks = [
        {"type": "stats", "items": items},
        {"type": "ring", "items": rings},
    ]

    # Summary
    cpu_s = f"{cpu:.0f}%" if cpu is not None else "n/a"
    ram_s = f"{ram_used_pct:.0f}%" if ram_used_pct is not None else "n/a"
    up_s = f"{n_up} of {n_total}"
    up_time = data["uptime_str"] or "n/a"
    summary = f"CPU {cpu_s}, RAM {ram_s}, {up_s} containers up, up {up_time}"

    return {
        "status": status,
        "summary": summary,
        "alerts": alerts,
        "blocks": blocks,
    }


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def stability_alert():
    """A warning from digest\\boot-check.json 'stability' (written by boot-check.ps1 after each boot, 20 Nov 2026): unclean stops,
    blue screens or SATA resets in the last 7 days point at the hardware issue in report section 7 issue 23. None when clean."""
    import json
    try:   # boot-check.ps1 writes UTF-8 WITH a BOM (PowerShell 5 Set-Content), which common.read_json cannot parse
        b = json.loads((c.DIGEST / "boot-check.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        b = {}
    s = b.get("stability") or {}
    parts = []
    for key, label in (("unclean_7d", "unclean stop"), ("bluescreen_7d", "blue screen"), ("sata_reset_7d", "SATA reset")):
        n = int(s.get(key) or 0)
        if n:
            parts.append("%d %s%s" % (n, label, "s" if n != 1 else ""))
    if not parts:
        return None
    return {"key": "stability", "level": "warn", "link": "#/server",
            "text": "Last 7 days: %s (checked at boot %s). See report issue 23." % (", ".join(parts), str(b.get("boot", ""))[:16].replace("T", " "))}


def _feed_checks():
    """21 Nov 2026: data feeds that failed silently on 20 Nov (listen receiver, Now Playing poll, Navidrome DB backup), plus the
    Google Drive backup and scheduled-task results. The checks live in C:\\navidrome\\feedhealth.py so morning-check.py uses the
    same rules. Redesign (21 Nov 2026): every row is returned, passing ones too, so the dashboard can show what is safe, not
    only what failed."""
    import sys
    if str(c.NAV) not in sys.path:
        sys.path.append(str(c.NAV))
    try:
        from sonomill.ops import feedhealth
        return feedhealth.check()
    except Exception as e:
        return [{"key": "feed:error", "name": "feed checks", "level": "warn", "text": "Feed check failed: %s" % e}]


def _backup_info():
    """2 Dec 2026: Sonomill's own backup (backup.py) for System > Backups. Never contains the password or a full address."""
    import sys
    if str(c.NAV) not in sys.path:
        sys.path.append(str(c.NAV))
    try:
        from sonomill.ops import backup, resticget
        st = backup.read_status()
        repo, local = backup.repository()
        keep = {k: (st or {}).get(k) for k in ("ts", "ok", "off", "message", "snapshot", "snapshots", "files", "total_bytes",
                                               "added_bytes", "duration_s", "checked", "check_ok", "covers", "music")}
        # restic_get: what "Get it" would fetch. Nothing that moves while it does, so the card isn't redrawn under the press.
        offer = {k: v for k, v in resticget.status().items() if k in ("can_get", "version", "project", "mb")}
        return dict(keep, ran=st is not None, repository=backup.mask_repo(repo), local_only=local, restic=bool(backup.restic_bin()),
                    restic_get=offer)
    except Exception as e:
        return {"ran": False, "error": str(e)[:160]}


def _stability_row(alert):
    if alert:
        return {"key": "stability", "name": "Hardware stability", "level": "warn", "text": alert["text"]}
    return {"key": "stability", "name": "Hardware stability", "level": "ok",
            "text": "No unclean stops, blue screens or SATA resets in the last 7 days"}


def _probe_services():
    out = []
    for name, host, port, level in sd.services():          # 8 Dec 2026 (PRE-01): this install's addresses, not the owner's
        t0 = time.time()
        up = c.port_open(host, port, timeout=0.5)
        out.append({"name": name, "host": host, "port": port, "open": up, "level": level,
                    "ms": round((time.time() - t0) * 1000) if up else None})
    return out


def _docker_list():
    try:
        r = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}|{{.Status}}"], capture_output=True, text=True, timeout=15, creationflags=(0x08000000 if os.name == "nt" else 0))
        return {"ok": r.returncode == 0, "rows": [l.strip().split("|", 1) for l in r.stdout.splitlines() if "|" in l]}
    except FileNotFoundError:   # 8 Dec 2026 (PRE-14): no docker command (pipx install, or inside the dashboard container): not a fault
        return {"ok": None, "rows": []}
    except Exception:
        return {"ok": False, "rows": []}


HIGH_HOLD_S = 300
_high = {}   # name -> {"since": first time over the high mark, "open": alert currently open}


def _sustained(name, value, high, low, now=None):
    """True while `value` has been over `high` for HIGH_HOLD_S; once open, stays True until it drops under `low`."""
    now = time.time() if now is None else now
    st = _high.setdefault(name, {"since": None, "open": False})
    if value is None:          # no reading this time: no alert text to show, keep the state for the next reading
        return False
    if st["open"]:
        if value < low:
            st.update(since=None, open=False)
        return st["open"]
    if value > high:
        if st["since"] is None:
            st["since"] = now
        if now - st["since"] >= HIGH_HOLD_S:
            st["open"] = True
    else:
        st["since"] = None
    return st["open"]


def feed():
    import feedkit as fk
    cpu, rm, up = fk.cpu_pct(), fk.ram(), fk.uptime_s()                    # ctypes, no PowerShell (plan 13.2)
    svc = fk.bg("serverhealth.svc", _probe_services, 10) or []
    dk = fk.bg("serverhealth.docker", _docker_list, 45) or {"ok": None, "rows": []}
    alerts, services = [], []
    for s in svc:
        if s["open"]:
            state, tone = "up", "ok"
        elif s["level"] is None:
            state, tone = "stopped", "muted"                              # ComfyUI: normally stopped, never an alert
        else:
            state, tone = "down", s["level"]
            if s["name"] == "Navidrome":
                alerts.append({"key": "nav-down", "level": "bad", "link": "#/navidrome",
                               "text": "Navidrome does not answer at %s:%s" % (s.get("host") or "127.0.0.1", s["port"])})
            else:
                alerts.append({"key": "svc-down:" + s["name"], "level": s["level"], "text": "%s port %s closed" % (s["name"], s["port"]), "link": "#/server/services"})
        services.append({"name": s["name"], "port": s["port"], "state": state, "tone": tone, "ms": s["ms"], "path": None})
    # 24 Nov 2026 (top-20 item 5): RAM and CPU alerts opened 50 and 8 times in 3 days on brief peaks over 90%. An alert now opens
    # only after the value has stayed over 90% for HIGH_HOLD_S, and stays open until it drops under 85%.
    if _sustained("cpu", cpu, 90, 85):
        alerts.append({"key": "cpu-high", "level": "warn", "text": "CPU load high: %.0f%% (over 90%% for 5 min)" % cpu, "link": "#/server"})
    # 30 Dec 2026: the alert names the AI model behind it, and is only a note while a scheduled job uses that model. The look starts
    # when memory goes over the mark, so its answer is there when the alert opens.
    high = _sustained("ram", rm[0] if rm else None, 90, 85)
    look = _ram_look() if high or _high["ram"]["since"] else None
    if high:
        level, text = inram.words(rm, look, " (over 90% for 5 min)")
        alerts.append({"key": "ram-high", "level": level, "text": text, "link": "#/server"})
    n_up = 0
    for name, status in dk["rows"]:
        if status.startswith("Up"):
            n_up += 1
            if "(unhealthy)" in status:
                alerts.append({"key": "container-unhealthy:" + name, "level": "warn", "text": "Container %s unhealthy: %s" % (name, status), "link": "#/server/services"})
        else:
            alerts.append({"key": "container-down:" + name, "level": "bad", "text": "Container %s not up: %s" % (name, status), "link": "#/server/services"})
    for letter, floor in sd.LOW_GB.items():
        dsk = fk.disk(letter)
        if dsk and dsk["free_gb"] < floor:
            alerts.append({"key": "disk-low:" + letter, "level": "warn", "text": "%s: has only %.0f GB free" % (letter, dsk["free_gb"]), "link": "#/server/services"})
    if sd.docker_used(dk["rows"]) and dk["ok"] is False:
        alerts.append({"key": "docker-unavailable", "level": "warn", "text": "Docker not available or failed to query", "link": "#/server/services"})
    st = stability_alert()
    if st:
        alerts.append(st)
    checks = fk.bg("serverhealth.feeds", _feed_checks, 60) or []
    alerts.extend(dict(a, link=a.get("link") or "#/system/backups") for a in checks if a.get("level") in ("warn", "bad"))
    safety = [_stability_row(st)] + [{k: a.get(k) for k in ("key", "name", "level", "text", "detail") if k != "detail" or a.get(k)} for a in checks]
    return {"alerts": alerts, "services": services,
            "metrics": {"cpu_pct": cpu, "ram_pct": rm[0] if rm else None, "ram_used_gb": rm[1] if rm else None, "ram_total_gb": rm[2] if rm else None,
                        "uptime_s": up, "containers": {"up": n_up, "total": len(dk["rows"]), "docker_ok": dk["ok"]},
                        "disks": {d: fk.disk(d) for d in "CDE"}, "disk_low_gb": dict(sd.LOW_GB),
                        "safety_checks": safety, "sono_backup": fk.bg("serverhealth.backup", _backup_info, 120)}}
