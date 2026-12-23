r"""serverdata.py (UI redesign Phase 5): the one place that gathers the server PC's CPU, RAM, uptime, Docker containers, service ports and disks.
Moved here unchanged from panels\serverhealth.py so that two panels (serverhealth on Server > Performance, server_storage on Server > Services and storage)
read one 15 s cache instead of running PowerShell and `docker stats` twice. Read-only. Standard library plus common.py."""
import shutil
import os
import subprocess
import time
from datetime import datetime, timezone
import common as c

# free space below which a drive raises an alert (moved from the retired system panel; serverhealth owns the alert, plan 10.1).
# 13 Dec 2026 (roadmap item 20): taken from the storage guard's warn floors (diskguard.py, users.json "storage_guard") instead
# of being fixed; by default still C: 15 and D: 50.
try:
    from sonomill.ops import diskguard as _dg
    LOW_GB = _dg.letter_warn_floors()
except Exception:
    LOW_GB = {"C": 15, "D": 50}

# 8 Dec 2026 (pre-release audit PRE-01/PRE-02): the list used to be fixed to the owner's server: Navidrome on 127.0.0.1:4533
# (in Docker it is the "navidrome" container, so every Docker install read "Music is down"), plus Immich, FreeLLMAPI and Caddy,
# which a public install does not run. Navidrome and the AI server now come from this install's settings; anything else is
# listed in config.json "health_services", e.g. [{"name": "Immich", "port": 2283, "level": "bad"}] (level "bad", "warn",
# or null for "normally stopped, never an alert"; "host" defaults to 127.0.0.1).
AI_NAMES = {"lmstudio": "LM Studio", "ollama": "Ollama"}


def _config_file():
    import sonopaths
    return sonopaths.CONFIG_FILE


def _navidrome_url():
    import sonopaths
    return sonopaths.NAVIDROME_URL


def _ai_target():
    """(backend, /v1 base URL or None) for the language model this install uses."""
    import sonopaths
    backend = (sonopaths.CFG.get("ai_backend") or "lmstudio").strip().lower()
    try:
        return backend, sonopaths.llm_base()
    except Exception:
        return backend, None


def _host_port(url, default_port=80):
    from urllib.parse import urlsplit
    try:
        u = urlsplit(url)
        return u.hostname, u.port or (443 if u.scheme == "https" else default_port)
    except ValueError:
        return None, None


def docker_used(rows=()):
    """Does this install run anything in Docker? Yes once a container has been listed here (remembered in
    digest/docker-seen.txt). Docker Desktop that sits installed but closed, on a server that never used it, is no fault
    (22 Dec 2026, onboarding finding 16)."""
    import common
    f = common.DIGEST / "docker-seen.txt"
    try:
        if f.exists():
            return True
        if rows:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("Containers were listed here once, so Sonomill warns when Docker stops answering. Delete this file "
                         "if you no longer use Docker.\n", encoding="utf-8")
            return True
    except OSError:
        return bool(rows)
    return False


def _dashboard_port(cfg):
    try:
        if os.environ.get("DASH_PORT"):          # what server.py, this very process, listens on
            return int(os.environ["DASH_PORT"])
        return int((cfg.get("admin_web") or {}).get("dashboard_port") or os.environ.get("SONO_DASH_PORT") or 4540)
    except (TypeError, ValueError):
        return 4540


def _ai_in_use(cfg):
    """9 Dec 2026 (first-install rough edges): every AI extra is off on a new install, so a stopped LM Studio or Ollama is
    not a problem there. The AI server's port only raises an alert once something asks for a model: an extra switched on in
    config.json "extras" (or SONO_EXTRAS_<NAME>), or models named in "local_models"."""
    import sonopaths
    for k, v in (cfg.get("extras") or {}).items() if isinstance(cfg.get("extras"), dict) else ():
        if not str(k).startswith("_") and sonopaths._as_bool(v, False):
            return True
    for k, v in os.environ.items():
        if k.startswith("SONO_EXTRAS_") and sonopaths._as_bool(v, False):
            return True
    lm = cfg.get("local_models")
    return isinstance(lm, dict) and any(str(v).strip() for k, v in lm.items() if not str(k).startswith("_") and isinstance(v, str))


def services():
    """[(name, host, port, alert level)] that Server health probes, read fresh (the config may change while running)."""
    import json
    try:
        with open(_config_file(), encoding="utf-8-sig") as f:
            cfg = json.load(f)
        cfg = cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        cfg = {}
    out = []
    host, port = _host_port(_navidrome_url())
    if host:
        out.append(("Navidrome", host, port, "bad"))
    out.append(("Dashboard", "127.0.0.1", _dashboard_port(cfg), "warn"))
    backend, base = _ai_target()
    if base and backend != "laptop":                 # the laptop's LM Studio is the Worker panel's business
        host, port = _host_port(base)
        if host:
            out.append((AI_NAMES.get(backend, "AI server"), host, port, "warn" if _ai_in_use(cfg) else None))
    for x in cfg.get("health_services") or []:
        if not isinstance(x, dict) or not str(x.get("name") or "").strip():
            continue
        try:
            port = int(x.get("port"))
        except (TypeError, ValueError):
            continue
        level = x.get("level") if x.get("level") in ("bad", "warn") else None
        if 0 < port < 65536:
            out.append((str(x["name"]).strip()[:40], str(x.get("host") or "127.0.0.1"), port, level))
    return out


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
        "music_disk": None,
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
    except FileNotFoundError:            # 8 Dec 2026 (PRE-14): no docker command here (pipx, or inside a container)
        data["docker_ok"] = None
        stats_lines = []
    except Exception:
        data["docker_ok"] = False
        stats_lines = []

    try:
        r = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{.Names}}|{{.Status}}"],
            capture_output=True, text=True, timeout=20, creationflags=(0x08000000 if os.name == "nt" else 0)
        )
        ps_lines = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except FileNotFoundError:
        data["docker_ok"] = data["docker_ok"] and None
        ps_lines = []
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
    for svc_name, host, port, alert_level in services():
        open_ = c.port_open(host, port, timeout=1.0)
        data["services"].append({"name": svc_name, "host": host, "port": port, "open": open_, "alert_level": alert_level})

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

    data["music_disk"] = music_disk()

    _cache["ts"] = now
    _cache["data"] = data
    return data


def music_disk(path=None):
    """15 Dec 2026 (roadmap 44d): the disk the music library is on, on any OS ({"path", "total", "used", "free"}, or None).
    Server health's third ring used the D: drive, which only the original Windows server has; on Linux and in Docker it was
    always empty. A library folder that doesn't exist yet counts as the disk of its nearest existing parent."""
    try:
        if path is None:
            import sonopaths
            path = sonopaths.LIB
        p = os.path.abspath(str(path))
        while not os.path.exists(p):
            parent = os.path.dirname(p)
            if parent == p:
                return None
            p = parent
        u = shutil.disk_usage(p)
        return {"path": str(path), "total": u.total, "used": u.used, "free": u.free}
    except Exception:
        return None
