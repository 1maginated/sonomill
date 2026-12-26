#!/usr/bin/env python3
"""Sonomill project dashboard: status and control interface, standard library only.

Serves on the Tailscale address (found automatically, retried while it is missing) and on 127.0.0.1.
Panels live in panels/*.py and are reloaded when the file changes. See README.md.
"""
import importlib.util, ipaddress, json, os, re, subprocess, sys, threading, time, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("DASH_PORT", "4540"))
LOG = HERE / "dashboard.log"
sys.path.insert(0, str(HERE))
import common  # noqa: E402
from sonomill.core import safepath  # noqa: E402  (11 Dec 2026: common put the repo folder on sys.path)
from sonomill.core.durable import replace_retry  # noqa: E402

START = time.time()
STATE = {"tailscale": None, "bound": [], "names": frozenset()}   # names: this PC's MagicDNS names (NET-03 Host allowlist)

# ---- folder browsing: names everywhere under ROOTS, contents only for safe file types -------------
ROOTS = [str(common.NAV), str(common.MUSIC)]
VIEW_ROOTS = [str(common.COVERS), str(common.DIGEST)]          # json/csv/txt/md may be read only here
IMG = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}
LOGX = {".log", ".jsonl", ".err"}                                   # logs may be read anywhere under ROOTS
DATAX = {".txt", ".md", ".csv", ".json"}
DENY = re.compile(r"secret|token|passw|credential|welcome|\.env|api[-_ ]?key|apikey|cookie|\.pem$|\.key$|\.toml$|\.ini$", re.I)   # welcome: users-admin.py may write a password into welcome.txt (22 Nov 2026, NET-03)
MAX_ENTRIES = 3000
_OWNER_IPS = {"t": 0.0, "ips": frozenset()}


def _owner_device_ips():
    """users.json "owner_device_ips" (multi-user slice 8), re-read at most once a minute; empty = trust the whole tailnet."""
    if time.time() - _OWNER_IPS["t"] > 60:
        ips = frozenset()
        try:
            raw = json.loads((common.NAV / "users.json").read_text(encoding="utf-8-sig"))
            ips = frozenset(str(x).strip() for x in (raw.get("owner_device_ips") or []) if str(x).strip())
        except Exception:
            ips = _OWNER_IPS["ips"]              # unreadable file: keep the last good list
        _OWNER_IPS.update(t=time.time(), ips=ips)
    return _OWNER_IPS["ips"]


def owner_device_ok(client):
    """7 Dec 2026 (SEC-03): a tailnet address (100.64.0.0/10) that is not one of users.json "owner_device_ips" gets nothing at
    all, reads included (file browser, logs, panels), not only the actions. An empty list keeps the old rule (whole tailnet).
    Loopback, LAN and container addresses are unaffected; the listener page's proxy comes from 127.0.0.1."""
    import ipaddress
    try:
        a = ipaddress.ip_address(str(client).split("%", 1)[0])
    except ValueError:
        return True
    if a.version != 4 or a not in ipaddress.ip_network("100.64.0.0/10"):
        return True
    allow = _owner_device_ips()
    return not allow or str(a) in allow


def _under(p, root):
    n, r = os.path.normcase(p), os.path.normcase(os.path.realpath(root)).rstrip("\\/")
    return n == r or n.startswith(r + os.sep)   # 30 Nov 2026 (packaging): os.sep, so it works off Windows too


def safe_path(raw):
    """Resolve raw to a real path inside ROOTS, or None."""
    if not raw or "\x00" in raw or not os.path.isabs(raw):      # relative paths would resolve against the server's working folder
        return None
    for r in ROOTS:                                             # 11 Dec 2026 (code scanning): one checked helper, safepath.inside
        p = safepath.inside(r, raw)
        if p:
            return p
    return None


def explorer_command(p, is_dir):
    """Argument list that opens p in Windows Explorer (or selects the file), or None for a path Explorer could read as a switch.
    11 Dec 2026 (code scanning alerts 20, 21): was one command string with p pasted in, so a name with a quote could add
    switches. Now p is its own argument and never starts with "/" or holds a quote or a line break."""
    p = str(p)
    if not p or p.startswith("/") or any(c in p for c in '"\r\n'):
        return None
    return ["explorer.exe", p] if is_dir else ["explorer.exe", "/select,", p]


def file_kind(p, name):
    ext = os.path.splitext(name)[1].lower()
    if DENY.search(name):
        return "other"
    if ext in IMG:
        return "image"
    if ext in LOGX:
        return "text"
    if ext in DATAX and any(_under(p, r) for r in VIEW_ROOTS):
        return "text"
    return "other"


def browse(raw):
    p = safe_path(raw)
    if not p:
        return None
    missing = None
    if not os.path.exists(p):                      # not created yet: show the nearest folder that exists
        missing = p
        while not os.path.exists(p):
            par = os.path.dirname(p)
            if par == p or not safe_path(par):
                return None
            p = par
    focus = None
    if os.path.isfile(p):
        focus, p = os.path.basename(p), os.path.dirname(p)
    ents, total = [], 0
    try:
        with os.scandir(p) as it:
            for e in it:
                total += 1
                if len(ents) >= MAX_ENTRIES:
                    continue
                try:
                    isd = e.is_dir()
                    st = e.stat()
                except OSError:
                    continue
                ents.append({"name": e.name, "dir": isd, "size": None if isd else st.st_size, "mtime": st.st_mtime,
                             "kind": "dir" if isd else file_kind(os.path.join(p, e.name), e.name)})
    except OSError as ex:
        return {"path": p, "error": str(ex), "entries": [], "total": 0}
    par = os.path.dirname(p)
    return {"path": p, "parent": par if (par != p and safe_path(par)) else None, "total": total,
            "capped": total > len(ents), "entries": ents, "focus": focus, "missing": missing}


def read_text(p, cap=200_000):
    size = os.path.getsize(p)
    with open(p, "rb") as f:
        if size > cap:
            f.seek(size - cap)
        data = f.read(cap)
    txt = data.decode("utf-8", "replace")
    if size > cap:
        txt = txt.split("\n", 1)[-1]
    return {"name": os.path.basename(p), "size": size, "truncated": size > cap, "mtime": os.path.getmtime(p), "text": txt}


def folders_for(pid):
    cfg = common.read_json(HERE / "folders.json", {}) or {}
    import sonopaths   # 30 Nov 2026: paths written for the original server map onto this install
    out = []
    for f in cfg.get(pid, []):
        if f.get("path"):
            p = sonopaths.local_path(f["path"])
            out.append({"label": f.get("label", p), "path": p, "exists": os.path.exists(p)})
    return out


