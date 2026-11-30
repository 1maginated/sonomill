#!/usr/bin/env python3
"""Tiny stand-in for Sonomill's listen receiver, for testing the plugin.

POST /listen   -> appends the JSON body to events.jsonl and answers 200
POST /similar  -> answers with songs from SIMILAR_IDS (comma-separated Navidrome IDs)
                  or, if unset, by name/artist pairs from SIMILAR_NAMES ("Title|Artist;...")
The files <EVENTS_FILE>.ids and <EVENTS_FILE>.names override those two settings
while the mock runs. Set FAIL_LISTEN=1 (or create <EVENTS_FILE>.fail) to answer 503 to /listen (tests the scrobble retry path).
MIT licence. Standard library only.
"""
import json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8766"))
OUT = os.environ.get("EVENTS_FILE", "events.jsonl")


class H(BaseHTTPRequestHandler):
    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def _send(self, code, obj=None):
        data = json.dumps(obj or {}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = self._body()
        rec = {"path": self.path, "auth": self.headers.get("Authorization"), "body": body}
        with open(OUT, "a") as f:
            f.write(json.dumps(rec) + "\n")
        if self.path.startswith("/listen"):
            if os.environ.get("FAIL_LISTEN") == "1" or os.path.exists(OUT + ".fail"):
                return self._send(503, {"error": "down"})
            return self._send(200, {"status": "ok"})
        if self.path.startswith("/similar"):
            ids = [i for i in os.environ.get("SIMILAR_IDS", "").split(",") if i]
            if os.path.exists(OUT + ".ids"):
                ids = [i for i in open(OUT + ".ids").read().split(",") if i.strip()]
            songs = [{"id": i.strip(), "similarity": round(0.9 - k * 0.1, 2)} for k, i in enumerate(ids)]
            names = os.environ.get("SIMILAR_NAMES", "")
            if os.path.exists(OUT + ".names"):
                names = open(OUT + ".names").read().strip()
            for pair in [p for p in names.split(";") if p]:
                t, a = pair.split("|")
                songs.append({"name": t, "artist": a})
            return self._send(200, {"songs": songs[: body.get("count") or len(songs)]})
        self._send(404)

    def log_message(self, fmt, *args):
        sys.stderr.write("mock: " + fmt % args + "\n")


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
