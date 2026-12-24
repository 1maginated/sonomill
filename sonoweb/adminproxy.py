r"""sonoweb/adminproxy.py (30 Nov 2026, admin split): the owner's dashboard behind the listener page's login.

One address (/sonomill) and one login. Everyone lands on "My music"; a Navidrome admin (Sonomill admin) also gets the Admin
tab, which is the existing dashboard (dashboard\server.py, port 4540) served at /sonomill/admin/ through this proxy:

  * only a signed-in session whose Navidrome account is an admin gets through (else: sign-in page or 403);
  * every request goes to 127.0.0.1:<dashboard port> with X-Sonomill-Proxy: <dashboard\proxy.token> and the admin's
    login name, so the dashboard knows it is a proxied admin and never "this PC": require_local() actions fail, and the
    owner-only areas (the to-do list and the classic page; Photos was removed 14 Dec 2026) are refused or hidden there (13 Dec 2026: admins are owners);
  * POSTs must carry X-Dash: 1 (the dashboard's own pages send it; a page on another site cannot add it without CORS);
  * HTML, JavaScript and CSS have their absolute /api/ and /app/ addresses rewritten to /sonomill/admin/..., because on the
    public address "/" is Navidrome.
The old local dashboard on port 4540 keeps working as before, with everything in it. Switch: admin_web.enabled.
"""
import hashlib
import http.client
import re
import secrets
import time
from pathlib import Path

from sonoweb import settings as S
from sonomill.core.durable import replace_retry

MOUNT = "/admin"                  # under the page prefix: /sonomill/admin/
TOKEN_FILE = S.CONFIG.parent / "proxy.token"
HIDE = {"hidePages": [],
        "hideTabs": {}}
PASS_REQ = ("Content-Type", "Range", "If-None-Match", "If-Range", "Accept")
PASS_RESP = ("Content-Type", "ETag", "Content-Range", "Accept-Ranges", "Last-Modified")
TEXT = ("text/html", "text/javascript", "application/javascript", "text/css")


def token():
    """The shared secret (created once, 43 random characters, never logged; *.token is git-ignored and not exported)."""
    try:
        t = TOKEN_FILE.read_text(encoding="ascii").strip()
        if len(t) >= 32:
            return t
    except OSError:
        pass
    t = secrets.token_urlsafe(32)
    tmp = TOKEN_FILE.with_name(TOKEN_FILE.name + ".tmp")
    tmp.write_text(t, encoding="ascii")
    replace_retry(tmp, TOKEN_FILE)
    return t


def base(prefix):
    return prefix + MOUNT


def rewrite(body, ctype, prefix):
    """Point the dashboard's absolute addresses at the proxy. Only quoted or url(...) starts are touched."""
    b = base(prefix)
    s = body.decode("utf-8", errors="replace")
    s = re.sub(r"""(["'`(])/(api|app)/""", lambda m: "%s%s/%s/" % (m.group(1), b, m.group(2)), s)
    if ctype.startswith("text/html"):
        s = s.replace("<head>", '<head>\n<script src="%s/_sono.js"></script>' % b, 1)
    return s.encode("utf-8")


