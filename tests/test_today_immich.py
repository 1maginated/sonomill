r"""Today card counts browser plays, and the proxied (Admin tab) dashboard never names Immich (1 Dec 2026, owner asks).
Pure logic on made-up rows plus a throw-away local dashboard server; nothing reads the live listen file or database.
    python -m unittest tests.test_today_immich -v
"""
import http.client, json, sys, tempfile, threading, unittest
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for p in (ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import listening_now as L  # noqa: E402

NOON = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp()


def listen(t, title, artist="A", ms=180000, svc="YouTube"):
    return {"listened_at": int(t), "title": title, "artist": artist, "duration_ms": ms, "music_service": svc}


class BrowserPlays(unittest.TestCase):
    def test_window_and_label(self):
        rows = [listen(NOON - 20 * 86400, "Old"), listen(NOON - 3600, "Kept"), listen(NOON + 7200, "Future")]
        out = L.browser_plays(NOON - 14 * 86400, NOON, listens=rows)
        self.assertEqual([b["title"] for b in out], ["Kept"])
        self.assertEqual(out[0]["player"], "YouTube in the browser")
        self.assertEqual(out[0]["duration"], 180.0)

    def test_same_title_as_a_player_start_is_not_counted_twice(self):
        starts = [{"t": NOON - 100, "title": "Glass Garden"}]
        rows = [listen(NOON - 50, "Glass Garden"), listen(NOON - 5000, "Glass Garden"), listen(NOON - 40, "Other")]
        out = L.browser_plays(NOON - 86400, NOON, starts, listens=rows)
        self.assertEqual(sorted(b["title"] for b in out), ["Glass Garden", "Other"])
        self.assertEqual(len(out), 2)


class TodayCard(unittest.TestCase):
    """Only browser plays today (no player starts): the card used to show 0 plays and n/a."""

    def test_browser_only_day_counts(self):
        rows = [listen(NOON - 3 * 3600, "One", ms=120000), listen(NOON - 2 * 3600, "Two", ms=240000),
                listen(NOON - 86400, "Yesterday")]
        fake_users = mock.MagicMock()
        fake_users.feed_filter.return_value = lambda r: True
        with mock.patch.object(L, "S") as S, mock.patch.dict(sys.modules, {"users": fake_users}):
            S.read_starts.return_value = []
            d = L.build(now=NOON, listens=rows)
        t = d["today"]
        self.assertEqual((t["plays"], t["browser"], t["starts"], t["judged"], t["skip_rate"]), (2, 2, 0, 0, None))
        self.assertEqual(t["listened_s"], 360)
        self.assertEqual(d["days"][-1]["played"], 2)
        self.assertEqual(d["days"][-2]["played"], 1)
        self.assertEqual(d["recent"][0]["title"], "Two")
        self.assertEqual(d["now"]["src"], "browser")
        self.assertEqual(d["capture"]["browser"], 3)

    def test_nothing_at_all_is_still_none(self):
        fake_users = mock.MagicMock()
        fake_users.feed_filter.return_value = lambda r: True
        with mock.patch.object(L, "S") as S, mock.patch.dict(sys.modules, {"users": fake_users}):
            S.read_starts.return_value = []
            self.assertIsNone(L.build(now=NOON, listens=[]))


class ProxyScrub(unittest.TestCase):
    def setUp(self):
        import server
        server.LOG = server.Path(server.os.devnull)   # not the real dashboard.log of the folder the tests run in
        self.server = server

    def test_scrub_drops_rows_keys_and_scopes(self):
        body = {"scopes": ["Navidrome", "Immich", "Server"], "empty_scopes": {"Immich": "no log"},
                "metrics": {"immich_ms": 3, "nav_ms": 4}, "badges": {"immich": "ok", "navidrome": "ok"},
                "blocks": [{"type": "table", "title": "Docker", "rows": [["navidrome", "up"], ["immich_server", "up"], ["immich_postgres", "up"]]},
                           {"type": "text", "text": "Immich stopped answering"}],
                "summary": "5 containers up"}
        self.assertEqual(self.server.scrub_owner_only(body), {
            "scopes": ["Navidrome", "Server"], "empty_scopes": {}, "metrics": {"nav_ms": 4}, "badges": {"navidrome": "ok"},
            "blocks": [{"type": "table", "title": "Docker", "rows": [["navidrome", "up"]]}], "summary": "5 containers up"})

    def test_proxied_logs_answer_has_no_immich_but_local_keeps_it(self):
        tmp = Path(tempfile.mkdtemp(prefix="dashscrub-"))
        (tmp / "proxy.token").write_text("T" * 43, encoding="ascii")
        # 14 Dec 2026: the Photos page and Immich panel are gone (roadmap item 35), but an install may still list Immich
        # in its own logs.json or health_services; the scrub keeps it out of proxied answers.
        cfg = tmp / "logs.json"
        cfg.write_text(json.dumps({"scopes": ["Navidrome", "Immich", "Server"], "empty_scopes": {"Immich": "no log"}, "logs": []}),
                       encoding="utf-8")
        import events_journal
        with mock.patch.object(self.server, "PROXY_TOKEN", tmp / "proxy.token"), mock.patch.object(events_journal, "LOGS_JSON", str(cfg)):
            self.server._ptok.update(mt=None, v=None)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.server.Handler)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                def get(headers):
                    c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=20)
                    c.request("GET", "/api/logs", headers=dict({"Host": "127.0.0.1:%d" % httpd.server_address[1]}, **headers))
                    r = c.getresponse(); body = r.read().decode("utf-8"); c.close()
                    return r.status, body
                st, body = get({"X-Sonomill-Proxy": "T" * 43})
                self.assertEqual(st, 200)
                self.assertNotIn("immich", body.lower())
                st, local = get({})
                self.assertEqual(st, 200)
                self.assertIn("Immich", json.loads(local).get("scopes", []))   # the owner's own copy is unchanged
            finally:
                httpd.shutdown(); httpd.server_close()


if __name__ == "__main__":
    unittest.main()
