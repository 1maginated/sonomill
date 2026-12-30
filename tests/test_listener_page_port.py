"""30 Dec 2026: the port a router shows was typed in as the listener page's own port, and the public address answered with an error for an
hour. Saving another port now says what still points at the old one, and where the router's port goes."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "dashboard"), str(ROOT / "dashboard" / "panels")]
import exposure as E  # noqa: E402
from sonomill.ops import funnelstat  # noqa: E402
from sonomill.settings import exposure as X  # noqa: E402


class Asked(Exception):
    pass


class Ctx:
    is_local = True

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise Asked(sentence)

    def log(self, msg):
        pass


class ListenerPagePort(unittest.TestCase):
    def ask(self, at, public="https://x.ts.net/sonomill/", fast=False):
        cur = dict(X.DEFAULTS, **{"listener_web.public_url": public})
        with mock.patch.object(E.X, "load", return_value=cur), mock.patch.object(funnelstat, "page_port", return_value=at), \
                mock.patch.object(E, "_fast", return_value={"set_up": fast}):
            with self.assertRaises(Asked) as e:
                E.act("save", {"changes": {"listener_web.port": 56973}}, Ctx())
        return str(e.exception)

    def test_the_public_address_still_points_at_the_old_port(self):
        text = self.ask(4541, fast=True)
        self.assertIn("sends people to port 4541", text)
        self.assertIn("The port your router shows doesn't go here", text)
        self.assertIn("The listener page's own port applies after Sonomill restarts", text)

    def test_no_warning_once_it_points_at_the_new_one(self):
        self.assertNotIn("stops opening", self.ask(56973))

    def test_a_proxy_it_cannot_see(self):
        self.assertIn("If a proxy or tunnel sends people to port 4541", self.ask(None))
        self.assertNotIn("proxy", self.ask(None, public=""))

    def test_reading_tailscales_answer(self):
        d = {"Web": {"x.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:4533"}, "/sonomill": {"Proxy": "http://127.0.0.1:4541"}}}}}
        for out, want in ((json.dumps(d), 4541), ("{}", None), ("", None), ("no", None), ('{"Web": {"a": {"Handlers": {"/sonomill": {"Path": "C:/x"}}}}}', None)):
            with self.subTest(out=out), mock.patch.object(funnelstat.subprocess, "run", return_value=mock.Mock(stdout=out)):
                self.assertEqual(funnelstat.page_port(), want)
        with mock.patch.object(funnelstat.subprocess, "run", side_effect=FileNotFoundError):
            self.assertIsNone(funnelstat.page_port())


if __name__ == "__main__":
    unittest.main()