def sono_js(prefix, user):
    """The small script the proxied page loads first: hides the owner-only pages and adds a way back to My music."""
    import json
    # uid: the Navidrome username, so the page keeps each admin's look apart in a shared browser (10 Dec 2026)
    cfg = dict(HIDE, user=user.get("name") or user.get("username"), uid=user.get("username") or "", home=prefix + "/")
    return ("globalThis.SONO_ADMIN = %s;\n" % json.dumps(cfg) + r"""
// 30 Nov 2026: if the dashboard has not started after 15 s, say which files failed (instead of "Loading" forever),
// offer a reload, and tell the server log which ones (GET _sono_report; names only, no data).
(() => {
  const failed = [];
  addEventListener('error', (e) => { const t = e.target; const u = t && (t.src || t.href); if (u) failed.push(String(u).replace(location.origin, '')); }, true);
  setTimeout(() => {
    const app = document.getElementById('app');
    if (!app || !/Loading the dashboard/.test(app.textContent)) return;
    const list = failed.length ? failed.slice(0, 8).join(', ') : 'none reported (a file is still loading or a script stopped)';
    app.innerHTML = '<div style="padding:24px;font:15px system-ui,sans-serif;color:#eee;max-width:640px"><b>The dashboard did not start.</b>' +
      '<p>Files that failed: <code></code></p><button type="button" style="padding:8px 14px;border-radius:999px">Reload</button></div>';
    app.querySelector('code').textContent = list;
    app.querySelector('button').onclick = () => location.reload();
    fetch(globalThis.SONO_ADMIN.home + 'admin/_sono_report?f=' + encodeURIComponent(list.slice(0, 600)), { credentials: 'same-origin' }).catch(() => {});
  }, 15000);
})();
document.addEventListener('DOMContentLoaded', () => {
  const a = document.createElement('a');
  a.href = globalThis.SONO_ADMIN.home; a.textContent = '← My music'; a.id = 'sono-back';
  Object.assign(a.style, { position: 'fixed', right: '14px', bottom: '14px', zIndex: 9999, padding: '8px 14px', borderRadius: '999px',
    background: 'rgba(20,20,20,.82)', color: '#fff', font: '600 14px system-ui, sans-serif', textDecoration: 'none',
    boxShadow: '0 2px 10px rgba(0,0,0,.35)' });
  document.body.appendChild(a);
  document.documentElement.dataset.back = '1';   // shell.css keeps room for it
});
""").encode("utf-8")


def _log(handler):
    """The running server's log() (it may run as __main__, where a fresh import would have no log file)."""
    import sys
    return getattr(sys.modules.get(type(handler).__module__), "log", lambda msg: None)


def forward(handler, method, sub, user, body=None, port=None, timeout=60):
    """Send one request on to the dashboard and copy the answer back to the browser. sub starts with "/"."""
    cfg = S.admin()
    port = int(port or cfg["dashboard_port"])
    prefix = handler.prefix_used
    query = handler.path.split("?", 1)[1] if "?" in handler.path else ""
    target = sub + ("?" + query if query else "")
    if sub == "/_sono_report":                       # the stuck-page report from _sono.js: log it, answer nothing
        import urllib.parse
        f = (urllib.parse.parse_qs(query).get("f") or [""])[0][:600]
        _log(handler)("admin page did not start for %s; failed: %s; agent: %s" % (user.get("username"), f,
                      (handler.headers.get("User-Agent") or "")[:160]))
        return handler._send_raw(204, None, "text/plain", {})
    if sub == "/_sono.js":
        return handler._send_raw(200, sono_js(prefix, user), "text/javascript; charset=utf-8", {})
    headers = {"Host": "127.0.0.1:%d" % port, "X-Sonomill-Proxy": token(),
               "X-Sonomill-User": re.sub(r"[^A-Za-z0-9_.@-]", "", user.get("username") or "")[:64]}
    for h in PASS_REQ:
        if handler.headers.get(h):
            headers[h] = handler.headers[h]
    if method == "POST":
        headers["X-Dash"] = "1"
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        try:
            con.request(method, target, body=body, headers=headers)
            r = con.getresponse()
        except OSError as e:
            log = _log(handler)
            log("admin %s 502 dashboard unreachable %s (%s)" % (method, sub[:100], type(e).__name__))
            return handler._send_raw(502, b'{"error": "The admin dashboard is not running on this server."}',
                                     "application/json; charset=utf-8", {})
        ctype = r.getheader("Content-Type") or "application/octet-stream"
        if r.status >= 400:                              # 30 Nov 2026: log what the dashboard refused (Admin tab stuck)
            log = _log(handler)
            log("admin %s %d from dashboard %s" % (method, r.status, sub[:100]))
        extra = {h: r.getheader(h) for h in PASS_RESP if r.getheader(h) and h != "Content-Type"}
        if ctype.startswith(TEXT) or r.status >= 300:
            data = r.read()
            if ctype.startswith(TEXT) and r.status == 200:
                data = rewrite(data, ctype, prefix)
                extra.pop("ETag", None)
                # 30 Nov 2026: the dashboard's ~60 scripts and styles were no-store, so every open of the Admin tab fetched
                # all of them again over Funnel. Files under /app/ now carry an ETag of the rewritten text (it depends on the
                # prefix, so the dashboard's own ETag can't be reused) and are revalidated: unchanged = an empty 304.
                if sub.startswith("/app/"):
                    etag = '"p%s"' % hashlib.sha1(data).hexdigest()[:20]
                    extra.update({"ETag": etag, "Cache-Control": "private, no-cache"})
                    if etag in (handler.headers.get("If-None-Match") or ""):
                        return handler._not_modified({"ETag": etag, "Cache-Control": "private, no-cache"})
            return handler._send_raw(r.status, data, ctype, extra)
        handler._send_raw(r.status, None, ctype, dict(extra, **{"Content-Length": r.getheader("Content-Length") or "0"}),
                          stream=r)
    finally:
        con.close()