def log(msg):
    try:
        if LOG.exists() and LOG.stat().st_size > 200_000:
            _tail = LOG.read_bytes()[-100_000:]   # audit: keep the recent half instead of wiping the log
            _nl = _tail.find(b"\n")
            LOG.write_bytes(_tail[_nl + 1:] if _nl >= 0 else b"")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def tailscale_names():
    """22 Nov 2026 (NET-03): this PC's MagicDNS names, full (your-pc.your-tailnet.ts.net) and short (pc), lowercase. Empty on any error;
    the IP addresses keep working then."""
    try:
        out = subprocess.run(["tailscale", "status", "--json", "--peers=false"], capture_output=True, text=True, timeout=5,
                             creationflags=(0x08000000 if os.name == "nt" else 0)).stdout
        full = str((json.loads(out).get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
        return frozenset({full, full.split(".")[0]}) if full else frozenset()
    except Exception:
        return frozenset()


def host_allowed(header):
    """22 Nov 2026 (NET-03, DNS rebinding): a request must name this dashboard by an address or name it really has. A page on
    another site whose name was pointed at this PC's tailnet IP still sends its own name, so it is refused on every route.
    Allowed: 127.0.0.1, localhost, the addresses this server is bound to, and this PC's MagicDNS names."""
    h = (header or "").strip().lower()
    if h.startswith("["):                            # [ipv6]:port
        h = h[1:h.find("]")] if "]" in h else ""
    else:
        h = h.rsplit(":", 1)[0]
    h = h.rstrip(".")
    if not h:
        return False
    return (h in ("127.0.0.1", "localhost") or h == STATE.get("tailscale") or h in STATE["bound"] or h in STATE["names"]
            or h in EXTRA_HOSTS)


# 30 Nov 2026 (packaging, Docker): inside a container the dashboard binds DASH_HOST (0.0.0.0) and the published port decides who
# can reach it. DASH_ALLOWED_HOSTS adds Host names/addresses people type (the address in SONO_BIND_IP). Requests arrive from the
# Docker gateway, not 127.0.0.1, so actions stay refused unless DASH_TRUSTED_NETS lists that network (opt-in; it trusts every
# program that can reach the port). Navidrome logins for the dashboard are the planned replacement (section E).
EXTRA_HOSTS = frozenset(h.strip().lower() for h in os.environ.get("DASH_ALLOWED_HOSTS", "").split(",") if h.strip())


def _trusted_nets():
    import ipaddress
    out = []
    for n in os.environ.get("DASH_TRUSTED_NETS", "").split(","):
        try:
            if n.strip():
                out.append(ipaddress.ip_network(n.strip(), strict=False))
        except ValueError:
            pass
    return tuple(out)


TRUSTED_NETS = _trusted_nets()


def tailscale_ip():
    try:
        out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=5, creationflags=(0x08000000 if os.name == "nt" else 0)).stdout.split()
        if out:
            return out[0]
    except Exception:
        pass
    try:
        out = subprocess.run(["ipconfig"], capture_output=True, text=True, timeout=5, creationflags=(0x08000000 if os.name == "nt" else 0)).stdout
        m = re.findall(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+\b", out)
        return m[0] if m else None
    except Exception:
        return None


# ---- panel registry (hot reload) -------------------------------------------------
_mods = {}
_results = {}
_locks = {}


# The owner's own panels (lab pages, experiments) live in a private folder that the repo ignores. They load like
# any other panel, and they never show to an admin who comes through the listener page (hidden_panels()).
LOCAL_PANELS = Path(os.environ.get("SONOMILL_LOCAL_PANELS") or (common.NAV / "local" / "panels"))


def _panel_files():
    """(cache key, path, local?) for every panel file: the shipped folder first, then the private one."""
    out = []
    for folder, local in ((HERE / "panels", False), (LOCAL_PANELS, True)):
        try:
            files = sorted(folder.glob("*.py")) if folder.is_dir() else []
        except OSError:
            files = []
        out += [(("local/" if local else "") + f.name, f, local) for f in files if not f.name.startswith("_")]
    return out


def load_panels():
    found = {}
    for key, f, local in _panel_files():
        mt = f.stat().st_mtime
        cur = _mods.get(key)
        if not cur or cur[0] != mt:
            try:
                spec = importlib.util.spec_from_file_location(("panel_local_" if local else "panel_") + f.stem, f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                cur = (mt, mod, None, local)
                _results.pop(getattr(mod, "ID", f.stem), None)
            except Exception:
                cur = (mt, None, traceback.format_exc(), local)
                log("panel load failed: " + key)
            _mods[key] = cur
        found[key] = cur
    for name in list(_mods):
        if name not in found:
            del _mods[name]
    panels = []
    for name, (mt, mod, err, local) in found.items():
        pid = getattr(mod, "ID", Path(name).stem) if mod else Path(name).stem
        panels.append({"id": pid, "title": getattr(mod, "TITLE", pid) if mod else name,
                       "order": getattr(mod, "ORDER", 100) if mod else 999,
                       "ttl": getattr(mod, "TTL", 30) if mod else 60, "mod": mod, "err": err,
                       # UI redesign (optional panel metadata, see UI_REDESIGN_IMPLEMENTATION_PLAN.md section 12.4)
                       "page": getattr(mod, "PAGE", None) if mod else None, "tab": getattr(mod, "TAB", None) if mod else None,
                       "slot": getattr(mod, "SLOT", "main") if mod else "main", "segment": getattr(mod, "SEGMENT", None) if mod else None,
                       "icon": getattr(mod, "ICON", None) if mod else None, "wide": bool(getattr(mod, "WIDE", False)) if mod else False,
                       "has_feed": callable(getattr(mod, "feed", None)) if mod else False,
                       "has_act": callable(getattr(mod, "act", None)) if mod else False,
                       "mtime": int(mt or 0), "local": local})   # UI-01 phase 2 (20 Nov 2026): the Workbench marks panels whose file has not changed for 14 days
    panels.sort(key=lambda p: (p["order"], p["id"]))
    return panels


_bg_busy = set()
_bg_guard = threading.Lock()


def _panel_ttl(p):
    # 21 Nov 2026 (redesign): honour the panel's own TTL (5 s to 5 min). It used to be capped at 10 s, so slow panels
    # (scheduled tasks 7.8 s of PowerShell, server health 4.7 s, git 3.4 s) ran again on almost every view.
    return max(5, min(int(p.get("ttl") or 30), 300))


def _refresh_in_background(pid):
    with _bg_guard:
        if pid in _bg_busy:
            return
        _bg_busy.add(pid)

    def go():
        try:
            run_panel(pid, fresh=True)
        except Exception:
            log("background refresh of %s failed: %s" % (pid, traceback.format_exc().strip().splitlines()[-1]))
        finally:
            with _bg_guard:
                _bg_busy.discard(pid)
    threading.Thread(target=go, daemon=True).start()


_forgot = {}     # pid -> when an action last changed that panel's state


def forget(pid):
    """Drop a panel's cached answer after an action. 21 Dec 2026 (onboarding testing, 15): a background refresh that had
    started before the action could store the old answer right after, so Home showed "Setup: 1 of 4" after "Don't show this
    again"; run_panel() now keeps only answers computed after the last forget()."""
    _forgot[pid] = time.time()
    _results.pop(pid, None)


def run_panel(pid, fresh=False):
    """A panel's get() result. Stale-while-revalidate: a cached result past its TTL is returned at once (with stale_s, its age)
    and refreshed in the background; only the first call ever, or fresh=True (after an action), waits for get()."""
    panels = {p["id"]: p for p in load_panels()}
    p = panels.get(pid)
    if not p:
        return None
    c = _results.get(pid)
    if c and not fresh:
        age = time.time() - c[0]
        if age < _panel_ttl(p) * 0.8:
            return c[1]
        _refresh_in_background(pid)
        return dict(c[1], stale_s=int(age))
    lock = _locks.setdefault(pid, threading.Lock())
    with lock:
        c = _results.get(pid)
        if c and not fresh and time.time() - c[0] < _panel_ttl(p) * 0.8:
            return c[1]
        if c and fresh and time.time() - c[0] < 1.0:      # another caller refreshed it a moment ago
            return c[1]
        t0 = time.time()
        try:
            if p["err"]:
                raise RuntimeError(p["err"])
            res = p["mod"].get() or {}
        except Exception:
            tb = traceback.format_exc()
            log(f"panel {pid} error: {tb.splitlines()[-1]}")
            # 7 Dec 2026 (SEC-07): the cached panel answer is also sent to proxied admins over the public page; the full
            # traceback stays in the log, the panel shows only its last line
            res = {"status": "bad", "summary": "panel error",
                   "blocks": [{"type": "text", "text": tb.strip().splitlines()[-1][:300] + "\n(details in the dashboard log)",
                               "tone": "bad"}],
                   "alerts": [{"level": "bad", "text": f"Dashboard panel '{pid}' failed: {tb.strip().splitlines()[-1]}"}]}
        res.setdefault("folders", folders_for(pid))
        res.update({"id": pid, "title": p["title"], "ttl": p["ttl"],
                    "updated": time.time(), "ms": int((time.time() - t0) * 1000)})
        if t0 >= _forgot.get(pid, 0):
            _results[pid] = (time.time(), res)
        return res


# ---- Ask box (askbox.py, 7 Dec 2026): the data it reads, all of it already computed elsewhere -----------------------------
def _cached_panel(pid):
    """A panel's last result without waiting or starting it (the Ask box lists every card; a cold one is simply left out)."""
    c = _results.get(pid)
    return c[1] if c else None


def _last_runs():
    if str(HERE.parent) not in sys.path:
        sys.path.append(str(HERE.parent))
    from sonomill.ops import runlog
    return runlog.last()


_ai_cache = {"t": 0.0, "v": None}


def _ai_state():
    """The AI backend's state, checked at most every 20 s."""
    if _ai_cache["v"] is None or time.time() - _ai_cache["t"] > 20:
        import askbox, sonopaths
        from sonomill.core import sonokeys
        base = sonopaths.llm_base()
        hdr = sonokeys.llm_headers((base or "") + "/models") if base else {}
        _ai_cache.update(t=time.time(), v=askbox.backend_state(base, sonopaths.AI_BACKEND, hdr))
    return _ai_cache["v"]


def _ask_llm(proxied=False):
    """(model call, note) for the Ask box. The call is None when no model can answer now; the note then says why. 13 Dec 2026
    (roadmap item 24, lmwake.py): when LM Studio isn't running on this PC or the named model isn't loaded, that is started in
    the background (config "assistant": {"wake": true}, the default) and this question gets the facts with "Starting the AI
    model"; the next one gets the model."""
    import askbox, sonopaths
    from sonomill.core import sonokeys
    if str(HERE.parent) not in sys.path:
        sys.path.append(str(HERE.parent))
    # 21 Dec 2026 (roadmap 63 step 3): a cloud service first in the Ask box's order answers, this PC's model after it
    ch = askbox.ask_order(pick_model=lambda b: common.assistant_model() or sonopaths.LLM_MODEL or
                          ((_ai_state().get("loaded") or [""])[0]))
    if ch is not None:
        return askbox.chain_llm(ch, timeout=askbox.timeout_for(proxied)), None
    base = sonopaths.llm_base()
    if not base:
        return None, None
    model = common.assistant_model() or sonopaths.LLM_MODEL
    from sonomill.models import lmwake
    wake, idle_min = common.assistant_wake()
    ready, note = lmwake.prepare(base, model, sonokeys.llm_headers(base + "/models"), sonopaths.AI_BACKEND, wake=wake,
                                 ttl_s=idle_min * 60, on_done=lambda res: _ai_cache.update(v=None))
    if not ready:
        return None, note
    if not model:
        st = _ai_state()
        model = (st.get("loaded") or [""])[0] if st.get("reachable") else ""
    return askbox.make_llm(base, model, sonokeys.llm_headers(base + "/chat/completions"), timeout=askbox.timeout_for(proxied)), None


# ---- Dashboard app: static files, action dispatcher, feed ------------------------------
STATIC_APP = HERE / "static" / "app"
STATIC_MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
               ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon",
               ".json": "application/json; charset=utf-8", ".txt": "text/plain; charset=utf-8",
               ".mp4": "video/mp4", ".webm": "video/webm"}
PANEL_META = ("page", "tab", "slot", "segment", "icon", "wide", "has_feed", "has_act", "mtime")
import feedlib  # noqa: E402
feedlib.configure(load_panels, run_panel, lambda m: log(m), lambda: {p["id"]: p.get("page") for p in load_panels()})


def static_file(rel):
    """Map the part after /app/ to a real file under static/app, or None. Anything that could leave that folder is refused."""
    rel = urllib.parse.unquote(rel)
    if not rel or "\x00" in rel or "\\" in rel or ":" in rel or rel.startswith("/"):
        return None
    if any(seg in ("", ".", "..") for seg in rel.split("/")):
        return None
    ext = os.path.splitext(rel)[1].lower()
    if ext not in STATIC_MIME:
        return None
    p = safepath.inside(STATIC_APP, *rel.split("/"))
    if not p or not os.path.isfile(p):
        return None
    return p, STATIC_MIME[ext]


# ---- 30 Nov 2026 (admin split): Navidrome admins reach this dashboard through the listener page ------------------------------
# sonoweb (the /sonomill page) checks the Navidrome login and the admin flag, then forwards the request here from 127.0.0.1 with
# X-Sonomill-Proxy: <the secret in dashboard/proxy.token>. Such a request is never "this PC": require_local() actions fail, the
# owner-only areas below are refused, and the hidden panels never appear in /api/panels, /api/feed or /api/panel/<id>.
PROXY_TOKEN = HERE / "proxy.token"
# 13 Dec 2026 (roadmap item 18, owner's decision: admins are owners): admins reach everything the owner does. The security camera
# (13 Dec), the Photos page with its Immich panel (14 Dec, item 35) and the classic /legacy page (14 Dec, owner's decision) were
# removed, so nothing is denied by path now.
PROXY_DENY = ()
PAIR_HEADER = "X-Sonomill-Pair"   # 16 Dec 2026: a Worker pairing passed on by the listener page (adminproxy.pair)
# 15 Dec 2026 (owner's decision): the classic cover review (/review, /api/review/*, panel "review") was removed; Library > Cover
# review (/api/cover-review/*, panel cover_review_ai) is the only one and is open to the Admin tab.
# Panels from the private folder (LOCAL_PANELS) are hidden too, without being named here. The cover experiments, model
# bench and design lab stay named until every server has moved its copies into local/panels.
PROXY_HIDDEN = set()
_ptok = {"mt": None, "v": None}


def backdrop_stem(proxied_user=None):
    """File name (no extension) of an uploaded wallpaper in static/app. The owner (this PC, tailnet) keeps user-backdrop; an
    admin coming through the listener page gets user-backdrop-<their Navidrome name>, letters, digits, - and _ only."""
    if proxied_user is None:
        return "user-backdrop"
    name = re.sub(r"[^a-z0-9_-]", "", str(proxied_user).lower())[:40]
    return "user-backdrop-" + (name or "admin")


def proxy_token():
    try:
        mt = PROXY_TOKEN.stat().st_mtime
    except OSError:
        return None
    if _ptok["mt"] != mt:
        _ptok.update(mt=mt, v=PROXY_TOKEN.read_text(encoding="ascii").strip() or None)
    return _ptok["v"]


def proxy_ok(client, header):
    import hmac
    tok = proxy_token()
    return bool(tok and header and client == "127.0.0.1" and hmac.compare_digest(str(header), tok))


# 1 Dec 2026 (owner ask): owner-only services are never named to a proxied admin. Immich (the owner's photo server) showed in
# System > Logs (a scope), the Docker table, service rows, alerts and history series. 14 Dec 2026: Sonomill no longer watches
# Immich, but the owner's own Docker table and health_services may still name it, so the scrub stays. Every JSON answer to a proxied request
# goes through scrub_owner_only(): list entries (rows, alerts, scopes, table rows) that name one are dropped, and so are dict
# keys that name one (immich_ms, badges.immich, empty_scopes.Immich). The local dashboard on this PC is unchanged.
PROXY_SCRUB = ("immich",)


def _names_owner_only(x):
    if isinstance(x, str):
        low = x.lower()
        return any(w in low for w in PROXY_SCRUB)
    if isinstance(x, dict):
        return any(isinstance(v, str) and _names_owner_only(v) for v in x.values())
    if isinstance(x, (list, tuple)):
        return any(isinstance(v, str) and _names_owner_only(v) for v in x)
    return False


def scrub_owner_only(obj):
    if isinstance(obj, list):
        return [scrub_owner_only(x) for x in obj if not _names_owner_only(x)]
    if isinstance(obj, dict):
        return {k: scrub_owner_only(v) for k, v in obj.items() if not (isinstance(k, str) and _names_owner_only(k))}
    return obj


def hidden_panels():
    """Panel ids an admin on the listener page never sees: PROXY_HIDDEN plus every panel from the private folder."""
    try:
        return PROXY_HIDDEN | {p["id"] for p in load_panels() if p.get("local")}
    except Exception:
        return set(PROXY_HIDDEN)


def installed_version():
    """The Sonomill version on disk now (updatecheck.installed: its git tag lookup is kept for a minute), or "" when it
    can't be read. Sent with every status feed (16 Dec 2026) so an admin page loaded before an update says to reload."""
    try:
        import updatecheck
        return updatecheck.installed()
    except Exception:
        return ""


def strip_hidden(obj, _hide=None):
    """Drop every feed or panel entry that comes from a hidden panel (dicts with source/id in hidden_panels())."""
    hide = hidden_panels() if _hide is None else _hide

    def hidden(x):
        if not isinstance(x, dict):
            return False
        tags = (x.get("source"), x.get("id"), x.get("owner"), x.get("panel"), str(x.get("name") or "").lower())
        return any(t in hide for t in tags if isinstance(t, str))
    if isinstance(obj, list):
        return [strip_hidden(x, hide) for x in obj if not hidden(x)]
    if isinstance(obj, dict):
        return {k: strip_hidden(v, hide) for k, v in obj.items() if k not in hide and not hidden(v)}
    return obj


class _Confirm(Exception):
    pass


class _Http(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


class ActionCtx:
    """Handed to a panel's act(): who is asking, plus the helpers that make the server enforce the rules."""
    def __init__(self, handler):
        self.is_local, self.is_tailnet, self.client = handler._is_local(), handler._is_tailnet(), handler.client_address[0]
        # 30 Nov 2026 (admin split): who is acting. A proxied admin's Navidrome login (checked by the listener page); else the owner.
        self.proxied = bool(getattr(handler, "_proxied", False))
        self.user = (handler.headers.get("X-Sonomill-User") or "admin") if self.proxied else "owner"

    def require_local(self):
        if not self.is_local:
            raise _Http(403, "This action only works from the server PC itself.")

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, msg):
        log("action from %s%s: %s" % (self.client, " (admin %s via listener page)" % self.user if self.proxied else "", msg))


_test_mod = {}


def action_module(pid):
    """The panel module with that id, or (only when DASH_TEST_ACTIONS=1) the throw-away panels/_test_action.py."""
    for p in load_panels():
        if p["id"] == pid:
            return p["mod"]
    if pid == "_test_action" and os.environ.get("DASH_TEST_ACTIONS") == "1":
        f = HERE / "panels" / "_test_action.py"
        if f.exists():
            mt = f.stat().st_mtime
            if _test_mod.get("mt") != mt:
                spec = importlib.util.spec_from_file_location("panel__test_action", f)
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                _test_mod.update(mt=mt, mod=m)
            return _test_mod["mod"]
    return None


# ---- http --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "NavDash/1"

    def log_message(self, *a):
        pass

    def parse_request(self):
        """22 Nov 2026 (NET-03): refuse a foreign Host header before any route runs (GET, POST and every other method)."""
        if not super().parse_request():
            return False
        self._proxied = False
        if self.headers.get("X-Sonomill-Proxy") is not None:          # 30 Nov 2026 (admin split)
            path = self.path.split("?")[0]
            pid = path.split("/")[3] if path.startswith(("/api/panel/", "/api/action/")) and path.count("/") >= 3 else ""
            if not proxy_ok(self.client_address[0], self.headers.get("X-Sonomill-Proxy")):
                self.close_connection = True
                self._send(403, {"error": "bad proxy token"})
                return False
            if path.startswith(PROXY_DENY) or pid in hidden_panels():
                self._send(403, {"error": "This part of the dashboard only opens on the server PC itself."})
                return False
            self._proxied = True
        if not self._proxied and not owner_device_ok(self.client_address[0]):     # 7 Dec 2026 (SEC-03)
            self.close_connection = True
            self._send(403, {"error": "This dashboard only opens on the owner's own devices.", "code": "NOT_OWNER_DEVICE"})
            return False
        if not host_allowed(self.headers.get("Host")):
            self.close_connection = True
            self._send(421, {"error": "Unknown host name. Open the dashboard by this PC's address or its Tailscale name.",
                             "code": "HOST_UNKNOWN"})
            return False
        return True

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self._drain()
        if isinstance(body, (dict, list)) and getattr(self, "_proxied", False):
            body = scrub_owner_only(body)
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=str)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _is_local(self):
        if getattr(self, "_proxied", False):          # an admin signed in on the listener page: never "this PC"
            return False
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].lower()
        if TRUSTED_NETS and host_allowed(self.headers.get("Host")):
            import ipaddress
            try:
                if any(ipaddress.ip_address(self.client_address[0]) in n for n in TRUSTED_NETS):
                    return True
            except ValueError:
                pass
        return self.client_address[0] == "127.0.0.1" and host in ("127.0.0.1", "localhost")

    def _is_loopback(self):
        """A request originating on this machine itself, never a trusted remote host or listener proxy."""
        if getattr(self, "_proxied", False):
            return False
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        try:
            import ipaddress
            loopback = ipaddress.ip_address(self.client_address[0]).is_loopback
        except ValueError:
            return False
        return loopback and host in ("127.0.0.1", "localhost", "::1")

    def _is_tailnet(self):
        """A tailnet device the dashboard trusts. 21 Nov 2026 (multi-user slice 8, docs/MULTI_USER_PLAN.md 5.8): once other
        listeners can reach this PC, only the owner's own devices may use the dashboard. users.json
        "owner_device_ips": [...] lists them; while that list is empty or missing, any 100.64.0.0/10 address is trusted,
        exactly as before (feedhealth.py warns about that while multi-user is on)."""
        if getattr(self, "_proxied", False):          # the listener page checked the Navidrome admin login
            return True
        import ipaddress
        try:
            if ipaddress.ip_address(self.client_address[0]) not in ipaddress.ip_network("100.64.0.0/10"):
                return False
        except ValueError:
            return False
        allow = _owner_device_ips()
        return not allow or self.client_address[0] in allow

    def _drain(self, cap=65536):
        """15 Dec 2026: read what is left of a request body before answering. A POST refused before its body is read (a missing
        X-Dash header, a wrong address) left the body unread; Windows then resets the connection when it closes, and the
        client sees "connection aborted" instead of the 403 (the test_askbox flake on CI). A body over `cap` is not read:
        the connection is closed after the answer instead."""
        # one handler serves every request on a kept-alive connection, so the marks name this request's headers
        if getattr(self, "_drained", None) is self.headers or self.command not in ("POST", "PUT", "PATCH"):
            return
        self._drained = self.headers
        done = self._body_read[1] if getattr(self, "_body_read", (None,))[0] is self.headers else 0
        try:
            left = int(self.headers.get("Content-Length") or 0) - done
        except (ValueError, TypeError):
            left = 0
        if left <= 0:
            return
        if left > cap:
            self.close_connection = True
            return
        try:
            self.rfile.read(left)
        except OSError:
            self.close_connection = True

    def _json(self, cap):
        """Read a small JSON object body; None when the length or the JSON is bad."""
        try:
            n = max(0, min(int(self.headers.get("Content-Length") or 0), cap))
            raw = self.rfile.read(n)
            self._body_read = (self.headers, len(raw))
            body = json.loads(raw or b"{}")
        except (ValueError, TypeError):
            return None
        return body if isinstance(body, dict) else None

    def _worker_pair(self):
        """14 Dec 2026 (item 37): a Worker's installer sends the pairing code from Settings > Worker (worker_pairing.py).
        Not an owner device and not signed in, so the code is the check: single use, 10 minutes, 5 wrong tries, rate
        limited, private addresses only. Never through the listener page's Admin tab proxy.
        16 Dec 2026 (owner's real run): the installer could not reach port 4540 when the dashboard listens on this PC only,
        so the listener page now passes a pairing on (sonoweb/server.py, adminproxy.pair): a valid proxy token plus
        X-Sonomill-Pair with the Worker's address as the listener page saw it. The Admin tab's proxy never passes that header
        on, so a browser can't use it; the code and the private-address rule still decide."""
        client = self.client_address[0]
        if getattr(self, "_proxied", False) and self.headers.get(PAIR_HEADER):
            try:
                client = str(ipaddress.ip_address(self.headers.get(PAIR_HEADER).strip()))
            except ValueError:
                return self._send(400, {"error": "bad address"})
        elif self.headers.get("X-Sonomill-Proxy") or not host_allowed(self.headers.get("Host")):
            self.close_connection = True
            return self._send(403, {"error": "Pair from the Worker computer, using this server's address."})
        body = self._json(2048)
        if body is None:
            return self._send(400, {"error": "bad json"})
        from sonomill.worker import pairing as worker_pairing
        code, out = worker_pairing.redeem(body.get("code"), client, body.get("port"),
                                          body.get("name"), body.get("profile"), body.get("address"))
        log("worker pairing from %s%s: %s" % (client, " via the listener page" if client != self.client_address[0] else "",
                                             "paired" if code == 200 else code))
        return self._send(code, out)

    def _worker_self(self):
        """14 Dec 2026 (item 41e): the Worker computer's own window asks how it stands, or pauses or resumes it (worker_self.py).
        The Worker token is the check; private addresses only, rate limited. Never through the Admin tab's proxy.
        16 Dec 2026: the listener page passes the window's call on (sonoweb/server.py, adminproxy.worker_self) the same way
        as a pairing: a valid proxy token plus X-Sonomill-Pair with the Worker's address as that page saw it."""
        client = self.client_address[0]
        if getattr(self, "_proxied", False) and self.headers.get(PAIR_HEADER):
            try:
                client = str(ipaddress.ip_address(self.headers.get(PAIR_HEADER).strip()))
            except ValueError:
                return self._send(400, {"error": "bad address"})
        elif self.headers.get("X-Sonomill-Proxy") or not host_allowed(self.headers.get("Host")):
            self.close_connection = True
            return self._send(403, {"error": "Ask from the Worker computer, using this server's address."})
        body = self._json(1024)
        if body is None:
            return self._send(400, {"error": "bad json"})
        from sonomill.worker import window as worker_self
        code, out = worker_self.handle(body, self.headers.get("Authorization"), client, log)
        if code != 200:
            log("worker window from %s: %s" % (client, code))
        return self._send(code, out)

    def _ask(self):
        """Ask box (askbox.py, 7 Dec 2026): read-only questions about the dashboard's own data. This PC, the tailnet or a Navidrome
        admin through the listener page (whose answers never include hidden panels or owner-only names), POST with X-Dash."""
        if not common.assistant_enabled():
            return self._send(404, {"error": "The Ask box is switched off (dashboard config.json \"assistant\": {\"enabled\": true}).",
                                    "code": "ASK_OFF"})
        if not (self._is_local() or self._is_tailnet()) or self.headers.get("X-Dash") != "1":
            return self._send(403, {"error": "The Ask box only works from this PC, your Tailscale devices or the Admin tab."})
        body = self._json(16384)
        if body is None:
            return self._send(400, {"error": "bad json"})
        import askbox
        hist = body.get("history") if isinstance(body.get("history"), list) else []
        ctx = askbox.Context(snapshot=feedlib.snapshot, panels=load_panels, panel=run_panel, cached=_cached_panel,
                             hidden=hidden_panels() if self._proxied else (), runs=_last_runs, models=_ai_state)
        try:
            llm, note = _ask_llm(self._proxied)
            res = askbox.ask_once(body.get("q"), hist, ctx, llm=llm, note=note)
        except askbox.Busy as e:
            return self._send(429, {"error": str(e)})
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        log("ask from %s (%s, %ss)" % ("admin " + str(self.headers.get("X-Sonomill-User") or "?")[:40] if self._proxied else self.client_address[0], res["mode"], res["secs"]))
        return self._send(200, res)


    def _cover_audit(self, method, route, q):
        """Local-only library artwork inventory. It reads audio and writes only review flags, never music files or tags."""
        if not self._is_loopback():
            return self._send(403, {"error": "The library cover audit is local to the server."})
        import cover_audit as CA
        if method == "GET":
            if route == "/api/cover-audit/list":
                try:
                    return self._send(200, CA.listing((q.get("offset") or [0])[0], (q.get("limit") or [32])[0],
                                                  (q.get("q") or [""])[0], (q.get("flagged") or [""])[0] == "1",
                                                  (q.get("refresh") or [""])[0] == "1"))
                except (TypeError, ValueError):
                    return self._send(400, {"error": "offset and limit must be numbers"})
            if route == "/api/cover-audit/img":
                data = CA.image((q.get("id") or [""])[0])
                return self._send(200, data, "image/jpeg") if data else self._send(404, {"error": "no current artwork"})
            if route == "/api/cover-audit/export":
                return self._send(200, CA.export_flags())
            return self._send(404, {"error": "not found"})
        if method != "POST" or route != "/api/cover-audit/flag":
            return self._send(404, {"error": "not found"})
        if self.headers.get("X-Dash") != "1":
            return self._send(403, {"error": "missing X-Dash header"})
        body = self._json(4096)
        if body is None:
            return self._send(400, {"error": "bad json"})
        ok, msg = CA.set_flag(str(body.get("id") or ""), body.get("flagged"), body.get("issues"), body.get("note", ""))
        return self._send(200 if ok else 400, {"ok": ok, "error": "" if ok else msg})

    def _send_static(self, p, ctype):
        """Serve static assets with ETags; stream video byte ranges without buffering whole wallpapers."""
        st = os.stat(p)
        etag = '"%x-%x"' % (st.st_mtime_ns, st.st_size)
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        size = st.st_size
        is_video = ctype in ("video/mp4", "video/webm")
        range_header = self.headers.get("Range") if is_video else None
        if range_header and self.headers.get("If-Range") not in (None, etag):
            range_header = None
        start, end = 0, size - 1
        code = 200
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match or (not match.group(1) and not match.group(2)) or size == 0:
                start, end = -1, -1
            elif match.group(1):
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else size - 1
                if start >= size or end < start:
                    start, end = -1, -1
                else:
                    end = min(end, size - 1)
            else:
                suffix = int(match.group(2))
                if suffix <= 0:
                    start, end = -1, -1
                else:
                    start, end = max(0, size - suffix), size - 1
            if start < 0:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            code = 206
        length = max(0, end - start + 1)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "no-cache")
        if is_video:
            self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        if length:
            with open(p, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining:
                    chunk = f.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

    def _action(self, route):
        """POST /api/action/<panel>/<action>: the generic dispatcher. The gate runs here, before any panel code, and is the same as the
        laptop switch and git buttons: this PC or the tailnet, plus X-Dash. The panel's act(action, body, ctx) returns (http_code, dict)."""
        # 22 Nov 2026 (DX review): one message per cause; the missing header used to be reported as a location problem
        if not (self._is_local() or self._is_tailnet()):
            return self._send(403, {"error": "Actions only work from this PC or your Tailscale devices.", "code": "ACTION_ORIGIN"})
        if self.headers.get("X-Dash") != "1":
            return self._send(403, {"error": "Missing header X-Dash: 1. The dashboard pages send it; a script calling "
                                             "POST /api/action/<panel>/<action> must add it.", "code": "ACTION_HEADER"})
        parts = route[len("/api/action/"):].split("/")
        if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", x) for x in parts):
            return self._send(404, {"error": "not found"})
        pid, act = parts
        mod = action_module(pid)
        if mod is None or not callable(getattr(mod, "act", None)):
            return self._send(404, {"error": "not found"})
        body = self._json(65536)
        if body is None:
            return self._send(400, {"error": "bad json"})
        try:
            code, res = mod.act(act, body, ActionCtx(self))
        except _Confirm as c:
            return self._send(409, {"needs_confirm": str(c)})
        except _Http as h:
            return self._send(h.code, {"error": h.msg})
        except Exception:
            log("action %s/%s error: %s" % (pid, act, traceback.format_exc().splitlines()[-1]))
            return self._send(500, {"error": "action failed"})
        forget(pid)                         # the next fetch of this panel recomputes instead of serving the old state (21 Nov 2026: only
                                            # this panel; clearing every cache made the next view wait for all the slow panels again)
        log("action %s/%s from %s -> %s" % (pid, act, self.client_address[0], code))
        return self._send(code, res)

    def _reset(self, route):
        """POST /api/reset/<op> (14 Dec 2026, item 27 forgot password; dashboard/resetapi.py). Only the listener page calls it: a
        valid proxy token (checked in parse_request) plus X-Sonomill-Reset: 1, which the Admin tab's proxy never passes on, so
        neither a browser nor an admin page can reach these. Everything else gets a plain 404."""
        if not getattr(self, "_proxied", False) or self.headers.get("X-Sonomill-Reset") != "1":
            return self._send(404, {"error": "not found"})
        op = route[len("/api/reset/"):]
        if not re.fullmatch(r"[a-z_]{1,20}", op):
            return self._send(404, {"error": "not found"})
        body = self._json(8192)
        if body is None:
            return self._send(400, {"error": "bad json"})
        import resetapi
        try:
            code, res = resetapi.handle(op, body, log)
        except Exception:
            log("reset %s error: %s" % (op, traceback.format_exc().splitlines()[-1]))
            return self._send(500, {"error": "reset failed"})
        if code == 200 and op in ("request", "finish", "answer"):      # a new request shows on the next look (25 Dec 2026)
            forget("listeners")
        return self._send(code, res)

    def do_POST(self):
        try:
            route = self.path.split("?")[0]
            if route == "/api/worker/pair":
                return self._worker_pair()
            if route == "/api/worker/self":
                return self._worker_self()
            if route.startswith("/api/action/"):
                return self._action(route)
            if route.startswith("/api/reset/"):
                return self._reset(route)
            if route.startswith("/api/cover-audit/"):
                return self._cover_audit("POST", route, {})
            # 14 Dec 2026: POST /api/laptop and /api/brain/* were removed with the classic page, their only caller. The laptop switch
            # and the brain playlist buttons are panel actions now (laptop_power, brain_slate).
            if route == "/api/backdrop":
                # Wallpaper upload (Settings > Configuration): local PC or tailnet only, X-Dash header.
                # 2 Dec 2026: admins on the listener page's Admin tab may upload too, each into a file of their own
                # (user-backdrop-<name>.jpg), so one admin's wallpaper never replaces the owner's or another admin's.
                stem = backdrop_stem(self.headers.get("X-Sonomill-User") if self._proxied else None)
                if not (self._is_local() or self._is_tailnet()) or self.headers.get("X-Dash") != "1":
                    return self._send(403, {"error": "Changing the wallpaper only works from this PC or your Tailscale devices."})
                try:
                    too_big = int(self.headers.get("Content-Length") or 0) > 34_000_000
                except ValueError:
                    too_big = True
                if too_big:
                    return self._send(413, {"error": "That wallpaper is too large (video limit 24 MB)."})
                body = self._json(34_000_000)
                if body is None:
                    return self._send(400, {"error": "bad json"})
                import base64
                if body.get("clear") is True:
                    for e in ("jpg", "mp4", "webm"):
                        old = safepath.inside(STATIC_APP, "%s.%s" % (stem, e))
                        try:
                            if old:
                                os.unlink(old)
                        except FileNotFoundError:
                            pass
                    log("wallpaper cleared from " + self.client_address[0])
                    return self._send(200, {"url": ""})
                img = body.get("image")
                video = body.get("video")
                if isinstance(img, str) and img.startswith("data:image/jpeg;base64,"):
                    kind, ext, prefix = "image", "jpg", "data:image/jpeg;base64,"
                elif isinstance(video, str) and video.startswith("data:video/mp4;base64,"):
                    kind, ext, prefix = "mp4", "mp4", "data:video/mp4;base64,"
                elif isinstance(video, str) and video.startswith("data:video/webm;base64,"):
                    kind, ext, prefix = "webm", "webm", "data:video/webm;base64,"
                else:
                    return self._send(400, {"error": "send a JPEG, MP4 or WebM wallpaper"})
                try:
                    raw = base64.b64decode((img if kind == "image" else video).split(",", 1)[1], validate=True)
                except ValueError:
                    return self._send(400, {"error": "the wallpaper data is damaged"})
                valid = (kind == "image" and len(raw) <= 3_000_000 and raw[:3] == b"\xff\xd8\xff")
                valid = valid or (kind == "mp4" and len(raw) <= 24_000_000 and len(raw) > 12 and raw[4:8] == b"ftyp")
                valid = valid or (kind == "webm" and len(raw) <= 24_000_000 and raw[:4] == b"\x1a\x45\xdf\xa3")
                if not valid:
                    return self._send(400, {"error": "unsupported or invalid wallpaper (JPEG 3 MB, MP4/WebM 24 MB max)"})
                dest_s = safepath.inside(STATIC_APP, "%s.%s" % (stem, ext))
                tmp_s = safepath.inside(STATIC_APP, "%s.tmp.%s" % (stem, ext))
                if not dest_s or not tmp_s:
                    return self._send(400, {"error": "bad wallpaper name"})
                dest = Path(dest_s)
                with open(tmp_s, "wb") as fh:
                    fh.write(raw)
                replace_retry(tmp_s, dest_s)
                for other in ("jpg", "mp4", "webm"):
                    old = safepath.inside(STATIC_APP, "%s.%s" % (stem, other)) if other != ext else None
                    try:
                        if old:
                            os.unlink(old)
                    except FileNotFoundError:
                        pass
                log("wallpaper uploaded from %s (%d KB)" % (self.client_address[0], len(raw) // 1024))
                return self._send(200, {"url": "/app/%s.%s?v=%d" % (stem, ext, dest.stat().st_mtime_ns)})
            if route == "/api/ask":
                return self._ask()
            if route != "/api/open":
                return self._send(404, {"error": "not found"})
            if not self._is_local() or self.headers.get("X-Dash") != "1":
                return self._send(403, {"error": "Opening Explorer only works from the server PC itself."})
            body = self._json(4096)
            if body is None:
                return self._send(400, {"error": "bad json"})
            p = safe_path(body.get("path"))
            if not p or not os.path.exists(p):
                return self._send(404, {"error": "no such path"})
            cmd = explorer_command(p, os.path.isdir(p))
            if not cmd:
                return self._send(400, {"error": "Explorer can't open that name."})
            subprocess.Popen(cmd)
            log("opened in Explorer: " + p)
            return self._send(200, {"ok": True})
        except ConnectionError:                 # client went away (reset, aborted, broken pipe): not an error worth logging
            pass
        except Exception:
            log("post error: " + traceback.format_exc().splitlines()[-1])
            try:
                self._send(500, {"error": "server error"})
            except Exception:
                pass

    def do_GET(self):
        try:
            path = self.path.split("?")[0]
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            qp = (q.get("path") or [""])[0]
            # ---- Main app at /; /next stays as an alias (the classic /legacy page was removed 14 Dec 2026) ----
            if path.startswith("/app/"):
                sf = static_file(path[len("/app/"):])
                return self._send_static(*sf) if sf else self._send(404, {"error": "not found"})
            if path in ("/", "/index.html", "/next", "/next/"):
                sf = static_file("index.html")
                return self._send_static(*sf) if sf else self._send(404, {"error": "the new app is not installed yet"})
            if path.startswith("/api/action/"):
                return self._send(405, {"error": "POST only"})
            if path == "/api/feed":
                # 16 Dec 2026: plus the installed version, so an admin page opened before an update offers a reload
                import listenernames
                snap = listenernames.feed(dict(feedlib.snapshot(), sonomill=installed_version()))
                return self._send(200, strip_hidden(snap) if self._proxied else snap)
            if path == "/api/history":
                import histutil
                names = [n for n in (q.get("series") or ["cpu"])[0].split(",") if n]
                return self._send(200, histutil.series(names, (q.get("range") or ["24h"])[0]))
            if path == "/api/events":                       # Phase 6 (S7): journal rows plus read-only adapters, newest first
                import events_journal, listenernames
                try:
                    res = events_journal.events((q.get("since") or [None])[0], (q.get("source") or [None])[0],
                                                (q.get("level") or [None])[0], (q.get("limit") or [500])[0],
                                                (q.get("offset") or [0])[0])
                except (TypeError, ValueError):
                    return self._send(400, {"error": "since and limit must be numbers"})
                return self._send(200, listenernames.events(res))
            if path == "/api/logs":                         # Phase 6 (S7): the registry only; file contents still come from /api/text (roots and deny list unchanged)
                import events_journal
                return self._send(200, events_journal.logs(lambda p: bool(safe_path(p)) and file_kind(p, os.path.basename(p)) == "text"))
            if path == "/api/cover-review/img":           # 9 Dec 2026 (cover review v2): previews for Library > Cover review
                if not (self._is_local() or self._is_tailnet()):
                    return self._send(403, {"error": "Cover previews only open from this PC, your Tailscale devices or the Admin tab."})
                from sonomill.covers import ai_review as CAR
                try:
                    size = int((q.get("s") or ["512"])[0])
                except ValueError:
                    size = 512
                data = CAR.thumb((q.get("id") or [""])[0], (q.get("v") or [""])[0], size)
                return self._send(200, data, "image/jpeg") if data else self._send(404, {"error": "no such picture"})
            if path == "/api/listening-test/song":        # 25 Dec 2026 (roadmap 79b): one song of the blind test, by its made-up name
                if not (self._is_local() or self._is_tailnet()):
                    return self._send(403, {"error": "The listening test only opens from this PC, your Tailscale devices or the Admin tab."})
                from sonomill.discovery import listening_test as LT
                song = LT.song_file((q.get("song") or [""])[0])
                return self._send(200, song.read_bytes(), "audio/mpeg") if song else self._send(404, {"error": "no such song"})
            if path == "/cover-audit":
                if not self._is_loopback():
                    return self._send(403, {"error": "The library cover audit is local to the server."})
                return self._send(200, (HERE / "static" / "cover-audit.html").read_bytes(), "text/html; charset=utf-8")
            if path.startswith("/api/cover-audit/"):
                return self._cover_audit("GET", path, q)
            if path == "/api/info":
                return self._send(200, {"local": self._is_local(), "global": folders_for("_global"),
                                        "viewer": "the listener page" if getattr(self, "_proxied", False) else "this PC" if self._is_local() else "tailnet device" if self._is_tailnet() else "other",
                                        "bound": list(STATE["bound"]), "version": installed_version()})
            if path == "/api/browse":
                d = browse(qp)
                return self._send(200 if d else 404, d or {"error": "not found or not allowed"})
            if path in ("/api/img", "/api/text"):
                p = safe_path(qp)
                if not p or not os.path.isfile(p) or file_kind(p, os.path.basename(p)) != ("image" if path == "/api/img" else "text"):
                    return self._send(403, {"error": "not allowed"})
                if path == "/api/text":
                    return self._send(200, read_text(p))
                if os.path.getsize(p) > 25_000_000:
                    return self._send(413, {"error": "too large"})
                with open(p, "rb") as f:
                    return self._send(200, f.read(), IMG[os.path.splitext(p)[1].lower()])
            if path == "/healthz":
                return self._send(200, {"ok": True, "uptime": int(time.time() - START), "bound": STATE["bound"]})
            if path == "/api/panels":
                hide = hidden_panels() if self._proxied else ()
                return self._send(200, [{k: p[k] for k in ("id", "title", "order", "ttl") + PANEL_META} for p in load_panels()
                                        if p["id"] not in hide])
            if path.startswith("/api/panel/"):
                res = run_panel(path[len("/api/panel/"):], fresh=(q.get("fresh") or ["0"])[0] == "1")
                return self._send(200 if res else 404, res or {"error": "no such panel"})
            self._send(404, {"error": "not found"})
        except ConnectionError:                 # client went away (reset, aborted, broken pipe): not an error worth logging
            pass
        except Exception:
            log("request error: " + traceback.format_exc().splitlines()[-1])
            try:
                self._send(500, {"error": "server error"})
            except Exception:
                pass


def serve(host):
    # 30 Nov 2026: the Sonomill admin proxy (sonoweb/adminproxy.py) passes a phone's burst of ~60 module requests on at
    # once; the default listen backlog of 5 refused the overflow (502 in the browser). Windows ignores a second listen()
    # on a listening socket, so the deeper backlog is set on the class before the server starts listening.
    srv = type("DashServer", (ThreadingHTTPServer,), {"request_queue_size": 256})((host, PORT), Handler)
    srv.daemon_threads = True
    STATE["bound"].append(host)
    log(f"listening on {host}:{PORT}")
    srv.serve_forever()


def _tailnet_opt_in():
    env = os.environ.get("DASH_TAILNET", "").strip().lower()
    if env:
        return env in ("1", "true", "yes", "on")
    try:
        with open(Path(__file__).resolve().parent / "config.json", encoding="utf-8-sig") as f:
            return json.load(f).get("dashboard_tailnet") is True
    except Exception:
        return False


def tailscale_watcher():
    """Bind the Tailscale address as soon as it exists (it may be missing right after logon)."""
    while True:
        names = tailscale_names()
        if names:
            STATE["names"] = names
        ip = tailscale_ip()
        if ip and ip not in STATE["bound"]:
            STATE["tailscale"] = ip
            try:
                threading.Thread(target=serve, args=(ip,), daemon=True).start()
            except Exception:
                log("could not bind " + ip)
            time.sleep(2)
        time.sleep(30)


if __name__ == "__main__":
    log("starting")
    if os.environ.get("DASH_NO_SAMPLER") != "1":       # test servers set this so only one process writes metrics-history.jsonl
        try:
            import metrics_history
            metrics_history.start()
            log("metrics sampler started")
        except Exception:
            log("metrics sampler failed: " + traceback.format_exc().splitlines()[-1])
        try:                                                # Phase 6 (S9): one journal writer, same switch as the sampler so test servers never write digest\events.jsonl
            import events_journal
            events_journal.configure(log)
            events_journal.start()
            log("events journal started")
        except Exception:
            log("events journal failed: " + traceback.format_exc().splitlines()[-1])
        try:                                                # 14 Dec 2026: unload Sonomill's models on the Worker when it is paused, busy or unused
            from sonomill.worker import free as worker_free
            worker_free.start(log=log)
            log("worker model watcher started")
        except Exception:
            log("worker model watcher failed: " + traceback.format_exc().splitlines()[-1])
        try:                                                # 14 Dec 2026 (roadmap 29): weekly check for a newer release
            import updatecheck
            updatecheck.start(log=log)
            log("update check started")
        except Exception:
            log("update check failed to start: " + traceback.format_exc().splitlines()[-1])
        try:                                                # 22 Dec 2026 (roadmap 41f): the admin's "when this, do that" rules
            from sonomill.ops import automations
            automations.start(log=log)
            log("automations started")
        except Exception:
            log("automations failed to start: " + traceback.format_exc().splitlines()[-1])
    def _reset_sweep():                                 # 14 Dec 2026 (item 27): expiry and the 24-hour reminder for reset requests
        import resetapi
        while True:
            time.sleep(600)
            try:
                resetapi.admin_rows()
            except Exception:
                log("reset sweep failed: " + traceback.format_exc().splitlines()[-1])
    threading.Thread(target=_reset_sweep, daemon=True).start()

    def _navidrome_way_back():                          # 25 Dec 2026 (roadmap 78m): a change of Navidrome's settings that was cut off
        from sonomill.settings import ndchange
        while True:
            try:
                ndchange.recover()
            except Exception:
                log("navidrome's way back failed: " + traceback.format_exc().splitlines()[-1])
            time.sleep(600)
    threading.Thread(target=_navidrome_way_back, daemon=True).start()
    bind = os.environ.get("DASH_HOST", "127.0.0.1")       # 30 Nov 2026: Docker sets 0.0.0.0 (the published port limits access)
    # 1 Dec 2026 (owner: no raw dashboard in public installs): the dashboard has no login of its own, so it no longer binds the
    # Tailscale address by itself. Admins use the listener page's Admin tab. The original server opts back in with
    # "dashboard_tailnet": true in dashboard\config.json (or DASH_TAILNET=1).
    if bind == "127.0.0.1" and _tailnet_opt_in():
        threading.Thread(target=tailscale_watcher, daemon=True).start()
    feedlib.prewarm()                                       # 21 Nov 2026: the first visit after a restart gets a ready view, not a 13 s wait
    try:
        serve(bind)
    except OSError as e:
        log(f"cannot bind {bind}:{PORT}: {e}")
        print(f"Port {PORT} is busy: {e}")
        sys.exit(1)
