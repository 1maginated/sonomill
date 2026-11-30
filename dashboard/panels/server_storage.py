"""Services and storage (UI redesign Phase 5, plan 9.1): the services table, the Docker containers and the disks C:, D:, E: on one card.
The tables moved here from serverhealth, which keeps the CPU, RAM, uptime and container-count numbers and every alert. Both read serverdata.gather()
(one 15 s cache). Read-only. No alerts here on purpose: serverhealth owns them, so one outage is one row."""
import serverdata as sd

ID = "server_storage"
TITLE = "Services and storage"
ORDER = 8
TTL = 20
# UI placement (UI redesign phase 5): Server > Services and storage
PAGE, TAB, SLOT, ICON = "server", "services", "main", "hard-drive"


def get():
    data = sd.gather()

    service_rows = []
    for svc in data["services"]:
        if svc["name"] == "ComfyUI":
            state = "stopped" if not svc["open"] else "running"
        else:
            state = "up" if svc["open"] else "down"
        tone = svc["alert_level"] if (not svc["open"] and svc["alert_level"]) else None
        service_rows.append([svc["name"], str(svc["port"]), {"v": state, "tone": tone}])

    container_rows = [[ct["name"], ct["status"], ct["cpu"], ct["mem"]] for ct in data["containers"]]

    disk_rows, bars, low = [], [], []
    for d in data["disks"]:
        letter = d["drive"][0]
        total_gb, used_gb, free_gb = d["total"] / 1e9, d["used"] / 1e9, d["free"] / 1e9
        pct = int(100 * d["used"] / d["total"]) if d["total"] > 0 else 0
        floor = sd.LOW_GB.get(letter)
        is_low = floor is not None and free_gb < floor
        if is_low:
            low.append(letter)
        disk_rows.append([letter + ":", "%.0f GB" % used_gb, "%.0f GB" % free_gb, "%.0f GB" % total_gb,
                          {"v": "Low (under %d GB)" % floor, "tone": "warn"} if is_low else "OK"])
        bars.append({"label": letter + ":", "value": used_gb, "max": total_gb, "text": "%d%%" % pct})

    blocks = [
        {"type": "table", "title": "Services", "cols": ["Service", "Port", "State"], "rows": service_rows},
        {"type": "table", "title": "Docker containers", "cols": ["Container", "Status", "CPU", "Memory"], "rows": container_rows},
        {"type": "table", "title": "Disks", "cols": ["Drive", "Used", "Free", "Size", "State"], "rows": disk_rows},
        {"type": "bars", "items": bars},
    ]
    n_up = sum(1 for s in data["services"] if s["open"])
    ct_up = sum(1 for ct in data["containers"] if ct["status"].startswith("Up"))
    summary = "%d of %d services up, %d of %d containers up%s" % (n_up, len(data["services"]), ct_up, len(data["containers"]),
                                                                  ", " + ", ".join(l + ": low" for l in low) if low else "")
    return {"status": "ok", "summary": summary, "alerts": [], "blocks": blocks}
