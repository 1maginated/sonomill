import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import re
import os
import subprocess
import time
import common as c

ID = "laptop"
TITLE = "Laptop link"
ORDER = 7
TTL = 30
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "server", "machines", "hero", "laptop"

LAPTOP = c.LAPTOP_IP   # 21 Nov 2026: from sonopaths (review item 3)
_CACHE_TTL = 20
_cache = {"ts": 0.0, "data": None}

OFF_WARNING = "Nothing on this PC will contact the laptop until switched back on."


def _switch():
    """State of the laptop on/off switch (laptop_switch.py in C:\\navidrome); a missing file means ON."""
    try:
        import sys
        if str(_sp.NAV) not in sys.path:
            sys.path.append(str(_sp.NAV))
        from sonomill.worker import switch as LS
        LS._c[0] = 0.0   # bypass the 2 s cache: this panel must show the state the button just set
        return {"enabled": LS.enabled(), **LS.state()}
    except Exception:
        return {"enabled": True}


def _ping():
    """Return (avg_ms, loss_pct) or (None, None) if no answer."""
    try:
        r = subprocess.run(
            ["ping", "-n", "3", "-w", "1500", LAPTOP],
            capture_output=True, text=True, timeout=12,
            creationflags=(0x08000000 if os.name == "nt" else 0)
        )
        out = r.stdout
        if not out:
            return None, None
        lines = [l.strip() for l in out.splitlines() if l.strip()]
        if not lines:
            return None, None
        last = lines[-1]
        # Parse average: "Average = 23ms" or "Mittelwert = 23ms" or "Moyenne = 23ms"
        avg = None
        m = re.search(r'(?:Average|Mittelwert|Moyenne)\s*=\s*(\d+)\s*ms', last, re.IGNORECASE)
        if m:
            avg = int(m.group(1))
        else:
            # Fallback: last number followed by 'ms' on the last line
            nums = re.findall(r'(\d+)\s*ms', last)
            if nums:
                avg = int(nums[-1])
        # Parse loss: "(0% loss)"
        loss = None
        m = re.search(r'\((\d+)%\s*loss\)', out, re.IGNORECASE)
        if m:
            loss = int(m.group(1))
        return avg, loss
    except Exception:
        return None, None


def _note_version(status):
    """15 Dec 2026 (roadmap 37b): keep what the Worker says it runs (worker_version.py). Never raises."""
    try:
        from sonomill.worker import version as worker_version
        worker_version.record(status)
    except Exception:
        pass


def _version_stat():
    """The Machines stat for the Worker's files: Up to date, Update recommended or Not checked yet."""
    try:
        from sonomill.worker import version as worker_version
        v = worker_version.compare()
    except Exception:
        return None
    return c.stat("Worker files", v["label"], v.get("version") and "Sonomill " + v["version"], None)


def _gather():
    """Gather all laptop data, cached for 20 s."""
    now = time.time()
    if _cache["data"] is not None and now - _cache["ts"] < _CACHE_TTL:
        return _cache["data"]

    avg_ms, loss_pct = _ping()

    try:
        from sonomill.worker import client as LC
        agent_port = LC.PORT
    except Exception:
        LC = None
        agent_port = 8189
    ports = {}
    for port, name in [(8188, "ComfyUI"), (agent_port, "status agent"), (1234, "LM Studio")]:
        try:
            ports[port] = c.port_open(LAPTOP, port, 1.5)
        except Exception:
            ports[port] = False

    agent = None
    if ports.get(agent_port):
        try:
            code, data = LC._req("GET", "/status", timeout=5) if LC else (None, {})
            if code == 200 and isinstance(data, dict):
                agent = data
                _note_version(data)
        except Exception:
            agent = None

    data = {
        "avg_ms": avg_ms,
        "loss_pct": loss_pct,
        "ports": ports,
        "agent": agent,
    }
    _cache["ts"] = now
    _cache["data"] = data
    return data


