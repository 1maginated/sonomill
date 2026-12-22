"""15 Dec 2026: the dashboard reads what is left of a request body before it answers.

A POST refused before its body was read (no X-Dash header, for example) left the body unread. On Windows the socket is then
reset when it closes, and the client gets "connection aborted" instead of the 403. That made test_askbox's
test_needs_the_dashboard_header fail now and then on the Windows CI runner.
"""
import email.message
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
server.LOG = server.Path(server.os.devnull)   # not the real dashboard.log of the folder the tests run in


def handler(body, command="POST", length=None):
    h = object.__new__(server.Handler)
    h.command = command
    h.headers = email.message.Message()
    h.headers["Content-Length"] = str(len(body) if length is None else length)
    h.rfile = io.BytesIO(body)
    h.close_connection = False
    return h


class Drain(unittest.TestCase):
    def test_unread_body_is_read_before_the_answer(self):
        h = handler(b'{"q": "anything wrong?"}')
        h._drain()
        self.assertEqual(h.rfile.tell(), len(b'{"q": "anything wrong?"}'))
        self.assertFalse(h.close_connection)

    def test_a_body_already_read_is_not_read_again(self):
        body = b'{"a": 1}' + b"x" * 10   # _json reads only up to its cap
        h = handler(body)
        self.assertEqual(h._json(8), {"a": 1})
        h._drain()
        self.assertEqual(h.rfile.tell(), len(body))

    def test_runs_once_per_request(self):
        h = handler(b"abc")
        h._drain()
        h.rfile = io.BytesIO(b"next request")
        h._drain()                                   # same request: nothing more is read
        self.assertEqual(h.rfile.tell(), 0)
        h.headers = email.message.Message()          # a new request on the same connection is drained again
        h.headers["Content-Length"] = "4"
        h._drain()
        self.assertEqual(h.rfile.tell(), 4)

    def test_a_huge_body_closes_the_connection_instead(self):
        h = handler(b"", length=10_000_000)
        h._drain()
        self.assertTrue(h.close_connection)
        self.assertEqual(h.rfile.tell(), 0)

    def test_get_and_bad_lengths_are_left_alone(self):
        h = handler(b"abc", command="GET")
        h._drain()
        self.assertEqual(h.rfile.tell(), 0)
        h = handler(b"abc", length="nonsense")
        h._drain()
        self.assertEqual(h.rfile.tell(), 0)


if __name__ == "__main__":
    unittest.main()
