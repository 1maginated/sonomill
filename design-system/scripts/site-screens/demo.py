"""The real dashboard and the real listener page with made-up data, for the website's pictures. Standard library only.

    python design-system/scripts/site-screens/demo.py [port]        then open http://127.0.0.1:4700/dash/, /listen/ or /phone

Nothing here touches a server, a library or an account: the pages' own files are served as they are and every /api/ answer comes from
the data below. ?look=light or ?look=dark picks the look; /listen/ uses the Dusk wallpaper, and /phone is the listener page in
a frame of 390 by 780, for a browser whose window doesn't get that narrow. The listener page shows real, freely
licensed releases with their covers from site/img/covers (credits in CREDITS.md there), each used once on the site."""
import json
import mimetypes
import sys
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[3]
APP, LISTEN, COVERS = ROOT / "dashboard/static/app", ROOT / "sonoweb/static", ROOT / "site/img/covers"
H = 3600
NOW = int(time.time())


def days(counts):
    return [[(date.today() - timedelta(days=len(counts) - 1 - i)).isoformat(), n] for i, n in enumerate(counts)]


# ---------------------------------------------------------------- the dashboard
PLAYS = [22, 31, 18, 40, 36, 27, 44, 52, 29, 33, 47, 38, 41, 24]
METRICS = {
    "nav_up": True, "nav_ms": 7, "starts_24h": 41, "starts_7d": 264, "mp3_count": 2214, "song_count": 2214, "uptime_s": 6 * 86400 + 3 * H, "cpu_pct": 9, "ram_pct": 34,
    "temp_max_c": 48, "cpu_package_w": 14, "containers": {"up": 3, "total": 3, "docker_ok": True},
    "disks": {"Music": {"free_gb": 812}, "System": {"free_gb": 96}}, "disk_low_gb": {},
    "safety_checks": [{"key": k, "name": n, "level": "ok", "text": t} for k, n, t in (
        ("stability", "Hardware stability", "No unclean stops in the last 7 days"),
        ("feed:nd-backup", "Navidrome DB backup", "Newest copy is 5 h old"),
        ("feed:backup", "Sonomill backup", "Last night, 0 errors"),
        ("feed:tasks", "scheduled tasks", "12 jobs, all last results fine"),
        ("feed:plugin", "plugin starts", "Last song start 3 min ago"))],
    "scheduled_tasks": [{"name": "Playlist sync", "state": "Running", "last": "40 s ago", "next": "in 8 min"}, {"name": "Covers", "state": "Ready", "last": "5 min ago", "next": "in 25 min"}]}
FEED = {"t": NOW, "age": 0, "ms": 31, "refreshing": False, "sonomill": "",
        "health": {"state": "ok", "bad": 0, "warn": 0, "sentence": "Everything is running.", "tiers": {}, "tooling": 0},
        "badges": {"tasks": 0, "stuck": 0, "events": 0, "navidrome": "ok", "server": "ok"},
        "services": [{"name": n, "port": p, "state": "up", "tone": "ok", "ms": ms, "path": None, "source": "serverhealth"} for n, p, ms in
                     (("Navidrome", 4533, 7), ("Listener page", 4541, 4), ("Scheduler", None, None), ("AudioMuse-AI", 8010, 12))],
        "tasks": [{"id": "sync", "title": "Playlist sync", "state": "running", "age": 40, "link": "#/system/jobs", "pct": 62, "done": 5, "total": 8, "source": "tasks"},
                  {"id": "covers", "title": "Covers", "state": "waiting", "age": 300, "link": "#/system/jobs", "source": "covers"}],
        "events": [], "journal": [], "quick": [], "panels": {}, "metric_conflicts": [], "metrics": {k: {"value": v, "owner": "demo"} for k, v in METRICS.items()}}
