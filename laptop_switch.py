r"""laptop_switch.py (26 Oct 2026): one on/off switch for everything on the server PC that talks to the laptop 'pizza'.
State file: C:\navidrome\laptop-switch.json  {"enabled": true|false, "changed": "<iso time>", "by": "<who>"}.
A missing or unreadable file means ON (the old behaviour). The dashboard (Server and machines card) flips it; covers_gate.py, covers_vlm.py and
the dashboard/status probes read it. When OFF nothing on this PC opens a connection to the laptop (ComfyUI 8188, agent LAPTOP_AGENT_PORT, default 8189, LM Studio 1234).
The laptop's own agent keeps running; it is simply not called. Standard library only.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, time
from datetime import datetime

PATH = str(_sp.NAV / r"laptop-switch.json")
from sonopaths import LAPTOP_IP as LAPTOP_HOST   # 21 Nov 2026 (review item 3)
_c = [0.0, True, {}]


def state():
    """Return the stored dict (cached for 2 s so a polling loop does not hit the disk every call)."""
    if time.time() - _c[0] < 2:
        return _c[2]
    d = {}
    try:
        with open(PATH, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            d = {}
    except Exception:
        d = {}
    _c[0], _c[1], _c[2] = time.time(), d.get("enabled", True) is not False, d
    return d


def enabled():
    state()
    return _c[1]


def set_enabled(on, by="dashboard"):
    d = {"enabled": bool(on), "changed": datetime.now().isoformat(timespec="seconds"), "by": by}
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, PATH)
    _c[0] = 0.0
    return d


def is_laptop(url_or_host):
    return LAPTOP_HOST in str(url_or_host or "")


def blocked(url_or_host):
    """True when this address is the laptop and the switch is OFF."""
    return is_laptop(url_or_host) and not enabled()


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] in ("on", "off"):
        print(set_enabled(sys.argv[1] == "on", "cli"))
    else:
        print({"enabled": enabled(), **state()})
