import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import os
import time
import urllib.request
import subprocess
import common as c

ID = "navidrome"
TITLE = "Navidrome"
ORDER = 13
TTL = 60

# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "navidrome", "overview", "hero", "music"

# Module-level cache for slow folder walks (300 s)
_size_cache = {}


def _folder_size_mb(path, ttl=300):
    """Return (size_mb, file_count) for a folder, cached for ttl seconds."""
    key = str(path)
    now = time.time()
    if key in _size_cache and now - _size_cache[key][0] < ttl:
        return _size_cache[key][1], _size_cache[key][2]
    total = 0
    count = 0
    try:
        for root, dirs, files in os.walk(path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                    count += 1
                except OSError:
                    pass
    except OSError:
        pass
    size_mb = total / (1024 * 1024)
    _size_cache[key] = (now, size_mb, count)
    return size_mb, count


def _db_size_mb():
    """Return size in MB of the navidrome.db file, or None."""
    try:
        return os.path.getsize(str(_sp.NDB)) / (1024 * 1024)
    except OSError:
        return None


def _ping():
    """Ping Navidrome; return (ok, ms)."""
    try:
        start = time.time()
        with urllib.request.urlopen(_sp.NAVIDROME_URL + "/ping", timeout=4) as r:
            elapsed_ms = (time.time() - start) * 1000
            return r.status == 200, elapsed_ms
    except Exception:
        return False, None


def _container_uptime():
    """Get container uptime string via docker ps."""
    try:
        r = subprocess.run(
            ["docker", "ps", "--filter", "name=navidrome", "--format", "{{.Status}}"],
            capture_output=True, text=True, timeout=15, creationflags=(0x08000000 if os.name == "nt" else 0)
        )
        out = r.stdout.strip()
        return out if out else None
    except Exception:
        return None


def _backups():
    """Return (newest_name, newest_age_str, count) for the Navidrome backup folder."""
    backup_dir = str(_sp.ND_DATA / r"backup")
    try:
        files = []
        for f in os.listdir(backup_dir):
            full = os.path.join(backup_dir, f)
            if os.path.isfile(full):
                files.append(full)
        if not files:
            return None, None, 0
        newest = max(files, key=lambda p: os.path.getmtime(p))
        age = c.file_age(newest)
        age_str = c.ago(age) if age is not None else "unknown"
        return os.path.basename(newest), age_str, len(files)
    except OSError:
        return None, None, 0


def _activity():
    """Compute activity stats from nowplaying.jsonl plus nowplaying-api.jsonl (20 Nov 2026: AmpSonic no longer
    logs Now Playing, so its starts come from nowplaying_poll.py; a start in both files within 90 s counts once)."""
    log_rows = c.read_jsonl(c.DIGEST / "nowplaying.jsonl")
    seen = {}
    for r in log_rows:
        seen.setdefault((r.get("user"), r.get("title")), []).append(float(r.get("t") or 0))
    rows = list(log_rows)
    for r in c.read_jsonl(c.DIGEST / "nowplaying-api.jsonl"):
        try:
            t = float(r.get("t") or 0)
        except (TypeError, ValueError):
            continue
        if not any(abs(t - x) <= 90 for x in seen.get((r.get("user"), r.get("title")), [])):
            rows.append(r)
    now = time.time()
    last_24h = now - 86400
    last_7d = now - 7 * 86400

    starts_24h = 0
    starts_7d = 0
    players_7d = {}
    hourly = [0] * 24  # index 0 = oldest hour, index 23 = current hour

    for row in rows:
        try:
            t = row.get("t")
            if t is None:
                continue
            t = float(t)
            if t >= last_24h:
                starts_24h += 1
                # Determine hour bucket: 0-23, oldest first
                # Hours ago from now: 0 = current hour, 23 = 23 hours ago
                hours_ago = int((now - t) // 3600)
                if 0 <= hours_ago < 24:
                    idx = 23 - hours_ago
                    hourly[idx] += 1
            if t >= last_7d:
                starts_7d += 1
                player = row.get("player", "unknown")
                if player not in players_7d:
                    players_7d[player] = {"starts": 0, "last_seen": 0}
                players_7d[player]["starts"] += 1
                if t > players_7d[player]["last_seen"]:
                    players_7d[player]["last_seen"] = t
        except (TypeError, ValueError):
            continue

    # Build player table rows
    player_rows = []
    for player, data in players_7d.items():
        last_seen_str = c.ago(now - data["last_seen"]) if data["last_seen"] > 0 else "never"
        player_rows.append([player, data["starts"], last_seen_str])
    player_rows.sort(key=lambda r: r[1], reverse=True)
    player_rows = player_rows[:6]

    # Hourly labels: '14h' means 14 hours ago? No, labels like '14h' for the hour.
    # The spec says labels like '14h'. Let's make labels for each hour bucket.
    # Index 0 is oldest (23 hours ago), index 23 is current (0 hours ago).
    labels = []
    for i in range(24):
        hours_ago = 23 - i
        if hours_ago == 0:
            labels.append("now")
        else:
            labels.append(f"{hours_ago}h")

    return {
        "starts_24h": starts_24h,
        "starts_7d": starts_7d,
        "players_7d": player_rows,
        "hourly_labels": labels,
        "hourly_values": hourly,
    }


def _songs():
    """What Navidrome has, in every library and format. Without its database: the MP3 files in the library folder."""
    try:
        from sonomill.core import ndread
        con = ndread.connect(row_factory=None)
        try:
            return con.execute("select count(*) from media_file where missing = 0").fetchone()[0]
        finally:
            con.close()
    except Exception:
        return c.count_files(c.LIB)


def get():
    alerts = []
    status = "ok"

    # 1. Health
    ping_ok, ping_ms = _ping()
    if not ping_ok:
        status = "bad"
        alerts.append({"level": "bad", "text": "Navidrome does not answer on port 4533"})

    # 2. Container uptime
    uptime = _container_uptime()

    # 3. Sizes
    db_mb = _db_size_mb()
    cache_mb, cache_count = _folder_size_mb(str(_sp.ND_DATA / r"cache"))
    artwork_mb, artwork_count = _folder_size_mb(str(_sp.ND_DATA / r"artwork"))

    # 4. Backups
    backup_name, backup_age, backup_count = _backups()
    if backup_name is not None:
        # Check if older than 3 days
        backup_path = os.path.join(str(_sp.ND_DATA / r"backup"), backup_name)
        age = c.file_age(backup_path)
        if age is not None and age > 3 * 86400:
            if status == "ok":
                status = "warn"
            alerts.append({"level": "warn", "text": f"Newest backup is {c.ago(age)} old (older than 3 days)"})

    # 5. Library
    songs = _songs()

    # 6. Activity
    act = _activity()

    # Build stats block
    stats_items = []
    if ping_ok:
        stats_items.append(c.stat("Server", "up", f"{ping_ms:.0f} ms", "ok"))
    else:
        stats_items.append(c.stat("Server", "DOWN", "no response", "bad"))

    if uptime:
        stats_items.append(c.stat("Container", uptime))
    else:
        stats_items.append(c.stat("Container", "unknown"))

    stats_items.append(c.stat("Songs", f"{songs:,}"))

    if db_mb is not None:
        stats_items.append(c.stat("Database", f"{db_mb:.1f} MB"))
    else:
        stats_items.append(c.stat("Database", "unknown"))

    stats_items.append(c.stat("Starts (24 h)", act["starts_24h"]))

    # Build bars block
    max_size = max(cache_mb, artwork_mb, 1)
    bars_items = [
        {"label": "Cache", "value": cache_mb, "max": max_size, "text": f"{cache_mb:.0f} MB, {cache_count:,} files"},
        {"label": "Artwork", "value": artwork_mb, "max": max_size, "text": f"{artwork_mb:.0f} MB, {artwork_count:,} files"},
    ]

    # Build kv block
    kv_items = []
    if backup_name:
        kv_items.append(["Newest backup", f"{backup_name} ({backup_age})"])
    else:
        kv_items.append(["Newest backup", "none found"])
    kv_items.append(["Backup count", backup_count])

    # Build spark block
    spark_block = {
        "type": "spark",
        "title": "Track starts, last 24 hours",
        "labels": act["hourly_labels"],
        "values": act["hourly_values"],
    }

    # Build table block for players
    table_block = {
        "type": "table",
        "title": "Players (last 7 days)",
        "cols": ["Player", "Starts", "Last seen"],
        "rows": act["players_7d"],
    }

    blocks = [
        {"type": "stats", "items": stats_items},
        {"type": "bars", "items": bars_items},
        {"type": "kv", "items": kv_items},
        spark_block,
        {"type": "line", "title": "Response time", "source": {"history": ["nav_ms"], "ranges": ["24h", "7d", "14d"]}, "names": {"nav_ms": "Navidrome"}, "unit": " ms"},
        table_block,
    ]

    # Summary
    uptime_short = uptime if uptime else "unknown"
    summary = f"{'up' if ping_ok else 'DOWN'}, {uptime_short}, {songs:,} songs, {act['starts_24h']} starts today"

    return {
        "status": status,
        "summary": summary,
        "alerts": alerts,
        "blocks": blocks,
    }


# ---- feed() for the new app (UI redesign phase 4): cheap summary for Overview, Tasks and Events (plan 12.4) ----

def feed():
    import feedkit as fk

    def snap():
        ok, ms = _ping()
        act = _activity()
        name, _age, n = _backups()
        return {"ok": ok, "ms": round(ms) if ms is not None else None, "starts_24h": act["starts_24h"], "starts_7d": act["starts_7d"],
                "songs": _songs(), "backup_age": c.file_age(os.path.join(str(_sp.ND_DATA / r"backup"), name)) if name else None,
                "backup_count": n, "container": _container_uptime(), "db_mb": _db_size_mb()}

    s = fk.bg("navidrome.snap", snap, 30)
    if not s:
        return {}
    alerts = []
    if not s["ok"]:
        alerts.append({"key": "nav-down", "level": "bad", "text": "Navidrome does not answer on port 4533", "link": "#/navidrome"})
    if s["backup_age"] is not None and s["backup_age"] > 3 * 86400:
        alerts.append({"key": "navidrome-backup-old", "level": "warn", "text": "Newest backup is %s old (older than 3 days)" % c.ago(s["backup_age"]), "link": "#/navidrome"})
    return {"alerts": alerts, "metrics": {"nav_up": s["ok"], "nav_ms": s["ms"], "song_count": s["songs"], "starts_24h": s["starts_24h"], "starts_7d": s["starts_7d"],
                                          "backup_age_s": int(s["backup_age"]) if s["backup_age"] is not None else None, "backup_count": s["backup_count"],
                                          "nav_container": s["container"], "nav_db_mb": round(s["db_mb"], 1) if s["db_mb"] is not None else None}}
