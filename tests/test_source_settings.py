"""Settings > Music sources (roadmap 78e, 24 Dec 2026): the SoundCloud, Bandcamp and download settings that only config.json had.
    python -m unittest tests.test_source_settings -v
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
import sonopaths  # noqa: E402
from panels import music_sources as P  # noqa: E402
from sonomill.fetch import extsources as E  # noqa: E402
from sonomill.settings import sources as S  # noqa: E402

PAGES = ROOT / "dashboard" / "static" / "app" / "js" / "pages"


class Asked(Exception):
    pass


class Ctx:
    is_local, proxied, user = True, False, "owner"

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
        self.dir = Path(d.name)
        self.file = self.dir / "config.json"
        self.write({"timezone": "UTC", "sources": {"_note": "keep me", "quarantine": str(self.dir / "wait"), "promote_to": str(self.dir / "lib")}})
        env = {k: v for k, v in os.environ.items() if not k.startswith("SONO_SOURCES_") and k != "SONO_CLEAN_TAGS"}
        for m in (mock.patch.object(sonopaths, "CONFIG_FILE", self.file), mock.patch.object(E, "CONFIG", self.file), mock.patch.dict(os.environ, env, clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def write(self, d):
        self.file.write_text(json.dumps(d), encoding="utf-8")

    def read(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def save(self, ctx=None, **changes):
        return P.act("save", {"changes": changes, "confirmed": True}, ctx or Ctx())


class Saving(Case):
    def test_it_asks_first_then_the_jobs_see_it(self):
        with self.assertRaises(Asked) as asked:
            P.act("save", {"changes": {"soundcloud": False, "audio_format": "keep", "bandcamp": True}}, Ctx())
        self.assertIn("SoundCloud: off; audio format: As the site has it.", str(asked.exception))      # Bandcamp is on already
        self.assertNotIn("soundcloud", self.read()["sources"])
        ctx = Ctx()
        code, got = self.save(ctx, soundcloud=False, audio_format="keep", bandcamp=True, auto_promote_hours="6")
        self.assertEqual((code, got["data"]["values"]["soundcloud"]), (200, False))
        self.assertEqual(self.read(), {"timezone": "UTC", "sources": {"_note": "keep me", "quarantine": str(self.dir / "wait"), "promote_to": str(self.dir / "lib"),
                                                                      "soundcloud": False, "audio_format": "keep", "auto_promote_hours": 6}})
        self.assertEqual((E.settings()["soundcloud"], E.settings()["audio_format"], E.settings()["auto_promote_hours"]), (False, "keep", "6"))
        self.assertEqual(len(ctx.lines), 1)

    def test_nothing_changed_writes_nothing(self):
        before = self.file.read_bytes()
        code, got = P.act("save", {"changes": S.values()}, Ctx())             # and doesn't ask
        self.assertEqual((code, got["message"]), (200, "Nothing changed."))
        self.assertEqual(self.file.read_bytes(), before)

    def test_tidy_names_is_its_own_setting(self):
        self.save(clean_tags=False)
        self.assertIs(self.read()["clean_tags"], False)
        self.assertNotIn("clean_tags", self.read()["sources"])
        self.assertIs(S.values()["clean_tags"], False)

    def test_wrong_values_are_refused(self):
        before = self.file.read_bytes()
        for bad in ({"audio_format": "exe"}, {"soundcloud": "yes"}, {"auto_promote": True}, {"auto_promote_hours": "soon"}, {"auto_promote_hours": -1},
                    {"auto_promote_hours": "nan"}, {"auto_promote_hours": 99999}, {"bandcamp_format": "flac --x"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.save(**bad)[0], 400)
        self.assertEqual(self.file.read_bytes(), before)

    def test_the_program_and_the_folders_cannot_be_set_from_a_browser(self):
        for k in ("bandcampsync", "quarantine", "promote_to", "bandcamp_cookies"):
            self.assertEqual(self.save(**{k: "x"})[0], 400, k)

    def test_the_environment_wins_and_says_so(self):
        with mock.patch.dict(os.environ, {"SONO_SOURCES_BANDCAMP": "0", "SONO_CLEAN_TAGS": "off"}):
            d = S.current()
            self.assertEqual((d["values"]["bandcamp"], d["values"]["clean_tags"]), (False, False))
            self.assertEqual(d["locked"], {"bandcamp": "SONO_SOURCES_BANDCAMP", "clean_tags": "SONO_CLEAN_TAGS"})
            code, got = self.save(bandcamp=True)
            self.assertEqual(code, 400)
            self.assertIn("SONO_SOURCES_BANDCAMP", got["error"])

    def test_every_default_of_the_jobs_is_on_the_page_or_left_out_on_purpose(self):
        elsewhere = {"quarantine", "promote_to", "bandcampsync",                                     # stay in the file
                     "soundcloud_cookies", "bandcamp_cookies", "musicbrainz_contact",                 # sign-ins and Services and keys
                     "soundcloud_discovery", "bandcamp_discovery", "discovery_youtube_mix"}           # Mixes and Discovery (78f)
        self.assertEqual(set(E.SOURCE_DEFAULTS) - set(S.KEYS), elsewhere)

    def test_an_odd_value_in_the_file_does_not_break_the_page(self):
        self.write({"sources": {"auto_promote_hours": "often", "bandcamp_format": "ogg", "audio_format": 3}})
        d = S.current()
        self.assertEqual((d["values"]["auto_promote_hours"], d["values"]["bandcamp_format"], d["values"]["audio_format"]), (24, "ogg", "mp3"))
        self.assertEqual(self.save(bandcamp_format="ogg", soundcloud=False)[0], 200)
        self.assertEqual(self.read()["sources"]["bandcamp_format"], "ogg")


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class Page(Case):
    def card(self, name, d):
        code = ("globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '' };"
                "globalThis.document = { addEventListener() {}, documentElement: { dataset: {} } }; globalThis.window = globalThis;\n"
                "const m = await import(%s); console.log(JSON.stringify(%s.map(c => m.cardHtml(c, %s)))); process.exit(0);"
                % (json.dumps((PAGES / "sourcesettings.js").as_uri()), json.dumps(name), json.dumps(d)))
        r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def test_every_setting_is_on_exactly_one_card(self):
        html = "".join(self.card(["youtube", "soundcloud", "bandcamp", "new"], S.current()))
        self.assertEqual(sorted(re.findall(r'data-k="(\w+)"', html)), sorted(S.KEYS))
        self.assertIn(str(self.dir / "wait"), html)

    def test_locked_odd_and_missing(self):
        self.write({"sources": {"bandcamp_format": "<b>"}})
        with mock.patch.dict(os.environ, {"SONO_SOURCES_BANDCAMP": "0"}):
            html = self.card(["bandcamp"], S.current())[0]
        self.assertRegex(html, r'id="ms-bandcamp" data-k="bandcamp" disabled')
        self.assertIn("SONO_SOURCES_BANDCAMP", html)
        self.assertIn('<option value="&lt;b&gt;" selected>', html)
        self.assertIn("the bandcampsync program", html)
        self.assertIn("a Bandcamp sign-in", html)

    def test_the_sign_ins_have_one_home(self):
        keys, page = ((PAGES / f).read_text(encoding="utf-8") for f in ("keys.js", "sourcesettings.js"))
        self.assertNotIn("kx-cookie", keys)
        self.assertIn('href="#/settings/sources"', keys)
        for c in ("ytdlp_cookies", "soundcloud_cookies", "bandcamp_cookies"):
            self.assertIn("'%s'" % c, page)


if __name__ == "__main__":
    unittest.main()