def get():
    sw = _switch()
    try:
        from sonomill.worker import switch as LS
        if not LS.configured():     # 8 Dec 2026 (PRE-12): no Worker computer set up, so nothing to switch or probe
            return {"status": "info", "summary": "no Worker set up", "alerts": [],
                    "blocks": [{"type": "text", "text": "No Worker computer is set up (laptop_ip is empty). It is optional: "
                                                        "docs/WORKER-SETUP.md explains how to add one."}],
                    "data": {"none": True}}     # 24 Dec 2026 (roadmap 86): System > Machines draws one line, not two empty cards
    except Exception:
        pass
    if not sw["enabled"]:
        return {
            "status": "info",
            "summary": "switched off",
            "alerts": [],
            "blocks": [
                {"type": "actions", "items": [{"id": "toggle", "label": "Switch laptop ON", "icon": "power", "toggle": True, "state": False}]},
                {"type": "text", "text": "Laptop is not being contacted (switched off)."},
            ],
        }

    data = _gather()
    avg_ms = data["avg_ms"]
    loss_pct = data["loss_pct"]
    ports = data["ports"]
    agent = data["agent"]

    reachable = (avg_ms is not None) or any(ports.values())
    status = "ok"
    alerts = []

    if not reachable:
        status = "warn"
        alerts.append({"level": "warn", "text": "Laptop not reachable (no ping answer, all ports closed)"})

    # GPU temp check
    gpu_temp = None
    if agent and agent.get("gpu_temp") is not None:
        gpu_temp = agent["gpu_temp"]
        if gpu_temp > 85:
            status = "warn"
            alerts.append({"level": "warn", "text": f"GPU temperature high: {gpu_temp:.0f} C"})

    # Build stats block
    items = []
    if avg_ms is not None:
        loss_str = f"{loss_pct}% loss" if loss_pct is not None else "loss unknown"
        items.append(c.stat("Link", f"{avg_ms} ms", loss_str))
    else:
        items.append(c.stat("Link", "no answer", None, "warn"))

    # Power
    power_str = "unknown"
    power_tone = None
    if agent:
        ac = agent.get("ac")
        batt = agent.get("battery_pct")
        if ac is True:
            power_str = "AC"
        elif ac is False and batt is not None:
            power_str = f"battery {batt}%"
            if batt < 20:
                power_tone = "warn"
        else:
            power_str = "unknown"
    items.append(c.stat("Power", power_str, None, power_tone))

    # Idle
    idle_str = "unknown"
    if agent and agent.get("idle_sec") is not None:
        idle_min = agent["idle_sec"] / 60.0
        idle_str = f"{idle_min:.0f} min"
    items.append(c.stat("Idle", idle_str))

    # GPU
    gpu_str = "unknown"
    gpu_sub = None
    gpu_tone = None
    if agent:
        util = agent.get("gpu_util")
        vram_used = agent.get("vram_used_gb")
        vram_total = agent.get("vram_total_gb")
        temp = agent.get("gpu_temp")
        if util is not None:
            gpu_str = f"{util:.0f}%"
        parts = []
        if vram_used is not None and vram_total is not None:
            parts.append(f"VRAM {vram_used:.1f} of {vram_total:.0f} GB")
        if temp is not None:
            parts.append(f"{temp:.0f} C")
        if parts:
            gpu_sub = ", ".join(parts)
        if temp is not None and temp > 85:
            gpu_tone = "warn"
    items.append(c.stat("GPU", gpu_str, gpu_sub, gpu_tone))
    vs = _version_stat() if agent else None
    if vs:
        items.append(vs)

    # KV block for ports
    kv_items = []
    agent_port = 8189
    try:
        from sonomill.worker import client as LC
        agent_port = LC.PORT
    except Exception:
        pass
    port_names = {8188: "ComfyUI", agent_port: "status agent", 1234: "LM Studio"}
    for port in (8188, agent_port, 1234):
        name = port_names[port]
        open_ = ports.get(port, False)
        kv_items.append([f"{name} ({port})", "answering" if open_ else "not answering"])

    blocks = [
        {"type": "actions", "items": [{"id": "toggle", "label": "Switch laptop OFF", "icon": "power", "toggle": True, "state": True, "confirm": OFF_WARNING}]},
        {"type": "stats", "items": items},
        {"type": "kv", "items": kv_items},
    ]

    if sw.get("changed"):
        blocks.insert(2, {"type": "text", "text": f"Changed {sw['changed'].replace('T', ' ')}" + (f" by {sw['by']}" if sw.get("by") else "")})

    # Bars block if agent answered
    if agent:
        bars_items = []
        cpu = agent.get("cpu_pct")
        if cpu is not None:
            bars_items.append({"label": "CPU", "value": cpu, "max": 100, "text": f"{cpu:.0f}%"})
        ram_used = None
        ram_total = agent.get("ram_total_gb")
        ram_free = agent.get("ram_free_gb")
        if ram_total is not None and ram_free is not None:
            ram_used = ram_total - ram_free
            bars_items.append({"label": "RAM", "value": ram_used, "max": ram_total,
                               "text": f"{ram_used:.1f} of {ram_total:.0f} GB"})
        vram_used = agent.get("vram_used_gb")
        vram_total = agent.get("vram_total_gb")
        if vram_used is not None and vram_total is not None:
            bars_items.append({"label": "VRAM", "value": vram_used, "max": vram_total,
                               "text": f"{vram_used:.1f} of {vram_total:.0f} GB"})
        if bars_items:
            blocks.append({"type": "bars", "items": bars_items})

    # Summary
    if not reachable:
        summary = "laptop not reachable"
    else:
        parts = []
        if avg_ms is not None:
            parts.append(f"reachable {avg_ms} ms")
        else:
            parts.append("reachable")
        if agent:
            ac = agent.get("ac")
            if ac is True:
                parts.append("on AC")
            elif ac is False:
                batt = agent.get("battery_pct")
                parts.append(f"on battery {batt}%" if batt is not None else "on battery")
            util = agent.get("gpu_util")
            if util is not None:
                if util < 10:
                    parts.append("GPU idle")
                else:
                    parts.append(f"GPU {util:.0f}%")
        summary = ", ".join(parts)

    return {
        "status": status,
        "summary": summary,
        "alerts": alerts,
        "blocks": blocks,
    }