PANELS = {
    "listening_now": {"now": {"title": "Chant to Being", "artist": "Dmitriy Samoylenko", "state": "playing"}},
    "listening": {"last7": sum(PLAYS[-7:]), "skip_rate": .13, "skipped": 58, "starts": 446, "never_played": 388, "songs": 2214, "distinct": 271, "days": [[d, n, 0] for d, n in days(PLAYS)]},
    "pipeline": {"library": 2214, "verdicts": 2214, "current": 2190, "artist_tiers": {"verified": 1964}, "evidence_songs": 2214, "rg_measured": 2201},
    "covers": {"made": 2041, "to_outpaint": 31, "square": 142, "leave_as_is": 0}}


def dash(path):
    if path == "/api/feed":
        return dict(FEED, t=time.time())
    if path == "/api/info":
        return {"local": False, "global": [], "viewer": "admin", "bound": ["127.0.0.1"], "version": ""}
    if path == "/api/panels":
        return []
    if path == "/api/history":
        return {"range": "24h", "labels": [], "series": {}}
    if path.startswith("/api/panel/"):
        pid = path[len("/api/panel/"):]
        return {"status": "ok", "summary": "", "blocks": [], "alerts": [], "folders": [], "id": pid, "title": pid, "ttl": 60, "updated": time.time(), "ms": 1, "data": PANELS.get(pid)}
    return {}


# ---------------------------------------------------------------- the listener page
MONTH = [8, 12, 5, 0, 14, 18, 9, 11, 16, 7, 13, 21, 10, 6, 15, 19, 12, 9, 17, 22, 14, 8, 11, 18, 24, 13, 10, 16, 20, 12]
HOURS = [2, 1, 0, 0, 0, 0, 1, 4, 9, 7, 5, 6, 10, 8, 6, 7, 9, 14, 18, 21, 19, 15, 9, 4]
ME = {"user": {"username": "alex", "name": "Alex", "listener": True, "is_admin": False}, "admin_dashboard": False, "onboarding": {"enabled": True, "done": True},
      "requests": {"enabled": True, "youtube_music": True, "soundcloud": True, "max_minutes": 15}}
HOME = {
    "enabled": True, "name": "Alex", "self_sources": True, "platforms": [{"id": "youtube", "name": "YouTube"}, {"id": "soundcloud", "name": "SoundCloud"}, {"id": "bandcamp", "name": "Bandcamp"}],
    "numbers": {"plays_7d": sum(MONTH[-7:]), "plays_14d": sum(MONTH[-14:]), "plays_all": 1240, "library_songs": 612, "in_sources": 640, "on_disk": 631, "age_s": 60},
    "stats": {"ready": True, "age_s": 7 * H, "plays_browser": 38, "skip_rate": .12, "skipped": 151, "starts": 1262, "days": days(MONTH), "by_hour": HOURS,
              "genres": [{"genre": "Ambient", "plays": 310, "lift": 1.8}, {"genre": "Dub techno", "plays": 244}, {"genre": "IDM", "plays": 198}, {"genre": "Deep house", "plays": 121, "lift": 1.3}],
              "artists": [{"artist": a, "plays": n} for a, n in (("Dmitriy Samoylenko", 84), ("Softspace", 71), ("Cold Colours", 55), ("CellarDoor", 43), ("Teague Cullen", 38))]},
    "taste": {"ready": True, "age_s": 5 * H, "rotation": ["Softspace", "Cold Colours"],
              "groups": [{"label": "Warm synths, steady beat", "share": .34, "trend": "rising"}, {"label": "Soft and slow", "share": .26, "trend": "steady"}, {"label": "Fast and bright", "share": .18, "trend": "cooling"}],
              "genres": [{"genre": "Synthwave", "weight": .31}, {"genre": "Lo-fi", "weight": .22}], "evidence": {"plays": 1240, "likes": 86, "skips": 151}},
    "mixes": [{"kind": "daily", "name": "Daily Mix 1", "songs": 40, "changed": "today", "cover": "hiding-place"}, {"kind": "daily", "name": "Daily Mix 2", "songs": 38, "changed": "today", "cover": "cat-eating-crickets"},
              {"kind": "discovery", "name": "Discovery", "songs": 10, "changed": "Monday", "cover": "ghost-of-john"}],
    "now": {"playing": True, "id": "n1", "title": "Chant to Being", "artist": "Dmitriy Samoylenko", "album": "The Elements of Knowledge", "cover": "elements-of-knowledge", "duration": 480, "player": "AmpSonic", "minutes_ago": 0},
    "discovery": {"on": True, "per_week": 15, "age_s": 2 * 86400, "outcomes": {"trial": 9, "kept": 4, "dropped": 2}, "picks": [{"title": "Still", "artist": "Cold Colours"}, {"title": "Lure", "artist": "Dsum"}, {"title": "Spinner", "artist": "Softspace"}]},
    "prefs": {"discovery": True, "discovery_per_week": 15, "discovery_max": 50, "onboarding_pool": "default", "pool_default": "shared", "video_mixes": "list", "video_asked": True},
    "sources": [{"id": "1", "state": "ok", "name": "Night Drive", "platform_name": "YouTube", "text": "checked 4 min ago", "downloaded": 212, "songs": 214, "removable": True}]}