RESET_HEADER = "X-Sonomill-Reset"      # 14 Dec 2026 (item 27): never in PASS_REQ, so forward() can't carry it


PAIR_HEADER = "X-Sonomill-Pair"        # 16 Dec 2026: never in PASS_REQ either, so the Admin tab can't send it


WORKER_ROUTES = ("/api/worker/pair", "/api/worker/self")


def worker(route, payload, client, auth=None, port=None, timeout=20):
    """16 Dec 2026 (owner's real run): a Worker computer reaches the server through the listener page's address, which works
    when the dashboard listens on this PC only (the owner opens Sonomill through Tailscale Serve). Passes its call on to
    the dashboard (route: /api/worker/pair from the installer, /api/worker/self from the Worker window) with the proxy
    token and X-Sonomill-Pair: <the Worker's address as this page saw it>, plus the Worker's own Authorization for the
    window. -> (status, dict); (502, {...}) when the dashboard isn't running."""
    import json
    if route not in WORKER_ROUTES:
        raise ValueError("not a Worker route: %r" % (route,))
    port = int(port or S.admin()["dashboard_port"])
    data = json.dumps(payload).encode("utf-8")
    headers = {"Host": "127.0.0.1:%d" % port, "X-Sonomill-Proxy": token(), PAIR_HEADER: str(client),
               "Content-Type": "application/json", "Content-Length": str(len(data))}
    if auth:
        headers["Authorization"] = str(auth)
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        try:
            con.request("POST", route, body=data, headers=headers)
            r = con.getresponse()
            raw = r.read(65536)
        except OSError:
            what = "pairing can't finish" if route.endswith("/pair") else "this Worker can't ask how it stands"
            return 502, {"error": "The Sonomill dashboard isn't running on the server, so %s. Start it and try again." % what}
        try:
            out = json.loads(raw or b"{}")
        except ValueError:
            out = {}
        return r.status, out if isinstance(out, dict) else {}
    finally:
        con.close()


def pair(payload, client, port=None, timeout=20):
    """A Worker's installer pairs through the listener page (worker() above)."""
    return worker("/api/worker/pair", payload, client, port=port, timeout=timeout)


def worker_self(payload, client, auth, port=None, timeout=20):
    """The Worker window asks how it stands, or pauses or resumes, through the listener page (worker() above)."""
    return worker("/api/worker/self", payload, client, auth=auth, port=port, timeout=timeout)


def call(op, payload, port=None, timeout=20):
    """The listener page's own internal call to the dashboard's forgot-password routes (dashboard/resetapi.py), not a
    browser request: POST /api/reset/<op> with the proxy token and X-Sonomill-Reset: 1. -> (status, dict).
    (502, {...}) when the dashboard isn't running."""
    import json
    port = int(port or S.admin()["dashboard_port"])
    data = json.dumps(payload).encode("utf-8")
    headers = {"Host": "127.0.0.1:%d" % port, "X-Sonomill-Proxy": token(), RESET_HEADER: "1",
               "Content-Type": "application/json", "Content-Length": str(len(data))}
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        try:
            con.request("POST", "/api/reset/" + op, body=data, headers=headers)
            r = con.getresponse()
            raw = r.read(65536)
        except OSError:
            return 502, {"error": "dashboard"}
        try:
            out = json.loads(raw or b"{}")
        except ValueError:
            out = {}
        return r.status, out if isinstance(out, dict) else {}
    finally:
        con.close()
