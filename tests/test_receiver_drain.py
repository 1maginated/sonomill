"""The listen receiver reads a POST body before it rejects it.

A 401 or 404 sent while request bytes are still unread makes Windows reset
the connection, so Web Scrobbler and the player plugin saw an aborted
connection instead of the error.
"""
import io
import json
import sys
import unittest
from email.message import Message
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.listening import listen_receiver as lr  # noqa: E402


class FakeConn:
    def __init__(self):
        self.timeouts = []

    def gettimeout(self):
        return None

    def settimeout(self, t):
        self.timeouts.append(t)


def handler(path, body, token="nope", length=None):
    h = lr.H.__new__(lr.H)
    h.command, h.path, h.request_version, h.requestline = "POST", path, "HTTP/1.1", "POST %s HTTP/1.1" % path
    h.client_address = ("127.0.0.1", 0)
    msg = Message()
    msg["Authorization"] = "Token " + token
    msg["Content-Length"] = str(len(body) if length is None else length)
    h.headers = msg
    h.rfile, h.wfile, h.connection = io.BytesIO(body), io.BytesIO(), FakeConn()
    return h


class Drain(unittest.TestCase):
    def setUp(self):
        self.saved = dict(lr.STATE)
        lr.STATE.setdefault("stats", {})
        for k in ("post_requests", "rejected", "not_found"):
            lr.STATE["stats"].setdefault(k, 0)

    def tearDown(self):
        lr.STATE.clear()
        lr.STATE.update(self.saved)

    def status(self, h):
        return int(h.wfile.getvalue().split(b" ", 2)[1])

    def test_rejected_plugin_post_reads_the_body_first(self):
        body = json.dumps({"x": "y" * 2000}).encode()
        h = handler("/plugin", body)
        h.do_POST()
        self.assertEqual(self.status(h), 401)
        self.assertEqual(h.rfile.tell(), len(body))

    def test_rejected_scrobble_and_unknown_path_read_the_body_first(self):
        for path, code in (("/1/submit-listens", 401), ("/nowhere", 404)):
            body = b'{"listen_type": "single", "payload": []}'
            h = handler(path, body)
            h.do_POST()
            self.assertEqual(self.status(h), code)
            self.assertEqual(h.rfile.tell(), len(body))
            self.assertEqual(h.connection.timeouts, [2, None])

    def test_oversized_or_missing_length_is_not_read(self):
        h = handler("/nowhere", b"abc", length=lr.MAX_BODY + 1)
        h.do_POST()
        self.assertEqual(self.status(h), 404)
        self.assertEqual(h.rfile.tell(), 0)


if __name__ == "__main__":
    unittest.main()
