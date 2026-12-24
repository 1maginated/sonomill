"""Save Navidrome's "Now Playing" log lines to a permanent file (one JSON object per track start).

AmpSonic sends a now-playing ping every time a track starts, including tracks that are skipped a few seconds in.
Navidrome logs each one at the normal info level, but the lines vanish whenever the container is recreated, so this
copies them out. digest.py compares the starts with the scrobbles to count skips.

Read-only for Navidrome (only runs `docker logs`). Writes only digest/nowplaying.jsonl and digest/streams.jsonl.
Safe to run any number of times: lines already saved are skipped.

Needs the docker command and Navidrome in a container (name: navidrome, or SONO_ND_CONTAINER as in docker-compose.yml).
Where there is no docker command (inside the Sonomill container, or Navidrome installed without Docker), it says so and
exits 0: the Sonomill Bridge plugin and the now-playing poll record plays and skips there instead.

  python -m sonomill.listening.nowplaying_capture                 capture from the navidrome container
  python -m sonomill.listening.nowplaying_capture --from-file F   parse a saved log file instead (for testing)
  python -m sonomill.listening.nowplaying_capture --dry-run       show what would be added, write nothing
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
HERE = sonomill.listening.app_folder()
OUT = HERE / "digest" / "nowplaying.jsonl"
STREAMS = HERE / "digest" / "streams.jsonl"
CONTAINER = os.environ.get("SONO_ND_CONTAINER") or "navidrome"
PAIR = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)')


def unquote(v):
    if v.startswith('"') and v.endswith('"'):
        try:
            return json.loads(v)
        except ValueError:
            return v[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return v


def _when(kv):
    try:
        return datetime.strptime(kv["time"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def parse_line(line):
    """One Navidrome log line -> dict, or None when it is not a Now Playing line."""
    if "Now Playing" not in line:
        return None
    kv = {k: unquote(v) for k, v in PAIR.findall(line)}
    if kv.get("msg") != "Now Playing" or "time" not in kv or "title" not in kv:
        return None
    t = _when(kv)
    if t is None:
        return None
    return {"t": t, "user": kv.get("user", ""), "player": kv.get("player", ""),
            "artist": kv.get("artist", ""), "title": kv["title"]}


def key(r):
    return (r["t"], r["user"], r["player"], r["title"])


def parse_stream(line):
    """A 'Streaming file' log line -> dict. Added 15 Nov 2026: the current AmpSonic sends no Now Playing pings,
    but every stream request is still logged, so this is the independent record of what was played (or started)."""
    if "Streaming file" not in line:
        return None
    kv = {k: unquote(v) for k, v in PAIR.findall(line)}
    if kv.get("msg") != "Streaming file" or "time" not in kv or "title" not in kv:
        return None
    t = _when(kv)
    if t is None:
        return None
    return {"t": t, "user": kv.get("user", ""), "artist": kv.get("artist", ""), "title": kv["title"],
            "req": kv.get("requestId", "")}


def read_jsonl(path):
    rows = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    except FileNotFoundError:
        pass
    return rows


def docker_logs(exe, since):
    cmd = [exe, "logs"] + (["--since", since] if since else []) + [CONTAINER]
    p = subprocess.run(cmd, capture_output=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("docker logs failed (exit %d): %s" % (p.returncode, p.stderr.decode("utf-8", "replace").strip()[:300]))
    text = (p.stdout + b"\n" + p.stderr).decode("utf-8", "replace")
    if since:
        # 15 Nov 2026: Docker returned nothing for --since (and for very large --tail) although the container was logging.
        # Always merge a bounded tail so the capture is never silently blind; already-saved lines are skipped anyway.
        p = subprocess.run([exe, "logs", "--tail", "1000", CONTAINER], capture_output=True, timeout=120)
        text += "\n" + (p.stdout + b"\n" + p.stderr).decode("utf-8", "replace")
    return text


def append(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-file")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    old = read_jsonl(OUT)
    seen = {key(r) for r in old}
    if a.from_file:
        text = Path(a.from_file).read_text(encoding="utf-8", errors="replace")
    else:
        exe = shutil.which("docker")
        if not exe:
            print("nowplaying: no docker command here, so Navidrome's log cannot be read; nothing to do "
                  "(plays and skips come from the Sonomill Bridge plugin and the now-playing poll).")
            return 0
        last = max((r["t"] for r in old), default=None)
        since = datetime.fromtimestamp(last - 600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if last else None
        text = docker_logs(exe, since)
    new = []
    for line in text.splitlines():
        r = parse_line(line)
        if r and key(r) not in seen:
            seen.add(key(r))
            new.append(r)
    new.sort(key=lambda r: r["t"])
    if new and not a.dry_run:
        append(OUT, new)
    old_s = read_jsonl(STREAMS)
    seen_s = {(r["t"], r["req"]) for r in old_s}
    new_s = []
    for line in text.splitlines():
        r = parse_stream(line)
        if r and (r["t"], r["req"]) not in seen_s:
            seen_s.add((r["t"], r["req"]))
            new_s.append(r)
    new_s.sort(key=lambda r: r["t"])
    if new_s and not a.dry_run:
        append(STREAMS, new_s)
    dry = " (dry run, not written)" if a.dry_run else ""
    print("streams: %d new%s, %d saved in total (%s)" % (len(new_s), dry, len(old_s) + (0 if a.dry_run else len(new_s)), STREAMS))
    print("nowplaying: %d new starts%s, %d saved in total (%s)" % (len(new), dry, len(old) + (0 if a.dry_run else len(new)), OUT))
    if a.dry_run:
        for r in new[-5:]:
            print("  ", datetime.fromtimestamp(r["t"], timezone.utc).strftime("%H:%M:%SZ"), r["artist"], "-", r["title"])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("nowplaying: failed: %s" % e)
        sys.exit(1)
