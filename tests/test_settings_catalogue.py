"""One list of every setting, which the command bar searches (24 Dec 2026, roadmap 78a).

sonomill/settings/catalogue.py names each setting, the words people use for it, where it is and how to land on it. These
tests fail when a stored setting has no entry, when an entry points at a control no page draws, and when a secret would
leave the server."""
import json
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
import sonopaths  # noqa: E402
from sonomill.settings import catalogue as C  # noqa: E402

JS = ROOT / "dashboard" / "static" / "app" / "js"
# page/tab -> the files that draw it
FILES = {"settings/covers": "coversettings", "settings/lyrics": "lyricssettings", "settings/worker": "workersettings",
         "settings/schedule": "schedulesettings automations", "settings/storage": "storagesettings", "settings/connect": "exposuresettings exposureform",
         "settings/alerts": "alertsettings", "settings/keys": "keys", "settings/updates": "updatesettings", "settings/startup": "startupsettings",
         "settings/server": "serverconfig", "settings/navidrome": "bridgesettings navidromesettings otherplugins navidromechange", "settings/models": "modelsettings settingfields", "settings/config": "settings",
         "settings/setup": "setupguide", "settings/sources": "sourcesettings settingfields", "settings/library": "librarysettings", "settings/mixes": "mixsettings settingfields", "settings/listeningtest": "listeningtest", "listeners/people": "listeners personaccount", "listeners/add": "listeners", "settings/people": "peoplesettings",
         "listeners/collections": "collections", "settings/security": "securitysettings exposureform", "library/tagging": "library tempotags",
         "library/names": "tidynames", "library/follow": "following", "library/tags": "activitytags", "library/playlist": "playlistbox",
         "library/health": "libraryhealth bettercopies missingfiles", "settings/access": "settings", "settings/modules": "settings",
         "system/machines": "system", "system/backups": "system", "system/ask": "system"}


def drawn(files, what):
    """Whether a page's source can draw this id, attribute, class or text. An id may be built: `wk-${k}` draws wk-wait."""
    src = "\n".join((JS / "pages" / (f + ".js")).read_text(encoding="utf-8") for f in files.split())
    if what.startswith("#"):
        want = what[1:]
        if want.startswith("sx-") and re.search(r"id: '%s'" % re.escape(want[3:]), src):
            return True
        if want.startswith("cx-") and "fid(k)" in src and any("cx-" + re.sub(r"[._]", "-", k) == want for k in C.stored()):
            return True
        ids = re.findall(r'id="([^"]+)"', src) + re.findall(r"check\('([\w-]+)'", src)
        return any(re.fullmatch("".join(".+" if part.startswith("${") else re.escape(part) for part in re.split(r"(\$\{[^}]*\})", i) if part), want)
                   for i in ids)
    if what.startswith("[") and ", [" in what:            # whichever stands first on the page: every one of them is drawn
        return all(drawn(files, w) for w in what.split(", "))
    if what.startswith("["):
        attr, val = re.fullmatch(r'\[([\w-]+)(?:="(.*)")?\]', what).groups()
        if val is None:
            return attr in src or re.sub(r"-(\w)", lambda m: m.group(1).upper(), attr[5:]) in src
        return '%s="%s"' % (attr, val) in src or (attr == "aria-label" and ("('%s'" % val in src or '("%s"' % val in src))
    if what.startswith("."):
        return what[1:] in src or what == ".card"
    return what in src


class EveryStoredSetting(unittest.TestCase):
    def test_every_part_can_be_read(self):
        for block, read in C.BLOCKS.items():
            if block == "sound_data" and not (ROOT / "sonomill" / "audio" / "sound_data.py").exists():
                continue
            with self.subTest(block=block):
                self.assertTrue(read())

    def test_a_setting_without_an_entry_fails(self):
        listed = {e["key"] for e in C._ENTRIES}
        missing = sorted(set(C.stored()) - listed - set(C.NO_SCREEN))
        self.assertEqual(missing, [], "add these to sonomill/settings/catalogue.py, or to NO_SCREEN there with the reason")

    def test_no_entry_and_no_exception_is_left_over(self):
        have = set(C.stored())
        gone = {e["key"] for e in C._ENTRIES if e["key"] and not e["key"].startswith("look.")} - have
        self.assertEqual(sorted(gone), [])
        self.assertEqual(sorted(set(C.NO_SCREEN) - have), [])
        keys = [e["key"] for e in C._ENTRIES if e["key"]]
        self.assertEqual(sorted({k for k in keys if keys.count(k) > 1}), [])

    def test_every_look_setting_of_the_browser_has_an_entry(self):
        src = (JS / "store.js").read_text(encoding="utf-8")
        ui = set(re.findall(r"^  (\w+): \(\) => ls\.get\('navdash\.ui\.", src, re.M)) | {"home"}
        self.assertEqual({e["key"][5:] for e in C._ENTRIES if e["key"].startswith("look.")}, ui)


class WhereTheyAre(unittest.TestCase):
    def test_each_entry_opens_a_control_the_page_draws(self):
        for e in C._ENTRIES:
            for what in e["find"]:
                with self.subTest(setting=e["name"], find=what):
                    self.assertTrue(drawn(FILES[e["at"]], what))

    def test_each_page_is_one_of_the_dashboards(self):
        src = (JS / "pages.js").read_text(encoding="utf-8")
        for at in {e["at"] for e in C._ENTRIES}:
            page, tab = at.split("/")
            block = re.search(r"^  %s: \{(.*?)^  \}," % page, src, re.M | re.S).group(1)
            self.assertIn("id: '%s'" % tab, block, at)


