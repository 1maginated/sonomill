"""Settings > People and Settings > Sign-in and security (roadmap 78d, 24 Dec 2026): limits, access and two-step each have one home.
    python -m unittest tests.test_people_and_security -v
"""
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
import sonopaths  # noqa: E402,F401
from panels import song_requests as SR  # noqa: E402
from sonomill.settings import exposure as X, menu as M  # noqa: E402
from sonoweb import reqqueue  # noqa: E402

PAGES = ROOT / "dashboard" / "static" / "app" / "js" / "pages"


def read(name):
    return (PAGES / name).read_text(encoding="utf-8")


def node(code):
    r = subprocess.run(["node", "--input-type=module", "-e",
                        "globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} }; globalThis.location = { hash: '' };"
                        "globalThis.document = { addEventListener() {}, documentElement: { dataset: {} } }; globalThis.window = globalThis;\n" + code],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout)


def drawn(page, call, *args):
    return node("const m = await import(%s); console.log(JSON.stringify(m.%s(...%s))); process.exit(0);" % (json.dumps((PAGES / page).as_uri()), call, json.dumps(args)))


class BeforeAnybodyAsked(unittest.TestCase):
    def test_a_new_install_can_set_its_limits(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(reqqueue, "db_path", return_value=Path(d) / "none.db"):
            got = SR.get()
            self.assertEqual(set(got["data"]["settings"]), {"requests", "onboarding", "listener_dashboard"})
            self.assertNotIn("counts", got["data"])                       # Requests still says that nobody has asked yet
            self.assertNotIn("metrics", SR.feed())
        self.assertIn("!d.counts", read("requests.js"))

    def test_the_fold_follows_the_menu(self):
        rare = SR._settings()["advanced"]
        self.assertIn("listener_dashboard.password_min_length", rare)
        self.assertNotIn("requests.who", rare)
        self.assertTrue(all(M.advanced({"key": k, "name": ""}) for k in rare))


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class People(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = SR._settings()

    def test_every_setting_is_drawn_once_with_a_name(self):
        for block, values in self.d["settings"].items():
            html = drawn("peoplesettings.js", "blockHtml", block, "Song requests", values, self.d["advanced"])
            self.assertEqual(sorted(re.findall(r'data-k="(\w+)"', html)), sorted(values), block)
            for k in values:
                self.assertNotIn("<b>%s</b>" % k, html, "%s has no name" % k)

    def test_rare_ones_are_folded_only_when_there_are_three(self):
        dash = drawn("peoplesettings.js", "blockHtml", "listener_dashboard", "X", self.d["settings"]["listener_dashboard"], self.d["advanced"])
        self.assertLess(dash.index("rq-listener_dashboard-taste_lastfm"), dash.index("<details"))
        self.assertGreater(dash.index("rq-listener_dashboard-password_min_length"), dash.index("<details"))
        self.assertNotIn("<details", drawn("peoplesettings.js", "blockHtml", "onboarding", "X", self.d["settings"]["onboarding"], self.d["advanced"]))

    def test_the_switches(self):
        d = {"multiuser": True, "pool_rule": False, "hide_titles": False, "ramp": True, "env_override": "1"}
        html = drawn("peoplesettings.js", "everyoneHtml", d) + drawn("peoplesettings.js", "rampHtml", d)
        self.assertEqual(re.findall(r'data-(mu|pool|hide|ramp)="1" aria-pressed="(\w+)"', html), [("mu", "true"), ("pool", "false"), ("hide", "false"), ("ramp", "true")])
        self.assertIn("SONO_MULTIUSER=1", html)


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class Security(unittest.TestCase):
    def rules(self, **locked):
        d = {"settings": dict(X.DEFAULTS), "fields": [dict(v, key=k, help=v.get("help", ""), min=(v.get("range") or [0])[0], max=(v.get("range") or [0, 9])[-1])
                                                      for k, v in X.EDITABLE.items()], "locked": locked, "docker": False, "dash_port": 4640}
        return drawn("securitysettings.js", "rulesHtml", d, d["settings"])

    def test_the_sign_in_rules(self):
        html = self.rules()
        self.assertEqual(sorted(re.findall(r'data-k="([\w.]+)"', html)), ["admin_web.allow_ranges", "listener_web.blocked_logins", "listener_web.keep_days", "listener_web.login_fails_per_10min",
                                                                          "listener_web.session_hours", "listener_web.trusted_proxies", "listener_web.two_step_days"])
        self.assertIn('aria-label="Who can open the Admin tab"', html)
        self.assertIn("4640", html)
        self.assertRegex(html, r'id="sc-save" disabled')                  # nothing changed yet

    def test_what_the_environment_sets_is_locked(self):
        html = self.rules(**{"admin_web.access": "SONO_ADMIN_ACCESS", "listener_web.session_hours": "SONO_SESSION_HOURS"})
        self.assertNotIn('aria-label="Who can open the Admin tab"', html)
        self.assertRegex(html, r'id="cx-listener-web-session-hours"[^>]*disabled')

    def test_two_step_and_the_lost_phone(self):
        d = {"required": True, "locked": "", "error": "", "people": [{"id": "1", "name": "Ann <b>", "admin": True, "on": True, "since": 1766000000, "recovery_left": 1},
                                                                      {"id": "2", "name": "Bob", "admin": True, "on": False}]}
        html = drawn("securitysettings.js", "twoStepHtml", d)
        self.assertIn("Ann &lt;b&gt;", html)
        self.assertIn("1 recovery code left", html)
        self.assertEqual(html.count("data-two-off"), 1)
        self.assertIn("stays closed for them", html)
        html = drawn("securitysettings.js", "twoStepHtml", {"required": True, "locked": "", "error": "", "problem": "Its file <x> can't be used.", "people": []})
        self.assertIn("Its file &lt;x&gt; can", html)

    def test_devices_only_where_there_is_a_tailnet(self):
        d = {"devices": [], "tailnet": [], "tailscale": False, "checks": [{"id": "x", "name": "Row", "level": "ok", "text": "fine"}], "grant": "G", "server_ip": "1.2.3.4",
             "setup": {"tailscale": False, "grant": False}}
        html = drawn("securitysettings.js", "deviceCards", d)
        self.assertNotIn("Your devices", html)
        self.assertNotIn("Tailscale grant", html)
        d.update(tailscale=True, tailnet=[{"ip": "100.1.1.1", "name": "phone", "os": "android", "mine": True, "online": True}], devices=["100.9.9.9"],
                 setup={"tailscale": True, "grant": True, "shared_in": 1})
        html = drawn("securitysettings.js", "deviceCards", d)
        self.assertEqual(re.findall(r'data-ip="([\d.]+)" (checked)?', html), [("100.1.1.1", ""), ("100.9.9.9", "checked")])
        self.assertIn("Tailscale grant", html)


class OneHome(unittest.TestCase):
    def test_the_old_places_hold_no_settings(self):
        self.assertNotRegex(read("requests.js"), r"data-k|data-save|song_requests/settings")
        self.assertNotRegex(read("listeners.js"), r"data-mu|data-pool|data-ramp|data-hide=|data-two|data-ip|set_port|exposure")
        self.assertNotRegex(read("exposuresettings.js"), r"textRow\(d, draft, '(admin_web|listener_web\.(session|login|trusted|blocked))")

    def test_each_list_links_to_its_settings_and_back(self):
        for page in ("requests.js", "listeners.js"):
            self.assertIn('href="#/settings/people"', read(page), page)
        for to in ("#/listeners", "#/listeners/requests"):
            self.assertIn('href="%s"' % to, read("peoplesettings.js"))


if __name__ == "__main__":
    unittest.main()