FOUND = [("I Dreamt for a Brighter Sky", "Maelstrom", "The Passage", 294, "the-passage"), ("Night Dreaming", "Dmitriy Samoylenko", "Apple Juice in My Mixer", 444, "apple-juice"),
         ("Day Dreamer", "PsychoSID", "ACIDplanet Collection", 281, "acidplanet"), ("Recurring Dreams", "Softspace", "Room With A View", 562, "room-with-a-view")]
LISTENER = {"/api/me": ME, "/api/home": HOME, "/api/requests": {"quota": {"day": 7}, "items": []}, "/api/box": {"enabled": True, "length": 30, "lists": []}, "/api/route": {}, "/api/genres": {"genres": []},
            "/api/search": {"server": [dict(zip(("title", "artist", "album", "duration", "cover"), s)) for s in FOUND]}, "/api/search/online": {"results": []}}   # nothing online: those titles would be invented

LOOK = """<script>(()=>{const t=new URLSearchParams(location.search).get('look')||'%s';
localStorage.setItem('sono.look.who','alex');localStorage.setItem('sono.look@alex',JSON.stringify({theme:t,wall:'dusk',glass:60,large:false,calm:true}));localStorage.setItem('dash.theme',t);document.documentElement.dataset.theme=t})()</script>"""


class Demo(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, kind, code=200):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def file(self, root, rel, look=None):
        f = (root / rel).resolve()
        if root.resolve() not in f.parents or not f.is_file():
            return self.send(b"not found", "text/plain", 404)
        body = f.read_bytes()
        if look:
            body = body.replace(b"<head>", b"<head>" + (LOOK % look).encode(), 1)
        kind = {".js": "text/javascript", ".mjs": "text/javascript", ".webp": "image/webp", ".woff2": "font/woff2"}.get(f.suffix) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        self.send(body, kind)

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == "/phone":
            return self.send(b"<!doctype html><body style='margin:0'><iframe src='/listen/' style='border:0;display:block;width:390px;height:780px'></iframe>", "text/html")
        listening = path.startswith("/listen/") or "/listen/" in (self.headers.get("Referer") or "")
        path = path.removeprefix("/listen").removeprefix("/dash") or "/"
        if path.startswith("/api/cover/"):
            return self.file(COVERS, Path(path).name + ".webp")
        if path.startswith("/api/"):
            return self.send(json.dumps(LISTENER.get(path, {}) if listening else dash(path)).encode(), "application/json")
        if listening:
            return self.file(LISTEN, "index.html", "dark") if path == "/" else self.file(LISTEN, path.lstrip("/").removeprefix("static/"))
        return self.file(APP, "index.html", "light") if path == "/" else self.file(APP, path.lstrip("/").removeprefix("app/"))

    def do_POST(self):
        self.send(b"{}", "application/json")


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 4700
    print("http://127.0.0.1:%d/dash/, /listen/ and /phone" % port)
    ThreadingHTTPServer(("127.0.0.1", port), Demo).serve_forever()
