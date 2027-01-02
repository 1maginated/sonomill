#!/usr/bin/env python3
r"""What a new admin does in the first ten minutes, done by a program (2 Jan 2027, roadmap 64 and 17). install.yml runs it against a
Sonomill that was just installed: with Docker, and with pipx on Linux.

    python .github/scripts/install_check.py docker     # docker compose is up in this folder
    python .github/scripts/install_check.py pipx       # `sonomill service install` has run

It makes Navidrome's first account, signs in on the listener page, presses "This is me", waits for three made-up songs to show up,
then runs the night's jobs and a backup. Nothing is downloaded from YouTube. It ends with 1 at the first thing that is wrong.
"""
import http.cookiejar
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ND, PAGE, DASH = "http://127.0.0.1:4533", "http://127.0.0.1:4541/sonomill", "http://127.0.0.1:4540"
HOW = sys.argv[1] if len(sys.argv) > 1 else "docker"
SONOMILL = ["docker", "compose", "exec", "-T", "scheduler", "sonomill"] if HOW == "docker" else ["sonomill"]
HOME = Path("sonomill-home") if HOW == "docker" else Path.home() / "sonomill-home"
MUSIC = Path("music/library") if HOW == "docker" else HOME / "music" / "library"
SONGS = [("Glass Harbour", "Nova Quay", 220), ("Paper Moons", "Marlow and Finch", 330), ("Copper Sky", "Eastbound Echo", 440)]
WHO, PW = "admin", secrets.token_urlsafe(16)
jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(url, body=None, **headers):
    """-> (status, answer); the answer is read as JSON where it is JSON."""
    h = {"Content-Type": "application/json", "X-Sonomill": "1", "X-Dash": "1", **headers}
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=h)
    try:
        with jar.open(req, timeout=60) as r:
            code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    except OSError as e:
        return 0, str(e)
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, raw.decode("utf-8", "replace")


def until(what, test, seconds=180):
    """Ask again every three seconds until test() gives something, and say how long it took."""
    t0, got = time.time(), None
    while time.time() - t0 < seconds:
        got = test()
        if got:
            print("ok    %s (%d s)" % (what, time.time() - t0), flush=True)
            return got
        time.sleep(3)
    sys.exit("WRONG %s: not within %d s" % (what, seconds))


def check(what, ok, seen=""):
    print("%s %s" % ("ok   " if ok else "WRONG", what), flush=True)
    if not ok:
        sys.exit(str(seen)[-3000:])


def run(what, *args, seconds=1200):
    p = subprocess.run([*SONOMILL, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", timeout=seconds)
    print("::group::%s\n%s\n::endgroup::" % (" ".join(args), p.stdout), flush=True)
    check(what, p.returncode == 0 and "Traceback (most recent call last)" not in p.stdout, "ended with %d\n%s" % (p.returncode, p.stdout))
    return p.stdout


def main():
    until("Navidrome answers", lambda: call(ND + "/ping")[0] == 200)
    until("the listener page answers", lambda: isinstance(call(PAGE + "/api/ping")[1], dict))
    run("every program it needs is there", "doctor")
    if HOW == "pipx":
        until("the dashboard answers", lambda: call(DASH + "/healthz")[0] == 200)

    code, d = call(ND + "/auth/createAdmin", {"username": WHO, "password": PW})
    check("Navidrome's first account", code == 200, d)
    for title, artist, hz in SONGS:
        f = MUSIC / ("%s - %s.mp3" % (artist, title))
        f.parent.mkdir(parents=True, exist_ok=True)
        made = subprocess.run([*SONOMILL[:-1], "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=%d:duration=95" % hz, "-metadata",
                               "title=" + title, "-metadata", "artist=" + artist, "-metadata", "album=" + title, "-b:a", "128k", "-f", "mp3", "-"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True)
        f.write_bytes(made.stdout)

    code, me = call(PAGE + "/api/login", {"username": WHO, "password": PW})
    check("signing in on the listener page", code == 200 and me["user"]["is_admin"] and me["admin_dashboard"], me)
    check("a new admin lands on Get started", me.get("setup_first"), me)
    code, html = call(PAGE + "/admin/")
    check("the Admin tab opens", code == 200 and "<html" in html, html)
    code, d = call(PAGE + "/admin/api/action/listeners/link_me", {"password": PW, "confirmed": True})
    check("This is me", code == 200, d)

    def step(name):
        d = call(PAGE + "/admin/api/panel/setup?fresh=1")[1]
        return next((s for s in re.findall(r'\{[^{}]*"id": "%s"[^{}]*\}' % name, json.dumps(d))), "")
    until("Get started ticks it", lambda: '"done"' in step("me"), 90)

    until("the three songs are in Navidrome", lambda: count() >= len(SONGS), 300)
    code, home = call(PAGE + "/api/home")
    check("Home on the listener page", code == 200, home)
    run("the night's jobs", "now", "nightly-digest")
    run("a backup", "script", "backup.py", "run")
    check("the backup is on disk", any((Path("sonomill-backups") if HOW == "docker" else HOME).rglob("snapshots/*")), "no snapshot found")
    code, page = call(PAGE + "/")
    check("the page is still up", code == 200 and "Sonomill" in page, page)


def count():
    code, d = call(ND + "/auth/login", {"username": WHO, "password": PW})
    if code != 200:
        return 0
    req = urllib.request.Request(ND + "/api/song?_start=0&_end=10", headers={"X-ND-Authorization": "Bearer " + d["token"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        return len(json.load(r))


if __name__ == "__main__":
    os.chdir(os.environ.get("GITHUB_WORKSPACE") or ".")
    main()
