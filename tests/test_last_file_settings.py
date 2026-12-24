"""The last settings that only config.json had (roadmap 78f part 2, 24 Dec 2026): song requests, the Ask box and the models of single
jobs, ComfyUI's address, and other services to watch.
    python -m unittest tests.test_last_file_settings -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import common  # noqa: E402
import serverdata  # noqa: E402
import sonopaths  # noqa: E402
from panels import ai_helpers, alert_settings, cover_settings  # noqa: E402
from sonomill.covers import settings as covers  # noqa: E402
from sonomill.covers import vision  # noqa: E402
from sonomill.mixes import playlistbox  # noqa: E402
from sonomill.settings import catalogue as C  # noqa: E402
from sonomill.settings import helpers, watch  # noqa: E402
from sonoweb import settings as web  # noqa: E402

PAGES = ROOT / "dashboard" / "static" / "app" / "js" / "pages"


class Asked(Exception):
    pass


class Ctx:
    is_local, is_tailnet, proxied, user = True, False, False, "owner"

    def __init__(self):
        self.lines = []

    def need_confirm(self, body, text):
        if not body.get("confirmed"):
            raise Asked(text)

    def log(self, text):
        self.lines.append(text)


class Case(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name) / "config.json"
        self.write({"timezone": "UTC"})
        env = {k: v for k, v in os.environ.items() if k not in ("SONO_ASSISTANT", "SONO_COMFYUI_URL", "SONO_PLAYLIST_BOX_ENABLED")}
        told = mock.patch("admin_alert.notify")
        for m in (mock.patch.object(sonopaths, "CONFIG_FILE", self.file), mock.patch.object(playlistbox, "CONFIG_FILE", self.file),
                  mock.patch.object(covers, "CONFIG", self.file), mock.patch.object(serverdata, "_config_file", lambda: self.file),
                  mock.patch.object(common, "_assistant_block", lambda: self.read().get("assistant") or {}), mock.patch.dict(os.environ, env, clear=True)):
            m.start()
            self.addCleanup(m.stop)
        self.told = told.start()
        self.addCleanup(told.stop)

    def write(self, d):
        self.file.write_text(json.dumps(d), encoding="utf-8")

    def read(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def draw(self, page, call):
        code = ("globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '' };"
                "globalThis.document = { addEventListener() {}, documentElement: { dataset: {} } }; globalThis.window = globalThis;\n"
                "const m = await import(%s); console.log(JSON.stringify(%s)); process.exit(0);" % (json.dumps((PAGES / page).as_uri()), call))
        r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)


class Helpers(Case):
    def save(self, changes, **more):
        return ai_helpers.act("save", dict({"changes": changes, "confirmed": True}, **more), Ctx())

    def test_the_page_shows_what_the_jobs_use(self):
        v, box = ai_helpers.get()["data"]["values"], playlistbox.settings(True)
        self.assertEqual({k: v["playlist_box." + k] for k in ("model", "model_url", "big_model", "big_model_url")},
                         {k: box[k] for k in ("model", "model_url", "big_model", "big_model_url")})
        self.assertEqual((v["assistant.enabled"], (v["assistant.wake"], v["assistant.wake_idle_min"]), v["assistant.model"]),
                         (common.assistant_enabled(), common.assistant_wake(), common.assistant_model()))

    def test_after_a_save_the_jobs_use_it(self):
        new = {"assistant.enabled": False, "assistant.wake": False, "assistant.wake_idle_min": "45", "assistant.model": "a/b", "cover_vision_model": "c-vl",
               "playlist_box.model": "small", "playlist_box.model_url": "http://10.0.0.2:1234/v1/", "playlist_box.big_model": "big", "playlist_box.big_model_url": "https://x.test/v1"}
        self.assertEqual(self.save(new)[0], 200)
        box = playlistbox.settings(True)
        self.assertEqual((box["model"], box["model_url"], box["big_model"], box["big_model_url"]), ("small", "http://10.0.0.2:1234/v1", "big", "https://x.test/v1"))
        self.assertEqual((common.assistant_enabled(), common.assistant_wake(), common.assistant_model()), (False, (False, 45), "a/b"))
        self.assertEqual(vision.model_name(self.read()), "c-vl")
        self.save({"playlist_box.model": "", "assistant.model": ""})
        self.assertEqual((playlistbox.settings(True)["model"], common.assistant_model()), (playlistbox.DEFAULTS["model"], ""))

    def test_a_new_address_says_what_goes_there_and_tells_the_owner(self):
        with self.assertRaises(Asked) as asked:
            ai_helpers.act("save", {"changes": {"playlist_box.model_url": "https://x.test/v1"}}, Ctx())
        self.assertIn("names of songs, go to that address", str(asked.exception))
        self.told.assert_not_called()
        self.save({"playlist_box.model_url": "https://x.test/v1"})
        self.told.assert_called_once()
        self.save({"assistant.wake": False})
        self.told.assert_called_once()

    def test_wrong_values_and_strangers(self):
        before = self.file.read_bytes()
        for bad in ({"playlist_box.model_url": "ftp://x"}, {"playlist_box.model_url": "http://x y"}, {"assistant.model": "a b"}, {"assistant.wake_idle_min": 4},
                    {"assistant.wake": 1}, {"playlist_box.enabled": True}, {"ai_backend": "x"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.save(bad)[0], 400)
        c = Ctx()
        c.is_local = False
        self.assertEqual(ai_helpers.act("save", {"changes": {"assistant.wake": False}, "confirmed": True}, c)[0], 403)
        self.assertEqual(self.file.read_bytes(), before)

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_both_cards_hold_every_setting_and_search_finds_them(self):
        html = "".join(self.draw("modelsettings.js", "['ask', 'jobs'].map(i => m.helperHtml(i, %s))" % json.dumps(ai_helpers.get()["data"])))
        self.assertEqual(sorted(re.findall(r'data-k="([\w.]+)"', html)), sorted(helpers.settings().all))
        finds = [e["find"][0] for e in C._ENTRIES if e["find"][0].startswith("#mo-")]
        self.assertEqual(sorted(finds), sorted("#" + i for i in re.findall(r'\bid="(mo-[^"]+)"', html)))


class Watch(Case):
    def act(self, action, ctx=None, **body):
        return alert_settings.act("watch_" + action, dict(body, confirmed=True), ctx or Ctx())

    def extra(self):
        return [s for s in serverdata.services() if s[0] not in ("Navidrome", "Dashboard") and "LM" not in s[0] and "AI" not in s[0]]

    def test_health_looks_after_what_was_added(self):
        with self.assertRaises(Asked) as asked:
            alert_settings.act("watch_add", {"name": "Lidarr", "port": "8686", "level": "bad"}, Ctx())
        self.assertIn("Look after Lidarr, port 8686?", str(asked.exception))
        self.assertEqual(self.act("add", name="Lidarr", port="8686", level="bad", host="")[0], 200)
        self.act("add", name="NAS", port="445", level="", host="nas.local")
        self.assertIn(("Lidarr", "127.0.0.1", 8686, "bad"), self.extra())
        self.assertIn(("NAS", "nas.local", 445, None), self.extra())
        self.assertEqual([w["name"] for w in alert_settings.get()["data"]["watch"]], ["Lidarr", "NAS"])
        self.assertEqual(self.act("remove", name="Lidarr", port=8686, host="127.0.0.1")[0], 200)
        self.assertEqual([s[0] for s in self.extra()], ["NAS"])
        self.assertEqual(self.act("remove", name="Lidarr", port=8686)[0], 404)

    def test_a_row_the_admin_cannot_see_survives(self):
        """The owner's own services are left out of a proxied admin's answers, so only one row changes at a time."""
        rows = [{"name": "Immich", "port": 2283, "level": "bad", "note": "mine"}, "odd", {"name": "Old", "port": "x"}]
        self.write({"health_services": rows})
        self.act("add", name="Lidarr", port=8686, level="warn")
        self.assertEqual(self.read()["health_services"], rows + [{"name": "Lidarr", "port": 8686, "level": "warn"}])
        self.act("remove", name="Lidarr", port=8686)
        self.assertEqual(self.read()["health_services"], rows)

    def test_wrong_values_are_refused(self):
        self.act("add", name="A", port=1, level="")
        before = self.file.read_bytes()
        for bad in (dict(name="", port=2), dict(name="B", port=0), dict(name="B", port=70000), dict(name="B", port="x"), dict(name="<b>", port=2), dict(name="B", port=1),
                    dict(name="B", port=2, host="http://x"), dict(name="B", port=2, host="a/b"), dict(name="B", port=2, level="loud"), dict(name="x" * 41, port=2)):
            with self.subTest(bad=bad):
                self.assertEqual(self.act("add", **bad)[0], 400)
        self.assertEqual(self.file.read_bytes(), before)

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_the_list_on_the_page(self):
        self.write({"health_services": [{"name": "A <b>", "port": 1, "level": None}, {"name": "B", "port": 2, "host": "nas", "level": "bad"}]})
        html = self.draw("alertsettings.js", "m.watchHtml(%s)" % json.dumps(watch.load()))
        self.assertIn("A &lt;b&gt;", html)
        self.assertIn("Port 1 on this computer. Only shown.", html)
        self.assertIn("Port 2 on nas. Problem when it stops.", html)
        self.assertEqual(html.count("data-unwatch"), 2)
        self.assertIn("Nothing yet", self.draw("alertsettings.js", "m.watchHtml([])"))


class TheRest(Case):
    def test_comfyuis_address(self):
        def act(url, **more):
            return cover_settings.act("comfyui", dict({"url": url}, **more), Ctx())
        with self.assertRaises(Asked) as asked:
            act("http://10.0.0.9:8188/")
        self.assertIn("The pictures of your covers are sent there.", str(asked.exception))
        self.assertEqual(act("http://10.0.0.9:8188/", confirmed=True)[0], 200)
        self.assertEqual(covers.comfyui_url(), "http://10.0.0.9:8188")
        self.assertEqual(act("http://10.0.0.9:8188")[1]["message"], "Nothing changed.")
        self.assertEqual(act("10.0.0.9", confirmed=True)[0], 400)
        self.told.assert_called_once()
        self.write(dict(self.read(), laptop_ip="10.0.0.5"))
        act("", confirmed=True)
        self.assertEqual(covers.comfyui_url(), "http://10.0.0.5:8188")

    def test_nightly_songs_can_be_changed_on_people(self):
        with mock.patch.object(web, "CONFIG", self.file):
            web.save_block("requests", {"grow_per_night_new": "3", "grow_needs_approval": True})
            r = web.requests(True)
        self.addCleanup(web.reset)
        self.assertEqual((r["grow_per_night_new"], r["grow_needs_approval"]), (3, True))
        page = (PAGES / "peoplesettings.js").read_text(encoding="utf-8")
        for k in ("grow_per_night_new", "grow_needs_approval"):
            self.assertIn(k + ": '", page)

    def test_only_folders_and_a_program_are_left_in_the_file(self):
        self.assertEqual({e["key"] for e in C._ENTRIES if e["at"] == C.CONFIG_FILE[0] and e["key"] and e["find"] == list(C.CONFIG_FILE[1])},
                         {"sources.quarantine", "sources.promote_to", "sources.bandcampsync"})


if __name__ == "__main__":
    unittest.main()
