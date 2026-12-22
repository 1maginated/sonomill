r"""sonomill/mixes/audiomuse.py, was audiomuse_client.py (30 Nov 2026, playlist box #18): a small HTTP client for the AudioMuse-AI service.

AudioMuse-AI (AGPL-3.0, https://github.com/NeptuneHub/AudioMuse-AI) runs as its own Docker stack (audiomuse\docker-compose.yaml,
set up by audiomuse_setup). Sonomill never imports or copies its code; it only calls these documented endpoints:
    POST /api/clap/search          text-to-sound search (CLAP); {"query", "limit"} -> {"results": [{item_id, title, author,
                                   similarity, mood_vector?, other_features?, top_genre?, top_mood?}]}
    POST /api/analysis/start       start (or continue) the library scan; one main task at a time
    GET  /api/last_task            the newest main task: status, progress (0-100), details
    GET  /api/health               liveness
Auth: the API_TOKEN from audiomuse\.env as "Authorization: Bearer". The URL is the playlist_box "audiomuse_url" setting
(default http://127.0.0.1:8010). AudioMuse's own Navidrome plugin is NOT used (it clashes with the Sonomill Bridge plugin).

    python -m sonomill.mixes.audiomuse status          is it up, how far is the scan
    python -m sonomill.mixes.audiomuse scan            start the library scan (runs in AudioMuse's worker, in the background)
    python -m sonomill.mixes.audiomuse search "dark phonk with heavy bass" [--limit 20]
Standard library only.
"""
import sonomill.mixes  # noqa: F401,E402  (puts the app folder on the import path)
import json, re, sys, urllib.error, urllib.request
from pathlib import Path

HERE = sonomill.mixes.app_folder()
ENV = HERE / "audiomuse" / ".env"
DEFAULT_URL = "http://127.0.0.1:8010"


class Unavailable(Exception):
    """AudioMuse is not running, not set up, or not ready (no analysis yet). Callers fall back to tag search."""


def _token(env_path=ENV):
    try:
        for line in Path(env_path).read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("API_TOKEN="):
                return line.split("=", 1)[1].strip() or None
    except OSError:
        return None
    return None


def parse_pairs(s):
    """'danceable:0.61,aggressive:0.2' (AudioMuse's mood_vector / other_features text) -> {'danceable': 0.61, ...}.
    Accepts a dict too. Bad parts are skipped; never raises."""
    if isinstance(s, dict):
        out = {}
        for k, v in s.items():
            try:
                out[str(k).strip().lower()] = float(v)
            except (TypeError, ValueError):
                pass
        return out
    out = {}
    for part in str(s or "").split(","):
        k, _, v = part.partition(":")
        try:
            out[k.strip().lower()] = float(v)
        except ValueError:
            pass
    return out


def energy_of(row):
    """A 0..1 energy guess for one search row, or None. Uses 'energy' if AudioMuse sent it, else the mood features
    (aggressive / danceable / party up, relaxed / sad down). A rough guide for the energy range, not a measurement."""
    for k in ("energy", "energy_norm"):
        v = row.get(k)
        if isinstance(v, (int, float)):
            return max(0.0, min(1.0, float(v) if v <= 1 else float(v) / 0.15))   # raw RMS energy tops out near 0.15
    f = parse_pairs(row.get("other_features"))
    f.update({k: v for k, v in parse_pairs(row.get("mood_vector")).items() if k not in f})
    up = [f[k] for k in ("aggressive", "danceable", "party", "energetic") if k in f]
    down = [f[k] for k in ("relaxed", "sad", "calm") if k in f]
    if not up and not down:
        return None
    hi = sum(up) / len(up) if up else 0.5
    lo = sum(down) / len(down) if down else 0.5
    return max(0.0, min(1.0, 0.5 + (hi - lo) / 2))


class Client:
    def __init__(self, url=DEFAULT_URL, token=None, timeout=60):
        self.url = (url or DEFAULT_URL).rstrip("/")
        self.token = token if token is not None else _token()
        self.timeout = timeout

    def _req(self, method, path, body=None, timeout=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        if self.token:
            req.add_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            msg = ""
            try:
                msg = (json.loads(e.read() or b"{}") or {}).get("error") or ""
            except Exception:
                pass
            if e.code in (503, 401, 403) or (e.code == 400 and "disabled" in str(msg).lower()):
                raise Unavailable("AudioMuse answered HTTP %d%s" % (e.code, (": " + str(msg)[:120]) if msg else "")) from None
            raise RuntimeError("AudioMuse %s %s -> HTTP %d %s" % (method, path, e.code, str(msg)[:120])) from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise Unavailable("AudioMuse not reachable at %s (%s)" % (self.url, type(e).__name__)) from None

    def health(self):
        try:
            self._req("GET", "/api/health", timeout=5)
            return True
        except Exception:
            return False

    def search(self, query, limit=50):
        """CLAP text search -> list of result dicts, best first. Raises Unavailable when AudioMuse can't answer."""
        q = re.sub(r"\s+", " ", str(query or "")).strip()[:300]
        if len(q) < 2:
            return []
        r = self._req("POST", "/api/clap/search", {"query": q, "limit": int(max(1, limit))})
        rows = r.get("results") if isinstance(r, dict) else None
        return [x for x in (rows or []) if isinstance(x, dict) and x.get("item_id")]

    def last_task(self):
        return self._req("GET", "/api/last_task", timeout=10)

    def start_scan(self):
        return self._req("POST", "/api/analysis/start", {}, timeout=30)


def scan_status(client=None):
    """{'up': bool, 'status': str, 'progress': 0-100 or None, 'note': str} for the dashboard. Never raises."""
    c = client or Client()
    try:
        t = c.last_task() or {}
    except Unavailable as e:
        return {"up": False, "status": "down", "progress": None, "note": str(e)}
    except Exception as e:
        return {"up": True, "status": "unknown", "progress": None, "note": type(e).__name__}
    det = t.get("details") if isinstance(t.get("details"), dict) else {}
    note = det.get("status_message") or det.get("message") or ""
    if not note and isinstance(det.get("log"), list) and det["log"]:
        note = str(det["log"][-1])
    prog = t.get("progress")
    return {"up": True, "status": str(t.get("status") or "unknown"), "progress": prog if isinstance(prog, (int, float)) else None,
            "note": str(note)[:200], "task_type": t.get("task_type")}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "status"
    try:
        from sonomill.mixes import playlistbox
        url = playlistbox.settings().get("audiomuse_url")
    except Exception:
        url = DEFAULT_URL
    c = Client(url)
    if cmd == "status":
        print(json.dumps(scan_status(c), indent=1))
    elif cmd == "scan":
        print(json.dumps(c.start_scan(), indent=1))
    elif cmd == "search" and len(argv) > 1:
        lim = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 20
        for i, r in enumerate(c.search(argv[1], lim), 1):
            print("%2d  %.3f  %s - %s" % (i, float(r.get("similarity") or 0), r.get("author"), r.get("title")))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
