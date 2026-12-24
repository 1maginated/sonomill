r"""worker_self.py (14 Dec 2026, roadmap item 41e): the Worker computer's own small window talks to the server here.

The window (worker/worker-window.pyw on the Worker computer) shows whether the server may send it jobs, and has Pause and
Resume buttons and a button that opens Settings > Worker. Everything is still decided on the server: the window only asks.

    POST /api/worker/self   Authorization: Bearer <the Worker token>   {"op": "status" | "pause" | "resume", "minutes": n}

The Worker token (worker_pairing.token_file(), the one pairing or create-token.py made) is the check, compared in constant
time. Requests through the listener page's proxy or from outside a private network (LAN or Tailscale) are refused, and the
dashboard limits how often anyone may ask. A pause also unloads the models Sonomill loaded there, as Settings > Worker does.
Standard library only.
"""
import sonomill.worker  # noqa: F401,E402  (puts the app folder on the import path)
import collections, hmac, threading, time
from datetime import datetime

RATE = (30, 60)                      # at most 30 requests a minute: the window asks every 30 seconds
PAUSE_MAX_MIN = 60 * 24 * 30
_lock = threading.Lock()
_recent = collections.deque()


def _token():
    from sonomill.worker import pairing as worker_pairing
    try:
        t = worker_pairing.token_file().read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return t if len(t) >= 40 else ""


def _rate_ok(now):
    with _lock:
        while _recent and _recent[0] < now - RATE[1]:
            _recent.popleft()
        if len(_recent) >= RATE[0]:
            return False
        _recent.append(now)
        return True


def _authorized(header):
    want = _token()
    got = str(header or "")
    if not want or not got.startswith("Bearer "):
        return False
    return hmac.compare_digest(got[7:].strip().encode("utf-8"), want.encode("utf-8"))


def view(now=None):
    """What the window shows: {state, text, paused}. state: off | paused | outside | on."""
    from sonomill.worker import settings as WS
    from sonomill.worker import rules as WR
    now = now or datetime.now()
    cfg = WS.load(refresh=True)
    paused = WS.paused(cfg, now)
    try:
        from sonomill.worker import switch as laptop_switch
        switch = laptop_switch.enabled()
    except Exception:
        switch = None
    if switch is False:
        return {"state": "off", "paused": False, "text": "The server's laptop switch is off, so it sends this computer no jobs."}
    if paused:
        return {"state": "paused", "paused": True, "text": paused[0].upper() + paused[1:] + ". The server sends it no jobs."}
    held = WR.schedule_block(cfg, now)
    if held:
        return {"state": "outside", "paused": False, "text": "Outside its hours: " + held + "."}
    return {"state": "on", "paused": False,
            "text": "The server may send jobs here whenever this computer is free enough (Settings > AI and Worker has the rules)."}


def handle(body, auth, client_ip, log=lambda m: None, now=None):
    """-> (http code, answer). Every refusal says what to do in plain words."""
    from sonomill.worker import pairing as worker_pairing
    if not worker_pairing.private_ip(client_ip):
        return 403, {"error": "Only a computer on your home network or Tailscale can ask."}
    if not _rate_ok(time.time() if now is None else now):
        return 429, {"error": "Too many requests. Wait a minute."}
    if not _authorized(auth):
        return 401, {"error": "This computer's Worker token doesn't match the server's. Pair it again from Settings > AI and Worker."}
    body = body if isinstance(body, dict) else {}
    op = body.get("op") or "status"
    from sonomill.worker import settings as WS
    if op == "pause":
        m = body.get("minutes")
        if m is not None:
            if isinstance(m, bool) or not isinstance(m, (int, float)) or not 1 <= m <= PAUSE_MAX_MIN:
                return 400, {"error": "Pause for 1 minute to 30 days."}
            m = float(m)
        cfg = WS.pause(m)
        why = WS.paused(cfg, datetime.now()) or "the Worker is paused"
        log("worker paused from the Worker's own window (%s)" % why)
        try:
            from sonomill.worker import free as worker_free
            worker_free.free_async([why], log=log)
        except Exception:
            pass
    elif op == "resume":
        WS.resume()
        log("worker resumed from the Worker's own window")
    elif op != "status":
        return 400, {"error": "Unknown request."}
    return 200, dict(view(), ok=True)