def feed():
    import feedkit as fk
    res = fk.bg("laptop.get", get, 30)
    if not res:
        return {}
    sw = next((b for b in res.get("blocks") or [] if b.get("type") == "switch"), {})
    alerts = fk.alerts_from(ID, res, "#/server/machines", rename=[("not reachable", "laptop-unreachable"), ("GPU temperature", "laptop-gpu-hot")])
    on = sw.get("enabled", True)
    state = "off" if not on else ("unreachable" if any(a["key"] == "laptop-unreachable" for a in alerts) else "on")
    if res.get("summary") == "no Worker set up":      # PRE-12
        state = "none"
    g = lambda label: (fk.find_stat(res, label) or {})
    # the one sanctioned repeat of this control (plan R4): the header Quick actions menu runs the same action
    quick = [{"id": "toggle", "label": "Switch laptop OFF" if on else "Switch laptop ON", "icon": "power",
              "confirm": OFF_WARNING if on else None}] if state != "none" else []
    return {"alerts": alerts, "metrics": {"laptop_state": state, "laptop_summary": res.get("summary"), "laptop_gpu": g("GPU").get("value"),
                                          "laptop_idle": g("Idle").get("value"), "laptop_power": g("Power").get("value")},
            "quick": quick}


def act(action, body, ctx):
    if action == "toggle":
        import sys
        if str(_sp.NAV) not in sys.path:
            sys.path.append(str(_sp.NAV))
        from sonomill.worker import switch as LS
        cur = LS.enabled()
        if cur:
            ctx.need_confirm(body, OFF_WARNING)      # switching OFF stops cover jobs and the laptop brain (plan 6.3)
        st = LS.set_enabled(not cur, "dashboard " + ctx.client)
        LS._c[0] = 0.0                               # drop the 2 s cache so the next panel fetch shows the new state
        ctx.log("laptop switch " + ("ON" if st["enabled"] else "OFF"))
        return 200, {"ok": True, "message": "Laptop switched " + ("ON" if st["enabled"] else "OFF")}
    return 404, {"error": "unknown action"}
