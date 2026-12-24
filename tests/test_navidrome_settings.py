"""Settings > Navidrome (roadmap 78g, 24 Dec 2026): its address, the links into it, its server settings and their warnings.
    python -m unittest tests.test_navidrome_settings -v
"""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import sonopaths  # noqa: E402
from panels import navidrome_settings as P  # noqa: E402
from sonomill.accounts import navidrome as nd_admin  # noqa: E402
from sonomill.settings import exposure  # noqa: E402
from sonomill.settings import menu  # noqa: E402
from sonomill.settings import ndserver as S  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js"
HOUR = 3600 * 10 ** 9
# the shape of Navidrome's /api/config: its settings as a tree, lengths of time in billionths of a second
CONFIG = {"MusicFolder": "/music", "DataFolder": "/data", "ConfigFile": "/data/navidrome.toml", "SessionTimeout": 48 * HOUR, "AutoImportPlaylists": True, "PlaylistsPath": "",
          "EnableUserEditing": True, "EnableNowPlaying": True, "EnableSharing": False, "EnableTranscodingConfig": False, "PasswordEncryptionKey": "PRIVATE-1", "DefaultTheme": "Dark",
          "Scanner": {"Enabled": True, "Schedule": "@every 2m", "WatcherWait": 5 * 10 ** 9}, "Plugins": {"Enabled": True, "Folder": ""}, "Agents": "sonomill,deezer",
          "LastFM": {"Enabled": True, "ApiKey": "PRIVATE-2", "Secret": ""}, "Tags": {"mood": {"Aliases": ["tmoo"]}}, "ExtAuth": {"TrustedSources": ""},
          "DevUIShowConfig": True, "DevSomething": 3, "BrandNew": {"Speed": 7, "ApiToken": "PRIVATE-3"}}


class Asked(Exception):
    pass


class Ctx:
    def __init__(self):
        self.lines = []

    def need_confirm(self, body, text):
        if not body.get("confirmed"):
            raise Asked(text)

    def log(self, text):
        self.lines.append(text)


class Api:
    def __init__(self, cfg=None, error=None):
        self.cfg, self.error = CONFIG if cfg is None else cfg, error

    def config(self):
        if self.error:
            raise self.error
        return {"id": "config", "configFile": "/data/navidrome.toml", "config": self.cfg}


def changed(**kw):
    c = json.loads(json.dumps(CONFIG))
    for k, v in kw.items():
        block, _, name = k.rpartition("__")
        (c[block] if block else c)[name] = v
    return c