class Values(unittest.TestCase):
    def test_values_read_like_the_page(self):
        w = C.words_for
        self.assertEqual([w(True, None), w(12.0, "GB"), w(50, "%"), w(0.25, "share"), w("", "zone"), w([], None), w(["a", "b"], None), w("light", C.STYLE)],
                         ["On", "12 GB", "50%", "25%", "This computer's own", "None", "2", "Light"])

    def test_a_secret_is_only_ever_set_or_not_set(self):
        from sonomill.core import sonokeys
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "config.json"
            f.write_text(json.dumps({"ytdlp_cookies": "SECRET-path", "sources": {"bandcamp_cookies": "SECRET-path", "musicbrainz_contact": "SECRET@x.test"},
                                     "listener_web": {"blocked_logins": ["SECRET-name"]}, "requests": {"banned": ["SECRET-name"]}}), encoding="utf-8")
            with mock.patch.object(sonopaths, "CONFIG_FILE", f), mock.patch.object(sonokeys, "get", lambda k: "SECRET-" + k):
                rows = {e["key"]: e["value"] for e in C.entries() if e["key"]}
        self.assertNotIn("SECRET", json.dumps(rows))
        self.assertEqual((rows["keys.ntfy_url"], rows["cookies.ytdlp_cookies"], rows["cookies.soundcloud_cookies"]), ("Set", "Set", "Not set"))

    def test_one_broken_part_does_not_hide_the_rest(self):
        with mock.patch.dict(C.BLOCKS, {"users": lambda: 1 / 0}):
            keys = {e["key"] for e in C.entries()}
        self.assertNotIn("users.multiuser", keys)
        self.assertIn("lyrics.engine", keys)

    def test_the_panel_hands_over_the_list(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("panel_settings_list", ROOT / "dashboard" / "panels" / "settings_list.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertGreater(len(mod.get()["data"]["entries"]), 200)


# what somebody types -> the setting that has to come first
TYPED = {"Lidarr": "Lidarr address", "two-step": "Two-step sign-in for admins", "two step": "Two-step sign-in for admins", "2fa": "Two-step sign-in for admins",
         "time zone": "Time zone", "timezone": "Time zone", "wifi": "How people reach this server", "dark mode": "Theme",
         "reset password": "Reset somebody's password", "disk full": "Watch free space", "beta": "Update channel",
         "bacup": None, "wallpaper": "Wallpaper", "audio format": "Audio format from SoundCloud and Bandcamp", "restart": "Restart Sonomill"}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Searching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        entries = [{k: v for k, v in e.items() if k != "show"} for e in C.entries()]
        script = """
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
const { search, rows, land } = await import(%s);
const list = rows(%s), typed = %s, out = {};
for (const t of typed) out[t] = search(list, t).map(x => x.label);
// a page that draws its control late, and one that never draws the first choice
const el = name => ({ name, tagName: 'INPUT', htmlFor: '', closest: () => null, matches: () => true, contains: () => true, focus() { this.focused = true; },
  scrollIntoView() {}, classList: { add() {}, remove() {} }, querySelector: () => null });
let asked = 0; const late = el('late'), next = el('next'), wait = { every: 1, first: 40, all: 120 };
const a = await land({ querySelector: s => (s === '#late' && ++asked > 3 ? late : null) }, ['#late'], () => true, wait);
const b = await land({ querySelector: s => (s === '#next' ? next : null) }, ['#gone', '#next'], () => true, wait);
const c = await land({ querySelector: () => null }, ['#gone'], () => true, wait);
const d = await land({ querySelector: () => late }, ['#late'], () => false, wait);
console.log(JSON.stringify({ out, places: list.find(x => x.label === 'Time zone'), land: [a && a.name, late.focused, b && b.name, c, d] }));
process.exit(0);
""" % (json.dumps((JS / "settingsearch.js").as_uri()), json.dumps(entries), json.dumps(list(TYPED)))
        with tempfile.TemporaryDirectory() as t:           # too long for a Windows command line
            f = Path(t) / "run.mjs"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run(["node", str(f)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr)
        cls.r = json.loads(r.stdout)

    def test_the_words_people_use_find_the_setting(self):
        for typed, first in TYPED.items():
            with self.subTest(typed=typed):
                self.assertEqual((self.r["out"][typed] or [None])[0], first)

    def test_a_result_says_where_it_is(self):
        self.assertEqual((self.r["places"]["sub"], self.r["places"]["href"]), ("Settings, Server config", "#/settings/server"))

    def test_landing_waits_for_the_page_and_takes_the_next_best(self):
        self.assertEqual(self.r["land"], ["late", True, "next", None, None])

    def test_the_command_bar_uses_the_list(self):
        app = (JS / "app.js").read_text(encoding="utf-8")
        self.assertIn("out.push(...knownSettings())", app)
        self.assertIn("data-find=", app)
        self.assertIn("goToSetting();", app)


if __name__ == "__main__":
    unittest.main()
