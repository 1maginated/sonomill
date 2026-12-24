r"""worker-window.pyw (14 Dec 2026, roadmap item 41e): a small window on the Worker computer.

Shows whether the Sonomill server may send this computer jobs, and has three buttons: Pause for an hour, Pause until I
resume (Resume when paused), and Open Settings, which opens Settings > Worker on the server in the browser. Everything is
still decided on the server; the window only asks it, at POST /api/worker/self with this Worker's token.

The installer copies this file next to worker-agent.py and adds a "Sonomill Worker" shortcut to the Start menu. It reads
agent.json (token_file, and server: the address the installer paired with). Python standard library only (tkinter).
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
REFRESH_MS = 30_000
TIMEOUT = 8


def load_config(path=None):
    """-> (server base URL or '', token or '', problem in plain words or '')."""
    path = Path(path or HERE / "agent.json")
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return "", "", "This computer has no Worker settings yet. Run install.ps1 -Server <the server's address>."
    server = str(cfg.get("server") or "").strip().rstrip("/")
    if not server:
        return "", "", "The installer didn't save the server's address. Run install.ps1 -Server <the server's address> again."
    if not server.startswith(("http://", "https://")):
        server = "http://" + server
    try:
        token = Path(cfg.get("token_file") or HERE / "worker.token").read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if len(token) < 40:
        return server, "", "This computer's Worker token is missing. Pair it again from Settings > AI and Worker on the server."
    return server, token, ""


def ask(server, token, op="status", minutes=None, opener=urllib.request.urlopen):
    """-> the server's answer as a dict; {"error": ...} in plain words when it can't be reached or says no."""
    body = {"op": op}
    if minutes is not None:
        body["minutes"] = minutes
    req = urllib.request.Request(server + "/api/worker/self", data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + token,
                                          "X-Sonomill": "1"})   # 16 Dec 2026: the listener page asks for it
    try:
        with opener(req, timeout=TIMEOUT) as r:
            return json.loads(r.read(65536).decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return {"error": json.loads(e.read(65536).decode("utf-8")).get("error") or "The server said no (HTTP %d)." % e.code}
        except (ValueError, AttributeError):
            return {"error": "The server said no (HTTP %d)." % e.code}
    except (urllib.error.URLError, OSError, ValueError):
        return {"error": "Can't reach the Sonomill server. Check that this computer is on your network or Tailscale."}


def settings_url(server):
    # 16 Dec 2026: an address with a path (the listener page, https://<pc>.ts.net/sonomill) opens the Admin tab there;
    # the dashboard's own address (http://<server>:4540) opens the dashboard itself
    if urllib.parse.urlsplit(server).path.strip("/"):
        return server + "/admin/#/settings/worker"
    return server + "/#/settings/worker"


def describe(answer):
    """-> (headline, detail, paused or None when unknown)."""
    if answer.get("error"):
        return "Not connected", answer["error"], None
    head = {"on": "Ready for jobs", "paused": "Paused", "outside": "Outside its hours", "off": "Switched off"}.get(answer.get("state"), "Connected")
    return head, answer.get("text") or "", bool(answer.get("paused"))


def main():
    import tkinter as tk
    from tkinter import ttk

    server, token, problem = load_config()
    root = tk.Tk()
    root.title("Sonomill Worker")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=16)
    frame.grid()
    head = ttk.Label(frame, font=("Segoe UI", 13, "bold"))
    head.grid(row=0, column=0, columnspan=3, sticky="w")
    detail = ttk.Label(frame, wraplength=360, justify="left")
    detail.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 12))
    hour = ttk.Button(frame, text="Pause for an hour")
    hold = ttk.Button(frame, text="Pause until I resume")
    open_settings = ttk.Button(frame, text="Open Settings", command=lambda: webbrowser.open(settings_url(server)) if server else None)
    hour.grid(row=2, column=0, padx=(0, 8))
    hold.grid(row=2, column=1, padx=(0, 8))
    open_settings.grid(row=2, column=2)

    def show(answer):
        h, d, paused = describe(answer)
        head.config(text=h)
        detail.config(text=d)
        usable = paused is not None
        hour.state(["!disabled"] if usable and not paused else ["disabled"])
        hold.config(text="Resume" if paused else "Pause until I resume",
                    command=(lambda: act("resume")) if paused else (lambda: act("pause")))
        hold.state(["!disabled"] if usable else ["disabled"])

    def act(op, minutes=None):
        show(ask(server, token, op, minutes))

    hour.config(command=lambda: act("pause", 60))

    def tick():
        show(ask(server, token))
        root.after(REFRESH_MS, tick)

    if problem:
        show({"error": problem})
        if not server:
            open_settings.state(["disabled"])
    else:
        tick()
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
