"""Changing Navidrome's own settings, and the way back when it doesn't start (roadmap 78m, 25 Dec 2026).
    python -m unittest tests.test_navidrome_change -v

Most tests use a made-up Navidrome that reads its settings file as the real one does. RealNavidrome runs Navidrome's own Docker image, only
on GitHub's throwaway computers.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import admin_alert  # noqa: E402
import sonopaths  # noqa: E402
from panels import nd_change as P  # noqa: E402
from sonomill.settings import ndchange as C, ndfile as F, ndserver as S  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js" / "pages"
HOUR = 3600 * 10 ** 9
KEY, SECRET = "0a1b" * 8, "c3d4" * 8


class File(unittest.TestCase):
    def test_a_new_file(self):
        self.assertEqual(F.change("", {"EnableDownloads": False, "Scanner.Schedule": "@every 1h"}), 'EnableDownloads = false\nScanner.Schedule = "@every 1h"\n')

    def test_only_the_value_changes(self):
        old = '# mine\r\nMusicFolder = "/m"  # the music\r\n\r\n[scanner]\r\nschedule = "1h" # why # so\r\n\r\n[LastFM]\r\n'
        new = F.change(old, {"Scanner.Schedule": "0", "LastFM.ApiKey": "ab", "EnableSharing": True})
        self.assertEqual(new, old.replace('"1h"', '"0"').replace("[scanner]", "EnableSharing = true\r\n[scanner]").replace("[LastFM]\r\n", '[LastFM]\r\nApiKey = "ab"\r\n'))

    def test_a_look_alike_elsewhere_stays(self):
        old = 'Note = """\n[Scanner]\nSchedule = "x"\n"""\n[Plugins.Scanner]\nSchedule = "y"\n[[Jukebox.Devices]]\nSchedule = "z"\n'
        new = tomllib.loads(F.change(old, {"Scanner.Schedule": "0"}))
        self.assertEqual((new.pop("Scanner"), new), ({"Schedule": "0"}, tomllib.loads(old)))

    def test_a_spelling_that_is_there_is_kept(self):               # Navidrome loses one of two tables that differ in capitals
        self.assertEqual(F.change("scanner.Enabled = true\n", {"Scanner.Schedule": "0"}), 'scanner.Enabled = true\nscanner.Schedule = "0"\n')

    def test_a_last_line_without_an_end(self):
        self.assertEqual(F.change("[Scanner]", {"Scanner.Schedule": "0"}), '[Scanner]\nSchedule = "0"\n')
        self.assertEqual(F.change("EnableSharing = true", {"EnableSharing": False}), "EnableSharing = false")

    def test_what_it_can_not_do_safely_it_leaves(self):
        for text, word in (('Scanner = {Schedule = "1h"}\n', "safely"), ("Scanner = {Enabled = true}\n", "safely"), ("oops\n", "mistake"),
                           ('Scanner.Schedule = "1h"\nscanner.schedule = "2h"\n', "twice"), ("ND_SCANNER_SCHEDULE = \"1h\"\n", "ND_SCANNER_SCHEDULE")):
            with self.assertRaises(F.Unclear, msg=text) as e:
                F.change(text, {"Scanner.Schedule": "0"})
            self.assertIn(word, str(e.exception))


class Navidrome:
    """A container that reads /data/navidrome.toml when it starts, and stops when it can't use it. `env` wins over the file."""
    def __init__(self, data):
        self.file, self.env, self.port, self.refuse, self.never = data / "navidrome.toml", {}, 4533, False, False
        self.log, self.restarts, self.gone, self.data_folder = "", 0, False, "/data"
        self.boot()

    def boot(self):
        self.started, self.up = time.time(), False
        cfg = {"DataFolder": self.data_folder, "MusicFolder": "/music", "EnableDownloads": True, "EnableSharing": True, "DefaultShareExpiration": 8760 * HOUR, "DefaultDownloadableShare": False,
               "EnableExternalServices": True, "EnableInsightsCollector": True, "Agents": "deezer,listenbrainz", "Scanner": {"Schedule": "", "ScanOnStartup": True, "PurgeMissing": "never"},
               "LastFM": {"Enabled": True, "ApiKey": "", "Secret": ""}, "ListenBrainz": {"Enabled": True}, "Jellyfin": {"Enabled": False, "QuickConnect": True}}
        try:
            tree = tomllib.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}
        except tomllib.TOMLDecodeError as e:
            self.log += "FATAL: Navidrome could not open config file: While parsing config: %s\n" % e
            return
        got = {**F.flat(tree), **self.env}
        for block in (cfg, *[v for v in cfg.values() if isinstance(v, dict)]):
            pre = next((k.lower() + "." for k, v in cfg.items() if v is block), "")
            for k in block:
                if pre + k.lower() in got:
                    block[k] = got[pre + k.lower()]
        if cfg["Scanner"]["Schedule"] not in ("", "0") and not str(cfg["Scanner"]["Schedule"]).startswith("@every 1") and cfg["Scanner"]["Schedule"] not in C.SETTINGS["Scanner.Schedule"][1]:
            self.log += '\nbanner\nFATAL: invalid Scanner.Schedule "%s" (see https://example.org/cron#x): no\n' % cfg["Scanner"]["Schedule"]
            return
        if not isinstance(cfg["EnableDownloads"], bool):
            self.log += "FATAL: Error parsing config: decoding failed due to the following error(s):\n\n'EnableDownloads' cannot parse value as 'bool'\n"
            return
        if cfg["Scanner"]["Schedule"] == "0":
            cfg["Scanner"]["Schedule"] = ""
        if isinstance(cfg["DefaultShareExpiration"], str):
            cfg["DefaultShareExpiration"] = int(cfg["DefaultShareExpiration"][:-1]) * HOUR
        self.cfg, self.up = cfg, not self.never

    def docker(self, *args, timeout=0):
        if args[0] == "inspect":
            if self.gone:
                return 1, "", "no such container"
            if not self.up:
                self.started += 1                                      # Docker starts it again and again
            at = datetime.fromtimestamp(self.started, timezone.utc).isoformat().replace("+00:00", "789Z")
            return 0, json.dumps([{"State": {"Status": "running", "StartedAt": at}, "HostConfig": {"NetworkMode": "bridge"},
                                   "Config": {"Env": ["ND_CONFIGFILE=/data/navidrome.toml", "ND_BASEURL=", "ND_PASSWORDENCRYPTIONKEY=PRIVATE"] + ["ND_" + k.upper().replace(".", "_") + "=x" for k in self.env]},
                                   "NetworkSettings": {"Ports": {"4533/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(self.port)}], "9/tcp": None}}}]), ""
        if args[0] == "logs":
            return 0, "", self.log
        if self.refuse:
            return 1, "", "Error response from daemon: made-up trouble"
        self.restarts += 1
        self.boot()
        return 0, "", ""

    def config(self):
        cfg = json.loads(json.dumps(self.cfg))
        for k in ("ApiKey", "Secret"):
            v = cfg["LastFM"][k]
            cfg["LastFM"][k] = v and v[0] + "*" * (len(v) - 2) + v[-1]
        return {"configFile": "/data/navidrome.toml" if self.file.exists() else "", "config": cfg}

    def subsonic(self, what):
        return {"nowPlaying": {"entry": [{"username": "sam", "minutesAgo": 1}, {"username": "kim", "minutesAgo": 0}, {"username": "old", "minutesAgo": 50}]}}


class Asked(Exception):
    pass


class Ctx:
    is_local, is_tailnet, proxied, user = True, False, False, "owner"

    def __init__(self, **kw):
        self.lines = []
        self.__dict__.update(kw)

    def need_confirm(self, body, text):
        if not body.get("confirmed"):
            raise Asked(text)

    def log(self, text):
        self.lines.append(text)


class Case(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.data = self.dir / "data"
        self.data.mkdir()
        (self.data / "navidrome.db").write_bytes(b"db")
        self.file, self.alerts, self.said = self.data / "navidrome.toml", [], []
        self.nd = Navidrome(self.data)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SONO_ND", "SONO_IN_DOCKER"))}
        for m in (mock.patch.object(sonopaths, "DIGEST", self.dir / "digest"), mock.patch.object(sonopaths, "ND_DATA", self.data), mock.patch.object(sonopaths, "NAV", self.dir),
                  mock.patch.object(sonopaths, "NAVIDROME_URL", "http://127.0.0.1:4533"), mock.patch.object(C, "_docker", lambda *a, **k: self.nd.docker(*a)),
                  mock.patch.object(C, "_ping", lambda: self.nd.up), mock.patch.object(S, "_connect", lambda: self.nd), mock.patch.object(S, "_CACHE", {"t": -1e9, "v": None}),
                  mock.patch.object(C.time, "sleep", lambda s: None), mock.patch.object(C, "_alert", lambda *a: self.alerts.append(a)), mock.patch.object(C, "_log", self.said.append),
                  mock.patch("sonomill.ops.bridge.in_docker", lambda: False), mock.patch.dict(os.environ, env, clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def write(self, text):
        self.file.write_bytes(text.encode())
        self.nd.boot()
        self.nd.started += 5

    def change(self, new):
        return C.prepare(new)(by="owner", wait=True)

    def after(self, state, before, *words):
        """The way back worked: the note says so, the file is the old one, and Navidrome answers."""
        n = C.load()
        self.assertEqual(n["state"], state, n)
        for w in words:
            self.assertIn(w, n["message"])
        self.assertEqual(self.file.read_bytes() if self.file.exists() else None, before)
        self.assertFalse(Path(C._lock()).exists())
        return n


class Changes(Case):
    def test_a_change_goes_through(self):
        self.write('# mine\nMusicFolder = "/m"\n')
        self.assertTrue(self.change({"EnableDownloads": False, "Scanner.Schedule": "0", "DefaultShareExpiration": "168h", "Agents": True, "LastFM.ApiKey": KEY, "LastFM.Secret": SECRET}))
        text = self.file.read_text(encoding="utf-8")
        self.assertTrue(text.startswith('# mine\nMusicFolder = "/m"\n'))
        self.assertEqual(F.flat(tomllib.loads(text)), {"musicfolder": "/m", "enabledownloads": False, "scanner.schedule": "0", "defaultshareexpiration": "168h",
                                                       "agents": "sonomill,deezer,listenbrainz", "lastfm.apikey": KEY, "lastfm.secret": SECRET})
        self.assertEqual((C.load()["state"], self.nd.restarts, self.alerts), ("done", 1, []))
        v = C.view(fresh=True)
        self.assertEqual({k: v["values"][k] for k in ("EnableDownloads", "Scanner.Schedule", "DefaultShareExpiration", "Agents", "LastFM.ApiKey")},
                         {"EnableDownloads": False, "Scanner.Schedule": "0", "DefaultShareExpiration": "168h", "Agents": True, "LastFM.ApiKey": True})
        for text in (C._note().read_text(encoding="utf-8"), json.dumps(v), " ".join(self.said)):
            self.assertNotIn(KEY, text)
            self.assertNotIn(SECRET, text)
        self.assertTrue(self.change({"EnableDownloads": True}))        # right after another one, on the file it wrote itself

    def test_a_new_file_is_private(self):
        self.assertTrue(self.change({"EnableDownloads": False}))
        if os.name != "nt":
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_agents(self):
        for now, on, want in (("deezer,sonomill,lastfm", True, "sonomill,deezer,lastfm"), ("sonomill, deezer", False, "deezer"), ("", True, "sonomill,deezer,lastfm,listenbrainz")):
            self.assertEqual(C._stored("Agents", on, {"Agents": now}), want)


class TheWayBack(Case):
    """Every way a change can go wrong ends with the old file and a Navidrome that answers."""
    def test_a_value_navidrome_can_not_use(self):
        self.write('Scanner.Schedule = "@every 1h"\nLastFM.ApiKey = "%s"\n' % KEY)
        old = self.file.read_bytes()
        self.assertTrue(self.change({"Scanner.Schedule": "@every banana"}))
        n = self.after("undone", old, "didn't start", 'invalid Scanner.Schedule "@every banana"', "Navidrome answers again")
        self.assertNotIn("http", n["message"])
        self.assertTrue(self.nd.up)
        self.assertEqual(self.nd.cfg["Scanner"]["Schedule"], "@every 1h")
        self.assertEqual([a[2] for a in self.alerts], ["warn"])

    def test_with_no_file_before_there_is_none_after(self):
        self.change({"EnableDownloads": "perhaps"})
        self.after("undone", None, "cannot parse value as 'bool'")
        self.assertTrue(self.nd.up)

    def test_a_key_in_navidromes_own_words_is_hidden(self):
        self.write("EnableDownloads = true\n")
        self.change({"LastFM.Secret": SECRET, "Scanner.Schedule": SECRET})
        n = self.after("undone", b"EnableDownloads = true\n", 'Scanner.Schedule "(hidden)"')
        self.assertNotIn(SECRET, n["message"] + n["reason"] + repr(self.alerts) + self.said[-1])

    def test_something_stronger_sets_it(self):
        self.write("EnableDownloads = true\n")
        self.nd.env = {"enablesharing": False}
        self.nd.boot()
        self.nd.started += 5
        way = dict(C.route(), env=set())
        C.prepare({"EnableSharing": True}, way=way)(wait=True)
        self.after("undone", b"EnableDownloads = true\n", "didn't take the new value for Share links", "ND_ENABLESHARING")

    def test_docker_refuses(self):
        self.write("EnableDownloads = true\n")
        self.nd.refuse = True
        self.change({"EnableDownloads": False})
        self.after("undone", b"EnableDownloads = true\n", "Docker didn't restart Navidrome", "made-up trouble")

    def test_the_file_can_not_be_written(self):
        self.write("EnableDownloads = true\n")
        with mock.patch.object(C, "_write", side_effect=OSError(28, "full")):
            self.change({"EnableDownloads": False})
        self.after("undone", b"EnableDownloads = true\n", "couldn't be written", "wasn't restarted")
        self.assertEqual(self.nd.restarts, 0)

    def test_a_mistake_of_our_own(self):
        self.write("EnableDownloads = true\n")
        with mock.patch.object(C, "_took", side_effect=KeyError("x")):
            self.change({"EnableDownloads": False})
        self.after("undone", b"EnableDownloads = true\n", "Something went wrong here (KeyError)")

    def test_it_says_so_when_navidrome_stays_away(self):
        self.write("EnableDownloads = true\n")
        go = C.prepare({"EnableDownloads": False})
        self.nd.never = True
        self.assertFalse(go(wait=True))
        self.after("down", b"EnableDownloads = true\n", "still doesn't answer", "docker logs navidrome")
        self.assertEqual([a[2] for a in self.alerts], ["bad"])
        self.nd.gone = True
        self.assertEqual(P.get()["data"]["last"]["state"], "down")

    def cut_off(self, new):
        """The program ends after the new file is written, before the restart."""
        class Gone(BaseException):
            pass
        with mock.patch.object(C, "_restart", side_effect=Gone):
            with self.assertRaises(Gone):
                C.prepare(new)(wait=True)
        self.nd.boot()

    def test_a_change_that_was_cut_off(self):
        self.write("EnableDownloads = true\n")
        self.cut_off({"Scanner.Schedule": "@every banana"})
        self.assertFalse(self.nd.up)                                   # the PC started again, and Navidrome can't
        self.assertEqual(C.view(fresh=True)["state"], "running")
        self.assertTrue(C.recover(0))
        self.after("undone", b"EnableDownloads = true\n", "stopped in the middle")
        self.assertTrue(self.nd.up)
        self.assertFalse(C.recover(0))                                 # nothing left to do

    def test_the_old_file_comes_back_before_docker_is_up(self):
        self.write("EnableDownloads = true\n")
        self.cut_off({"Scanner.Schedule": "@every banana"})
        self.nd.gone = True
        self.assertFalse(C.recover(0))
        self.assertEqual(self.file.read_bytes(), b"EnableDownloads = true\n")
        self.assertTrue(C.running())
        self.nd.gone = False
        self.assertTrue(C.recover(0))
        self.after("undone", b"EnableDownloads = true\n")

    def test_recover_leaves_a_change_that_is_on_its_way(self):
        self.write("EnableDownloads = true\n")
        seen = []
        with mock.patch.object(C, "_restart", side_effect=lambda: (seen.append((C.recover(0), C.running())), self.nd.docker("restart"))[1][0:1] == (0,) and (True, "")):
            self.assertTrue(self.change({"EnableDownloads": False}))
        self.assertEqual((seen, C.load()["state"]), ([(False, True)], "done"))


class Before(Case):
    """What is found before anything is touched."""
    def refused(self, new, *words):
        old = self.file.read_bytes() if self.file.exists() else None
        with self.assertRaises(C.Refused) as e:
            C.prepare(new)(wait=True)
        for w in words:
            self.assertIn(w, str(e.exception))
        self.assertEqual((self.file.read_bytes() if self.file.exists() else None, self.nd.restarts), (old, 0))

    def test_an_edit_nobody_has_tried(self):
        self.write("EnableDownloads = true\n")
        self.file.write_text('SessionTimeout = "banana"\n', encoding="utf-8")
        os.utime(self.file, (time.time() + 60, time.time() + 60))
        self.refused({"EnableDownloads": False}, "Restart Navidrome once")

    def test_a_file_it_can_not_change(self):
        self.write('Scanner = {Schedule = "@every 1h"}\n')
        self.refused({"Scanner.Schedule": "0"}, "safely", "navidrome.toml")

    def test_another_container(self):
        self.nd.port = 4999
        self.refused({"EnableDownloads": False}, "port 4533")

    def test_no_data_folder(self):
        (self.data / "navidrome.db").unlink()
        self.refused({"EnableDownloads": False}, "nd_data")

    def test_without_docker(self):
        self.nd.gone = True
        self.refused({"EnableDownloads": False}, "can't reach Docker")
        self.nd.data_folder = "C:\\nd"
        self.nd.boot()
        self.refused({"EnableDownloads": False}, "a program of its own")
        with mock.patch("sonomill.ops.bridge.in_docker", lambda: True):
            self.refused({"EnableDownloads": False}, "inside Docker")

    def test_what_is_typed(self):
        cfg = S._read(fresh=True)["cfg"]
        for bad in ({"LogLevel": "debug"}, {"EnableDownloads": "no"}, {"Scanner.Schedule": "@every 1s"}, {"LastFM.ApiKey": "short"}, {"Scanner.PurgeMissing": None}):
            with self.assertRaises(ValueError, msg=bad):
                C.clean(bad, cfg)
        self.assertEqual(C.clean({"EnableDownloads": True, "LastFM.ApiKey": " ", "LastFM.Secret": SECRET.upper(), "Scanner.PurgeMissing": "full"}, cfg), {"LastFM.Secret": SECRET, "Scanner.PurgeMissing": "full"})
        with self.assertRaises(ValueError) as e:
            C.clean({"LastFM.Enabled": False}, dict(cfg, EnableExternalServices=False))
        self.assertIn("EnableExternalServices", str(e.exception))
        self.assertEqual(C.clean({"Scanner.Schedule": "@every 7m"}, dict(cfg, **{"Scanner.Schedule": "@every 7m"})), {})      # its own value may stay

    def test_the_container_gives_no_passwords_away(self):
        self.assertNotIn("PRIVATE", repr(C.container()))
        self.assertNotIn("ND_BASEURL", C.container()["env"])           # empty counts as not set, for Navidrome too


class ByHand(Case):
    NEW = {"EnableSharing": True, "EnableDownloads": False, "LastFM.ApiKey": KEY}

    def lines(self, new=None, **way):
        w = dict({"ok": False, "docker": True, "bundled": False, "env": set(), "native": ""}, **way)
        return C.by_hand(new or self.NEW, w, S._read(fresh=True)["cfg"])

    def test_sonomills_own_compose_file(self):
        env, file = self.lines(bundled=True)
        self.assertEqual((env["lines"], env["code"]), (["SONO_ND_ENABLESHARING=true"], C.RECREATE))
        self.assertIn(".env", env["where"])
        self.assertEqual((file["lines"], file["code"]), (["EnableDownloads = false", 'LastFM.ApiKey = "paste it here"'], "docker compose restart navidrome"))
        self.assertIn("[LastFM]", file["where"])

    def test_a_compose_file_of_their_own(self):
        step, = self.lines()
        self.assertEqual(step["lines"], ['ND_ENABLESHARING: "true"', 'ND_ENABLEDOWNLOADS: "false"', 'ND_LASTFM_APIKEY: "paste it here"'])

    def test_a_program_of_its_own(self):
        step, = self.lines(docker=False, native="C:\\Navidrome\\navidrome.ini", new={"Scanner.Schedule": "@every 1h"})
        self.assertEqual((step["lines"], step["then"], step["code"]), (['Scanner.Schedule = "@every 1h"'], "Then restart Navidrome", ""))
        self.assertIn("under [default]", step["where"])

    def test_the_compose_file_and_env_example_have_the_three(self):
        compose, env = ((ROOT / f).read_text(encoding="utf-8") for f in ("docker-compose.yml", ".env.example"))
        for k, name in C.IN_ENV.items():
            self.assertRegex(compose, r'%s: "\$\{%s:-' % (S.env_name(k), name))
            self.assertIn("# %s=" % name, env)
        self.assertIn('ND_ENABLESHARING: "${SONO_ND_ENABLESHARING:-false}"', compose)              # off unless somebody switches it on


class Panel(Case):
    def setUp(self):
        super().setUp()
        m = mock.patch.object(admin_alert, "notify", lambda ctx, what: self.alerts.append(what))
        m.start()
        self.addCleanup(m.stop)

    def save(self, changes, ctx=None, **body):
        return P.act("save", dict({"changes": changes}, **body), ctx or Ctx())

    def test_it_asks_and_says_who_is_listening(self):
        with self.assertRaises(Asked) as a:
            self.save({"EnableDownloads": False, "Scanner.PurgeMissing": "always"})
        for w in ("Downloads in apps: off", "for good", "the music stops for everyone", "kim and sam are listening now", "puts the old settings back"):
            self.assertIn(w, str(a.exception))
        self.assertEqual((self.nd.restarts, self.file.exists()), (0, False))

    def test_a_yes_changes_it(self):
        ctx = Ctx()
        with mock.patch.object(C.threading, "Thread") as T:
            code, r = self.save({"EnableDownloads": False, "LastFM.ApiKey": KEY}, ctx, confirmed=True)
        self.assertEqual((code, r["data"]["state"]), (200, "running"))
        self.assertEqual(self.save({"EnableDownloads": True}, confirmed=True)[0], 409)
        T.call_args.kwargs["target"](*T.call_args.kwargs["args"])
        self.assertEqual(P.get()["data"]["last"]["state"], "done")
        self.assertNotIn(KEY, repr(ctx.lines) + repr(self.alerts) + json.dumps(r) + json.dumps(P.get()))

    def test_part_by_hand(self):
        self.nd.env = {"enablesharing": False}
        self.nd.boot()
        code, r = self.save({"EnableSharing": True})
        self.assertEqual((code, r["hand"][0]["lines"], self.nd.restarts), (200, ['ND_ENABLESHARING: "true"'], 0))
        self.assertEqual(P.get()["data"]["hand"], ["EnableSharing"])

    def test_who_may(self):
        self.assertEqual(self.save({"EnableDownloads": False}, Ctx(is_local=False))[0], 403)
        self.assertEqual(self.save({"EnableDownloads": 3})[0], 400)
        self.assertEqual(self.save({})[1]["message"], "Nothing changed.")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_what_the_page_shows(self):
        data = {"ok": P.get()["data"], "run": {"state": "running", "last": {"state": "running", "step": "wait", "words": "<b>x"}},
                "bad": {"state": "down", "words": "Downloads in apps: off", "message": "<i>Look", "ended": 1}, "hand": [{"where": "In .env", "lines": ["A=<1>"], "then": "Then run this", "code": "docker x"}]}
        data["cant"] = dict(data["ok"], can=False, why="Sonomill runs inside Docker here.", hand=["EnableSharing"])
        src = """globalThis.document = {addEventListener(){}, documentElement: {dataset: {}}, querySelector(){return null}, createElement(){return {style: {}, setAttribute(){}, appendChild(){}}}}; globalThis.localStorage = {getItem(){return null}, setItem(){}}; globalThis.location = {hash: '', hostname: 'x', origin: 'http://x', protocol: 'http:'}; globalThis.matchMedia = () => ({matches: false, addEventListener(){}}); globalThis.addEventListener = () => {};
          const D = %s; const P = await import(%s);
          console.log(JSON.stringify([P.formHtml(D.ok), P.formHtml(D.run), P.lastHtml(D.bad), P.handHtml(D.hand), P.formHtml(D.cant), P.changed({EnableDownloads: true, EnableSharing: false, 'LastFM.ApiKey': ' '}, D.ok)]));""" % (
            json.dumps(data), json.dumps((JS / "navidromechange.js").as_uri()))
        r = subprocess.run(["node", "--input-type=module", "-e", src], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        form, run, last, hand, cant, changed = json.loads(r.stdout)
        for k in C.SETTINGS:
            self.assertIn('data-k="%s"' % k, form)
        self.assertIn("Save and restart Navidrome", form)
        self.assertIn("Waiting for Navidrome to answer", run)
        self.assertNotIn("<b>x", run)
        self.assertIn("doesn't answer", last)
        self.assertIn("&lt;i&gt;", last)
        self.assertIn("A=&lt;1&gt;", hand)
        self.assertIn("Show the lines", cant)
        self.assertIn("inside Docker", cant)
        self.assertEqual(changed, {"EnableSharing": False})


@unittest.skipUnless(sys.platform.startswith("linux") and os.environ.get("GITHUB_ACTIONS") and shutil.which("docker"), "starts a real container, so only on GitHub's throwaway computers")
class RealNavidrome(unittest.TestCase):
    """The whole way with Navidrome's own image, as docker-compose.yml names it: a good change, a bad one, and one that is cut off."""
    BOX, PORT = "sonomill-test-navidrome", 45331

    def docker(self, *args):
        return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=300)

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        for n in ("data", "music"):
            (self.dir / n).mkdir()
        image = next(x.split()[1] for x in (ROOT / "docker-compose.yml").read_text(encoding="utf-8").splitlines() if "image: deluan/navidrome" in x)
        if self.docker("pull", "-q", image).returncode:
            self.skipTest("Navidrome's image can't be fetched now")
        self.addCleanup(self.docker, "rm", "-f", self.BOX)
        r = self.docker("run", "-d", "--name", self.BOX, "--restart", "unless-stopped", "--user", "%d:%d" % (os.getuid(), os.getgid()), "-p", "127.0.0.1:%d:4533" % self.PORT,
                        "-v", "%s:/data" % (self.dir / "data"), "-v", "%s:/music:ro" % (self.dir / "music"), "-e", "ND_ENABLEINSIGHTSCOLLECTOR=false", "-e", "ND_ENABLESHARING=false", image)
        self.assertEqual(r.returncode, 0, r.stderr)
        url = "http://127.0.0.1:%d" % self.PORT
        for m in (mock.patch.object(sonopaths, "DIGEST", self.dir / "digest"), mock.patch.object(sonopaths, "ND_DATA", self.dir / "data"), mock.patch.object(sonopaths, "NAVIDROME_URL", url),
                  mock.patch.object(S, "_CACHE", {"t": -1e9, "v": None}), mock.patch.object(C, "_alert", lambda *a: None), mock.patch("sonomill.ops.bridge.in_docker", lambda: False),
                  mock.patch.dict(os.environ, {"SONO_ND_CONTAINER": self.BOX, "ND_USER": "admin", "ND_PASS": "made-up-1"})):
            m.start()
            self.addCleanup(m.stop)
        self.assertTrue(C._wait(90), self.docker("logs", self.BOX).stderr)
        req = urllib.request.Request(url + "/auth/createAdmin", json.dumps({"username": "admin", "password": "made-up-1"}).encode(), {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).close()

    def test_the_whole_way(self):
        view = C.view(fresh=True)
        self.assertEqual((view["state"], view["can"], view["why"]), ("ok", True, ""))
        self.assertIn("EnableSharing", view["hand"])
        self.assertEqual(sorted(view["values"]), sorted(C.SETTINGS))
        file = Path(sonopaths.ND_DATA) / "navidrome.toml"
        good = C.clean({"EnableDownloads": False, "Scanner.Schedule": "@every 6h", "Scanner.PurgeMissing": "full", "DefaultShareExpiration": "168h", "Agents": True, "Jellyfin.Enabled": True,
                        "LastFM.ApiKey": KEY, "LastFM.Secret": SECRET}, S._read()["cfg"])
        self.assertEqual(len(good), 8)
        self.assertTrue(C.prepare(good)(wait=True), C.load())
        self.assertEqual(C.load()["state"], "done", C.load())
        kept = file.read_bytes()
        for bad, word in (({"Scanner.Schedule": "@every banana"}, "banana"), ({"EnableDownloads": "perhaps"}, "EnableDownloads"), ({"EnableSharing": True}, "ND_ENABLESHARING")):
            with self.subTest(bad=bad):
                way = dict(C.route(), env=set())
                self.assertTrue(C.prepare(bad, way=way)(wait=True), C.load())
                self.assertEqual((C.load()["state"], file.read_bytes()), ("undone", kept))
                self.assertIn(word, C.load()["message"])
                self.assertIs(C.view(fresh=True)["values"]["EnableDownloads"], False)
        code = "import os\nfrom sonomill.settings import ndchange as C\nimport sonopaths\nfrom pathlib import Path\nsonopaths.DIGEST, sonopaths.ND_DATA, sonopaths.NAVIDROME_URL = Path(%r), Path(%r), %r\nC._restart = lambda: os._exit(9)\nC.prepare({'Scanner.Schedule': '@every banana'})(wait=True)" % (
            str(sonopaths.DIGEST), str(sonopaths.ND_DATA), sonopaths.NAVIDROME_URL)
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(r.returncode, 9, r.stderr)
        self.assertIn(b"banana", file.read_bytes())
        self.docker("restart", self.BOX)                               # as if the computer started again
        self.assertFalse(C._ping())
        self.assertTrue(C.recover(30), C.load())
        self.assertEqual((C.load()["state"], file.read_bytes(), C._ping()), ("undone", kept, True))


if __name__ == "__main__":
    unittest.main()