class Case(unittest.TestCase):
    url = "http://127.0.0.1:4533"

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name) / "config.json"
        self.file.write_text("{}", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SONO_NAVIDROME", "SONO_ND_PORT", "SONO_WEB", "SONO_IN_DOCKER"))}
        for m in (mock.patch.object(sonopaths, "CONFIG_FILE", self.file), mock.patch.object(sonopaths, "NAVIDROME_URL", self.url),
                  mock.patch.object(S, "_CACHE", {"t": -1e9, "v": None}), mock.patch.object(S, "_connect", lambda: Api()),
                  mock.patch("sonomill.ops.funnelstat.status", lambda: {"url": None}), mock.patch.object(S, "_on", lambda what: True),
                  mock.patch.dict(os.environ, env, clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def web(self, url, base="/sonomill", port=4541):
        s = dict(exposure.load(), **{"listener_web.public_url": url, "listener_web.base_path": base, "listener_web.port": port})
        return mock.patch.object(exposure, "load", lambda *a: s)


class Address(Case):
    def at(self, url):
        return mock.patch.object(sonopaths, "NAVIDROME_URL", url)

    def test_with_nothing_known_the_browser_decides(self):
        with self.web(""):
            self.assertEqual(S.place(), {"own": "", "guess": "", "port": 4533, "path": "", "locked": ""})
            with self.at("http://navidrome:4533/music"):               # Docker's own name for it
                self.assertEqual({k: S.place()[k] for k in ("guess", "port", "path")}, {"guess": "", "port": 4533, "path": "/music"})
                with mock.patch.dict(os.environ, {"SONO_ND_PORT": "4633"}):     # published on another port
                    self.assertEqual(S.place()["port"], 4633)

    def test_a_shared_host_name_is_navidromes_too(self):
        with self.at("http://navidrome:4533/nd"), self.web("https://music.example.com/sonomill/"):
            self.assertEqual(S.place()["guess"], "https://music.example.com/nd")

    def test_a_home_network_address_keeps_the_host_and_takes_navidromes_port(self):
        with self.web("http://192.168.1.20:4541/sonomill/"):
            self.assertEqual(S.place()["guess"], "http://192.168.1.20:4533")

    def test_a_listener_page_with_its_own_host_name_says_nothing(self):
        with self.web("https://songs.example.com/", base="/"):
            self.assertEqual(S.place()["guess"], "")

    def test_a_funnel_and_an_address_other_devices_can_use(self):
        with self.web(""):
            with self.at("http://100.64.0.9:4533"):
                self.assertEqual(S.place()["guess"], "http://100.64.0.9:4533")
                with mock.patch("sonomill.ops.funnelstat.status", lambda: {"url": "https://pc.tail.ts.net/"}):
                    self.assertEqual(S.place()["guess"], "https://pc.tail.ts.net")

    def test_what_is_typed_wins_and_is_tidied(self):
        for typed, kept in (("https://m.example.com/", "https://m.example.com"), ("192.168.1.20:4533", "http://192.168.1.20:4533"),
                            ("http://m.example.com/nd/app/#/album/recentlyAdded", "http://m.example.com/nd"), ("http://[fd00::1]:4533", "http://[fd00::1]:4533"), ("", "")):
            self.assertEqual(S.clean_address(typed), kept, typed)
        for bad in ("javascript:alert(1)", "ftp://x.example.com", "http://u:p@x.example.com", "http://x.example.com:99999", "http://x.example.com/?a=1", "http://", "two words"):
            with self.assertRaises(ValueError, msg=bad):
                S.clean_address(bad)

    def test_saving_asks_first_and_can_be_undone(self):
        ctx = Ctx()
        with self.assertRaises(Asked) as a:
            P.act("address", {"address": "https://m.example.com"}, ctx)
        self.assertIn("https://m.example.com", str(a.exception))
        self.assertEqual(self.file.read_text(encoding="utf-8"), "{}")
        code, r = P.act("address", {"address": "https://m.example.com", "confirmed": True}, ctx)
        self.assertEqual((code, r["data"]["place"]["own"]), (200, "https://m.example.com"))
        code, r = P.act("address", {"address": "", "confirmed": True}, ctx)
        self.assertEqual((code, r["data"]["place"]["own"]), (200, ""))
        self.assertEqual(len(ctx.lines), 2)
        self.assertEqual(P.act("address", {"address": "nope nope"}, ctx)[0], 400)
        self.assertEqual(P.act("other", {}, ctx)[0], 400)

    def test_an_environment_variable_locks_it(self):
        with mock.patch.dict(os.environ, {"SONO_NAVIDROME_ADDRESS": "https://env.example.com"}):
            self.assertEqual((S.place()["own"], S.place()["locked"]), ("https://env.example.com", "SONO_NAVIDROME_ADDRESS"))
            code, r = P.act("address", {"address": "https://m.example.com", "confirmed": True}, Ctx())
        self.assertEqual(code, 400)
        self.assertIn("SONO_NAVIDROME_ADDRESS", r["error"])


class ServerSettings(Case):
    def rows(self, **kw):
        return {r["key"]: r for g in S.server(Api(changed(**kw)))["groups"] for r in g["rows"]}

    def test_the_list_says_each_value_and_the_line_that_changes_it(self):
        r = self.rows()
        self.assertEqual((r["SessionTimeout"]["value"], r["Scanner.WatcherWait"]["value"], r["Scanner.Schedule"]["value"]), ("48h", "5s", "@every 2m"))
        self.assertEqual(r["SessionTimeout"]["lines"], {"file": 'SessionTimeout = "48h"', "env": 'ND_SESSIONTIMEOUT: "48h"'})
        self.assertEqual(r["Scanner.Enabled"]["lines"], {"file": "Scanner.Enabled = true", "env": 'ND_SCANNER_ENABLED: "true"'})
        self.assertEqual((r["PlaylistsPath"]["value"], r["Tags"]["value"], r["Tags"]["lines"]), ("Empty", "1 set", None))

    def test_no_secret_leaves_the_server(self):
        d = P.get()["data"]
        self.assertNotIn("PRIVATE", json.dumps(d))
        r = self.rows()
        self.assertEqual((r["LastFM.ApiKey"]["value"], r["LastFM.Secret"]["value"], r["BrandNew.ApiToken"]["value"]), ("Set", "Not set", "Set"))
        self.assertNotIn("PasswordEncryptionKey", r)

    def test_what_is_only_navidromes_look_or_for_its_makers_is_left_out(self):
        r = self.rows()
        self.assertFalse({"DefaultTheme", "DevUIShowConfig", "DevSomething", "ConfigFile"} & set(r))

    def test_a_setting_this_list_does_not_know_is_still_shown(self):
        last = S.server(Api())["groups"][-1]
        self.assertEqual((last["title"], [r["key"] for r in last["rows"]]), (S.NEW, ["BrandNew.ApiToken", "BrandNew.Speed"]))

    def test_every_name_is_listed_once(self):
        keys = [k.lower() for _t, rows in S.GROUPS for k in rows]
        self.assertEqual(sorted({k for k in keys if keys.count(k) > 1}), [])
        self.assertEqual(sorted(set(keys) & S.LEFT_OUT), [])

    def test_a_flat_list_reads_the_same(self):
        self.assertEqual(S.flat([{"key": "Scanner.Enabled", "envVar": "ND_SCANNER_ENABLED", "value": False}]), {"Scanner.Enabled": False})

    def test_navidrome_in_docker_is_noticed_from_outside(self):
        with mock.patch("sonomill.ops.bridge.in_docker", lambda: False):
            self.assertTrue(S.server(Api())["docker"])
            self.assertFalse(S.server(Api(changed(DataFolder="D:\\NavidromeData")))["docker"])

    def test_it_asks_at_the_address_navidrome_answers_on(self):
        # Navidrome 0.65.0 has the route "/config/*": without the slash it answers 404, and the page then blamed DevUIShowConfig
        class Navidrome(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def do_GET(self):
                ok = self.path == "/api/config/"
                self.send_response(200 if ok else 404)
                self.end_headers()
                self.wfile.write(json.dumps({"id": "config", "configFile": "", "config": CONFIG}).encode() if ok else b"")

        web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Navidrome)
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        api = nd_admin.NativeAPI.__new__(nd_admin.NativeAPI)
        api.url, api.token, api.timeout = "http://127.0.0.1:%d" % web.server_port, "t", 10
        s = S.server(api)
        self.assertEqual(s["state"], "ok")
        self.assertEqual({r["name"]: r["off"] for r in S.links(s["pages"])}["Share links"], "EnableSharing")     # sharing is off there

    def test_when_they_cannot_be_read_it_says_why(self):
        s = S.server(Api(error=RuntimeError("GET /api/config -> HTTP 404")))
        self.assertEqual((s["state"], s["lines"]["file"], s["groups"]), ("hidden", "DevUIShowConfig = true", []))
        self.assertEqual(S.server(Api(error=OSError("down")))["state"], "unreachable")
        self.assertEqual(S.server(Api(cfg=[]))["state"], "unreachable")
        with mock.patch.object(S, "_connect", side_effect=RuntimeError("no admin login")):
            r = P.get()
        self.assertEqual((r["data"]["server"]["state"], r["status"]), ("no_login", "info"))


class Warnings(Case):
    def keys(self, **kw):
        return [w["key"] for w in S.server(Api(changed(**kw)))["warnings"]]

    def test_a_normal_navidrome_has_none(self):
        self.assertEqual(self.keys(), [])
        self.assertEqual(S.warnings({}), [])                            # an older one without these settings

    def test_each_one_that_stops_something(self):
        self.assertEqual(self.keys(Scanner__Enabled=False, AutoImportPlaylists=False, Plugins__Enabled=False, EnableUserEditing=False, EnableNowPlaying=False),
                         ["Scanner.Enabled", "AutoImportPlaylists", "Plugins.Enabled", "EnableUserEditing", "EnableNowPlaying"])
        w = S.warnings({"Plugins.Enabled": False})[0]
        self.assertEqual(w["lines"], {"file": "Plugins.Enabled = true", "env": 'ND_PLUGINS_ENABLED: "true"'})

    def test_what_sonomill_does_not_use_is_no_problem(self):
        with mock.patch.object(S, "_on", lambda what: False):
            self.assertEqual(self.keys(EnableUserEditing=False, EnableNowPlaying=False), [])

    def test_playlist_folders(self):
        for path, fine in (("", True), ("**", True), (".:**/**", True), (".;_playlists/**", True), (".:./_playlists/*", True), (".", False), ("Lists", False), ("_playlists/**", False)):
            with self.subTest(path=path):
                self.assertEqual(self.keys(PlaylistsPath=path), [] if fine else ["PlaylistsPath"])

    def test_the_menu_row_counts_them(self):
        with mock.patch("sonomill.ops.bridge.status", lambda: {"state": "on"}):
            self.assertEqual(menu._navidrome({}), "Plugin connected")
            S._CACHE.update(v=None)
            with mock.patch.object(S, "_connect", lambda: Api(changed(AutoImportPlaylists=False))):
                self.assertEqual(menu._navidrome({}), "Plugin connected, 1 setting to look at")


class Links(Case):
    def test_a_page_navidrome_has_switched_off_says_so(self):
        d = P.get()["data"]
        off = {x["name"]: x["off"] for x in d["links"] if x["off"]}
        self.assertEqual(off, {"Share links": "EnableSharing", "Transcoding formats": "EnableTranscodingConfig"})
        self.assertNotIn("pages", d["server"])

    def test_without_its_settings_every_link_is_there(self):
        self.assertEqual([x["off"] for x in S.links({})], [""] * len(S.LINKS))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(Case):
    def js(self, code, **data):
        src = ("const D = %s;\nconst P = await import(%s);\nconst L = await import(%s);\n" % (json.dumps(data), json.dumps((JS / "pages" / "navidromesettings.js").as_uri()), json.dumps((JS / "ui" / "navidromelink.js").as_uri())) + code)
        pre = "globalThis.document = {addEventListener(){}, documentElement: {dataset: {}}, querySelector(){return null}, createElement(){return {style: {}, setAttribute(){}, appendChild(){}}}}; globalThis.localStorage = {getItem(){return null}, setItem(){}}; globalThis.location = {hash: '', hostname: 'x', origin: 'http://x', protocol: 'http:'}; globalThis.matchMedia = () => ({matches: false, addEventListener(){}}); globalThis.addEventListener = () => {};\n"
        r = subprocess.run(["node", "--input-type=module", "-e", pre + src], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_the_address_for_each_way_of_opening_the_page(self):
        got = self.js("""const at = (p, href, admin) => { const u = new URL(href); return L.addressOf(p, {protocol: u.protocol, origin: u.origin, hostname: u.hostname}, admin); };
          const none = {own: '', guess: '', port: 4533, path: '/nd'};
          console.log(JSON.stringify([at(none, 'http://localhost:4540/'), at(none, 'http://192.168.1.20:4541/sonomill/admin/', {home: '/sonomill/'}), at(none, 'https://m.example.com/sonomill/admin/', {home: '/sonomill/'}),
            at(none, 'http://[fd00::1]:4540/'), at({...none, guess: 'https://g.example.com'}, 'http://localhost:4540/'), at({...none, own: 'https://o.example.com', guess: 'https://g.example.com'}, 'http://localhost:4540/')]));""")
        self.assertEqual(got, ["http://localhost:4533/nd", "http://192.168.1.20:4533/nd", "https://m.example.com/nd", "http://[fd00::1]:4533/nd", "https://g.example.com", "https://o.example.com"])

    def test_what_the_page_shows(self):
        with mock.patch.object(S, "_connect", lambda: Api(changed(Agents="<b>", Plugins__Enabled=False))):
            d = P.get()["data"]
        links, server, warn, hidden = self.js("""console.log(JSON.stringify([P.linksHtml(D.d, 'https://m.example.com'), P.serverHtml(D.d.server), P.warnHtml(D.d.server), P.serverHtml(D.h)]));""",
                                              d=d, h=S.server(Api(error=RuntimeError("GET /api/config -> HTTP 404"))))
        self.assertIn('href="https://m.example.com/app/#/library"', links)
        self.assertNotIn("#/transcoding", links)
        self.assertNotIn("#/plugin", links)
        self.assertIn("Switched off in Navidrome (EnableSharing)", links)
        self.assertIn("&lt;b&gt;", server)
        self.assertNotIn("<b><b>", server)
        self.assertIn("ND_SCANNER_SCHEDULE", server)                    # its data is in /data, so it runs in Docker
        self.assertIn("ND_PLUGINS_ENABLED", warn)
        self.assertIn("ND_DEVUISHOWCONFIG", hidden)


if __name__ == "__main__":
    unittest.main()
