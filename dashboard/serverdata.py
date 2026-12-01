r"""serverdata.py (UI redesign Phase 5): the one place that gathers the server PC's CPU, RAM, uptime, Docker containers, service ports and disks.
Moved here unchanged from panels\serverhealth.py so that two panels (serverhealth on Server > Performance, server_storage on Server > Services and storage)
read one 15 s cache instead of running PowerShell and `docker stats` twice. Read-only. Standard library plus common.py."""
import shutil
import os
import subprocess
import time
from datetime import datetime, timezone
import common as c

# free space below which a drive raises an alert (moved from the retired system panel; serverhealth owns the alert, plan 10.1)
LOW_GB = {"C": 15, "D": 50}

SERVICES = [
    ("Navidrome", 4533, "bad"),
    ("Immich", 2283, "bad"),
    ("Dashboard", 4540, "warn"),
    ("LM Studio", 1234, "warn"),
    ("FreeLLMAPI", 31415, "warn"),
    ("Caddy (direct link)", 8443, "warn"),   # 24 Nov 2026 (MU-08): TLS front for listeners; feedhealth 'direct link' checks the public side
    ("ComfyUI", 8188, None),  # normally stopped, never an alert
]

# Module-level cache for the data-gathering helper (15 s)
_cache = {"ts": 0.0, "data": None}
_CACHE_TTL = 15.0


def gather():
    """Gather all server health data. Cached for 15 s at module level."""
    now = time.time()
    if _cache["data"] is not None and now - _cache["ts"] < _CACHE_TTL:
        return _cache["data"]

    data = {
        "cpu": None,
        "ram_total_kb": None,
        "ram_free_kb": None,
        "uptime_str": None,
        "containers": [],
        "docker_ok": True,
        "services": [],
        "disks": [],
    }

    # 1. CPU load percent
    try:
        out = c.ps("(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average")
        out = out.strip()
        if out:
            data["cpu"] = float(out)
    except Exception:
        pass

    # 2. RAM and boot time
    try:
        out = c.ps(
            "$o=Get-CimInstance Win32_OperatingSystem; "
            "\"$($o.TotalVisibleMemorySize)|$($o.FreePhysicalMemory)|$($o.LastBootUpTime.ToString('o'))\""
        )
        out = out.strip()
        if out:
            parts = out.split("|")
            if len(parts) >= 3:
                data["ram_total_kb"] = int(parts[0])
                data["ram_free_kb"] = int(parts[1])
                boot_iso = parts[2]
                try:
                    # Parse ISO 8601 with timezone offset
                    boot_dt = datetime.fromisoformat(boot_iso)
                    if boot_dt.tzinfo is None:
                        boot_dt = boot_dt.replace(tzinfo=timezone.utc)
                    now_dt = datetime.now(timezone.utc)
                    delta = now_dt - boot_dt
                    total_sec = int(delta.total_seconds())
                    days = total_sec // 86400
                    hours = (total_sec % 86400) // 3600
                    data["uptime_str"] = f"{days} d {hours} h"
                except Exception:
                    pass
    except Exception:
        pass

    # 3. Docker containers
    try:
        r = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}"],
            capture_output=True, text=True, timeout=20, creationflags=(0x08000000 if os.name == "nt" else 0)
        )
        stats_lines = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        data["docker_ok"] = False
        stats_lines = []

    try:
        r = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{.Names}}|{{.Status}}"],
            capture_output=True, text=True, timeout=20, creationflags=(0x08000000 if os.name == "nt" else 0)
        )
        ps_lines = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        data["docker_ok"] = False
        ps_lines = []

    # Build container list: name -> {status, cpu, mem}
    containers = {}
    for line in ps_lines:
        parts = line.split("|", 1)
        if len(parts) == 2:
            name, status = parts[0].strip(), parts[1].strip()
            containers[name] = {"name": name, "status": status, "cpu": "-", "mem": "-"}

    for line in stats_lines:
        parts = line.split("|", 2)
        if len(parts) == 3:
            name, cpu, mem = parts[0].strip(), parts[1].strip(), parts[2].strip()
            if name in containers:
                containers[name]["cpu"] = cpu
                containers[name]["mem"] = mem
            else:
                containers[name] = {"name": name, "status": "unknown", "cpu": cpu, "mem": mem}

    data["containers"] = list(containers.values())
    data["container_names"] = list(containers.keys())

    # 4. Services via port_open
    for svc_name, port, alert_level in SERVICES:
        open_ = c.port_open("127.0.0.1", port, timeout=1.0)
        data["services"].append({"name": svc_name, "port": port, "open": open_, "alert_level": alert_level})

    # 5. Disks
    for drive in ("C:\\", "D:\\", "E:\\"):
        try:
            u = shutil.disk_usage(drive)
            data["disks"].append({
                "drive": drive,
                "total": u.total,
                "used": u.used,
                "free": u.free,
            })
        except OSError:
            pass

    _cache["ts"] = now
    _cache["data"] = data
    return data
