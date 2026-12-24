r"""worker_rules.py (7 Dec 2026): pure decisions for the Sonomill Worker. No network, no files: stats and settings in, reasons out.

    evaluate(stats, rules, phase)      -> [failed rules]   (empty = the Worker is free)
    schedule_block(rules, now)         -> reason or None   (paused, outside active hours; checked before any connection)
    route(free, reasons, rules, key)   -> ([targets], note) where a target is "worker" | "server" | "cloud" | "wait"

stats is the Worker agent's /status answer (ac, notif_state, watched_running, cpu_pct, gpu_util, ram_free_gb, vram_total_gb,
vram_used_gb, gpu_temp). rules is worker_settings.load(). Standard library only.
"""
from sonomill.worker import settings as WS

# reasons that end a running Worker job at once (everything else only pauses it; see laptop_llm.guard)
HARD_PREFIX = ("the laptop switch", "not on AC", "laptop agent not reachable", "the Worker is paused", "outside the Worker's active hours")


def evaluate(st, rules, phase, comfy_jobs=None):
    """Failed rules for one /status answer. phase "idle" = before a model is loaded (start rules);
    "running" = a model is already resident (only RAM and heat; its own RAM/VRAM use must not stop it)."""
    bad = []
    if rules["require_ac"] and st.get("ac") is not True:
        bad.append("not on AC power (%s)" % ("battery" if st.get("ac") is False else "unknown"))
    ns = st.get("notif_state")
    if rules["block_fullscreen"] and ns in (3, 4):     # 3 = D3D game, 4 = presentation; 2 (any fullscreen window, RDP) does not block
        bad.append("a fullscreen app or game is open (state %s)" % ns)
    if st.get("watched_running"):
        bad.append("busy program running: " + ", ".join(st["watched_running"]))
    if comfy_jobs:
        bad.append("your ComfyUI has %d job(s) running or queued" % comfy_jobs)
    temp = st.get("gpu_temp")
    if phase == "idle":
        if (st.get("cpu_pct") or 0) > rules["cpu_max_pct"]:
            bad.append("CPU busy (%s%%)" % st.get("cpu_pct"))
        if (st.get("gpu_util") or 0) > rules["gpu_util_max_pct"]:
            bad.append("GPU busy (%s%%)" % st.get("gpu_util"))
        if (st.get("ram_free_gb") or 0) < rules["ram_free_min_gb"]:
            bad.append("not enough free RAM (%s GB, need %s)" % (st.get("ram_free_gb"), rules["ram_free_min_gb"]))
        if st.get("vram_total_gb") is not None:
            free = st["vram_total_gb"] - (st.get("vram_used_gb") or 0)
            if free < rules["vram_free_min_gb"]:
                bad.append("not enough free VRAM (%.1f GB, need %s)" % (free, rules["vram_free_min_gb"]))
        if temp is not None and temp > rules["gpu_temp_max_c"]:
            bad.append("GPU hot (%s C)" % temp)
    else:
        if (st.get("ram_free_gb") or 0) < rules["running_ram_free_min_gb"]:
            bad.append("laptop out of RAM (%s GB)" % st.get("ram_free_gb"))
        if temp is not None and temp > rules["running_gpu_temp_max_c"]:
            bad.append("GPU hot (%s C)" % temp)
    return bad


def schedule_block(rules, now):
    """The admin's own limits, which need no connection: pause first, then active hours."""
    why = WS.paused(rules, now)
    if why:
        return why
    if not WS.in_active_hours(rules.get("active_hours", ""), now):
        return "outside the Worker's active hours (%s)" % rules["active_hours"]
    return None


def route(free, reasons, rules, have_cloud_key):
    """Where a job goes. free: the Worker passed its rules. -> (targets in order, one plain-words note for the job log).
    targets == [] means nowhere: the caller refuses the job and shows the note."""
    if free:
        return ["worker"], "the Worker is free"
    why = "; ".join(reasons) or "the Worker is not free"
    if not rules["fallback"]:
        if rules["wait_sec"]:
            return ["wait"], "the Worker is not free (%s); waiting up to %d s for it" % (why, rules["wait_sec"])
        return [], "the Worker is not free (%s) and no fallback is set" % why
    targets, skipped = [], []
    for t in rules["fallback"]:
        if t == "cloud" and not have_cloud_key:
            skipped.append("cloud skipped: no cloud key (Settings > Services and keys)")
            continue
        targets.append(t)
    note = "the Worker is not free (%s)" % why
    if targets:
        note += "; trying " + ", then ".join(targets)
    if skipped:
        note += "; " + "; ".join(skipped)
    return targets, note
