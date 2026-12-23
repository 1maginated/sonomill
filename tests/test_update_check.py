"""Roadmap item 29: update notifications (updatecheck.py and the updates panel). No network: every fetch is faked."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

import updatecheck as U  # noqa: E402


def rel(tag, pre=False, draft=False):
    return {"tag_name": tag, "prerelease": pre, "draft": draft, "name": "Sonomill " + tag,
            "html_url": "https://evil.example/" + tag, "published_at": "2026-12-20T10:00:00Z"}


RELEASES = [rel("v0.3.0-beta.2", pre=True), rel("v0.2.1"), rel("v0.2.0"), rel("v0.4.0", draft=True), rel("not-a-version")]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.cfg = d / "config.json"
        self.state = d / "update-check.json"
        self.cfg.write_text("{}", encoding="utf-8")
        self.calls, self.sent = [], []
        self.releases = list(RELEASES)
        self.offline = False
        self.targets = {"ntfy": "https://ntfy.example/x"}

        def fetch():
            self.calls.append(1)
            if self.offline:
                raise OSError("offline")
            return self.releases
        self.old = (U.STATE, U.CONFIG, U._fetch, U.installed, U._send, U._targets)
        self.real_fetch = U._fetch
        U._targets = lambda: self.targets
        U.STATE, U.CONFIG, U._fetch = str(self.state), str(self.cfg), fetch
        U.installed = lambda: "0.2.0"
        U._send = lambda title, text: self.sent.append((title, text)) or 1

    def tearDown(self):
        U.STATE, U.CONFIG, U._fetch, U.installed, U._send, U._targets = self.old
        self.tmp.cleanup()

    def config(self, **kw):
        self.cfg.write_text(json.dumps({"updates": kw}), encoding="utf-8")


class Versions(unittest.TestCase):
    def test_parse_and_order(self):
        order = ["0.1.0", "0.2.0-beta.1", "0.2.0-beta.2", "0.2.0-beta.10", "0.2.0", "v0.2.1", "0.10.0", "1.0.0"]
        keys = [U.vkey(v) for v in order]
        self.assertEqual(keys, sorted(keys))
        self.assertIsNone(U.vkey("latest"))
        self.assertIsNone(U.vkey("v1.2"))
        self.assertIsNone(U.vkey("1.2.3/../x"))

    def test_newer(self):
        self.assertTrue(U.newer("0.2.1", "0.2.0"))
        self.assertFalse(U.newer("0.2.0", "0.2.0"))
        self.assertFalse(U.newer("0.2.0-beta.1", "0.2.0"))
        self.assertTrue(U.newer("0.3.0-beta.1", "0.2.0"))
        self.assertFalse(U.newer("junk", "0.2.0"))

    def test_installed_reads_the_package(self):
        U2 = __import__("importlib").reload(U)
        self.assertRegex(U2.installed(), r"^\d+\.\d+\.\d+")


class Pick(unittest.TestCase):
    def test_stable_skips_prereleases_drafts_and_junk(self):
        self.assertEqual(U.pick(RELEASES, "stable")["version"], "0.2.1")

    def test_beta_includes_prereleases(self):
        self.assertEqual(U.pick(RELEASES, "beta")["version"], "0.3.0-beta.2")

    def test_url_is_built_from_the_tag_not_taken_from_the_api(self):
        r = U.pick(RELEASES, "stable")
        self.assertEqual(r["url"], "https://github.com/1maginated/sonomill/releases/tag/v0.2.1")

    def test_nothing_usable(self):
        self.assertIsNone(U.pick([rel("x"), {"bad": 1}, "str"], "beta"))
        self.assertIsNone(U.pick("not a list", "stable"))


class Check(Base):
    def test_finds_a_newer_release_and_notifies_once(self):
        s = U.check(now=1000)
        self.assertTrue(s["newer"])
        self.assertEqual(s["latest"]["version"], "0.2.1")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("0.2.1", self.sent[0][0])
        self.assertIn("https://github.com/1maginated/sonomill/releases/tag/v0.2.1", self.sent[0][1])
        U.check(now=1000 + U.WEEK_S + 1)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(len(self.sent), 1, "the same version is announced only once")

    def test_network_at_most_weekly(self):
        U.check(now=1000)
        U.check(now=1000 + 3600)
        U.check(now=1000 + U.WEEK_S - 1)
        self.assertEqual(len(self.calls), 1)
        U.check(now=1000 + U.WEEK_S)
        self.assertEqual(len(self.calls), 2)

    def test_force_checks_now(self):
        U.check(now=1000)
        U.check(now=1001, force=True)
        self.assertEqual(len(self.calls), 2)

    def test_a_new_version_is_announced_again(self):
        U.check(now=1000)
        self.releases.insert(0, rel("v0.2.2"))
        U.check(now=1000 + U.WEEK_S)
        self.assertEqual([t for t, _ in self.sent][-1], "Sonomill 0.2.2 is out")
        self.assertEqual(len(self.sent), 2)

    def test_up_to_date_sends_nothing(self):
        self.releases = [rel("v0.2.0")]
        s = U.check(now=1000)
        self.assertFalse(s["newer"])
        self.assertEqual(self.sent, [])

    def test_switched_off_never_touches_the_network(self):
        self.config(check=False)
        s = U.check(now=1000, force=True)
        self.assertFalse(s["enabled"])
        self.assertFalse(s["newer"])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.sent, [])

    def test_env_switch_wins(self):
        os.environ["SONO_UPDATE_CHECK"] = "0"
        try:
            self.assertFalse(U.check(now=1000)["enabled"])
            self.assertEqual(self.calls, [])
        finally:
            del os.environ["SONO_UPDATE_CHECK"]

    def test_beta_channel_and_channel_change_rechecks(self):
        U.check(now=1000)
        self.config(channel="beta")
        s = U.check(now=1001)
        self.assertEqual(len(self.calls), 2, "a new channel checks again at once")
        self.assertEqual(s["latest"]["version"], "0.3.0-beta.2")
        self.assertEqual(s["channel"], "beta")

    def test_unknown_channel_falls_back_to_stable(self):
        self.config(channel="nightly")
        self.assertEqual(U.settings()["channel"], "stable")

    def test_failure_keeps_the_last_answer_and_retries_sooner(self):
        U.check(now=1000)
        self.offline = True
        s = U.check(now=1000 + U.WEEK_S)
        self.assertEqual(s["error"], "This server couldn't connect to GitHub")
        self.assertEqual(s["latest"]["version"], "0.2.1")
        U.check(now=1000 + U.WEEK_S + 60)
        self.assertEqual(len(self.calls), 2, "no hammering right after a failure")
        self.offline = False
        s = U.check(now=1000 + U.WEEK_S + U.RETRY_S)
        self.assertEqual(len(self.calls), 3)
        self.assertIsNone(s["error"])

    def test_beta_retries_after_an_hour_and_the_updater_sooner(self):
        self.config(channel="beta")
        self.offline = True
        s = U.check(now=1000)
        self.assertEqual((s["retry_at"], s["failing"]), (1000 + U.BETA_S, False))
        U.check(now=1000 + 900)
        self.assertEqual(len(self.calls), 1)
        U.check(now=1000 + 900, retry_s=840)                # the updater's tick inside the install window
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(U.status(now=1000 + U.FAILING_S)["failing"], "counted from the first failure")
        self.offline = False
        s = U.check(now=1900 + U.BETA_S)
        self.assertEqual((s["error"], s["retry_at"], s["failing"]), (None, None, False))

    def test_a_failure_saved_by_an_older_version_is_tried_at_once(self):
        U._save({"error": "could not reach GitHub", "tried_at": 1000, "checked_at": 900, "channel": "stable"})
        self.assertIsNone(U.check(now=1001)["error"])

    def test_githubs_limit_waits_for_the_time_github_names(self):
        def limited():
            self.calls.append(1)
            raise urllib.error.HTTPError(U.API, 403, "rate limit", {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "3000"}, None)
        U._fetch = limited
        s = U.check(now=1000)
        self.assertIn("hourly limit", s["error"])
        self.assertEqual(s["retry_at"], 3000)
        U.check(now=2500, retry_s=840)
        self.assertEqual(len(self.calls), 1, "not before GitHub allows it")
        U.check(now=3000)
        self.assertEqual(len(self.calls), 2)

    def test_the_reason_is_the_real_one(self):
        E = urllib.error
        for e, words in ((ValueError("cut off"), "couldn't read"), (TimeoutError(), "in time"), (E.URLError(TimeoutError()), "in time"),
                         (E.URLError(OSError("no route")), "couldn't connect"), (E.HTTPError(U.API, 502, "bad", {}, None), "HTTP 502"),
                         (E.HTTPError(U.API, 403, "no", {}, None), "HTTP 403")):
            why, again = U.why_failed(e, 1000)
            self.assertIn(words, why)
            self.assertIsNone(again)
        self.assertEqual(U.why_failed(E.HTTPError(U.API, 429, "slow", {"Retry-After": "120"}, None), 1000)[1], 1120)

    def test_a_release_list_over_a_million_bytes_is_read(self):
        """22 Dec 2026: 30 Betas with long notes made the list 1,003,076 bytes, and a read of 1,000,000 cut it off."""
        big = json.dumps([rel("v0.2.%d" % i) | {"body": "x" * 40000} for i in range(30)]).encode()
        self.assertGreater(len(big), 1_000_000)
        with mock.patch.object(U.urllib.request, "urlopen", lambda req, timeout: contextlib.closing(io.BytesIO(big))):
            self.assertEqual(len(self.real_fetch()), 30)
            with mock.patch.object(U, "MAX_BYTES", 1000), self.assertRaises(ValueError):
                self.real_fetch()

    def test_stable_finds_its_release_behind_thirty_betas(self):
        self.releases = [rel("v0.3.1-beta.%d" % i, pre=True) for i in range(30, 0, -1)]
        with mock.patch.object(U, "_fetch_latest", return_value=[rel("v0.3.0")]) as latest:
            self.assertEqual(U.check(now=1000)["latest"]["version"], "0.3.0")
            self.config(channel="beta")
            self.assertEqual(U.check(now=1001)["latest"]["version"], "0.3.1-beta.30")
        latest.assert_called_once()

    def test_failed_notification_is_tried_again(self):
        self.targets = {"ntfy": "x"}
        U._send = lambda title, text: 0
        U.check(now=1000)
        self.assertNotEqual(U.load().get("notified"), "0.2.1")
        U._send = lambda title, text: (self.sent.append(title) or 1)
        U.check(now=1100)
        self.assertEqual(len(self.calls), 1, "retrying the message does not check GitHub again")
        self.assertEqual(self.sent, ["Sonomill 0.2.1 is out"])

    def test_no_alert_targets_counts_as_told(self):
        self.targets = {}
        U.check(now=1000)
        self.assertEqual(U.load().get("notified"), "0.2.1")

    def test_after_updating_the_old_answer_is_not_newer(self):
        U.check(now=1000)
        U.installed = lambda: "0.2.1"
        self.assertFalse(U.status(now=1001)["newer"])

    def test_a_beta_install_says_which_release_stable_waits_for(self):
        self.assertFalse(U.status(now=1000)["installed_beta"])
        U.installed = lambda: "0.3.1-beta.4"
        s = U.status(now=1000)
        self.assertTrue(s["installed_beta"])
        self.assertEqual(s["stable_from"], "0.3.1")              # a release sorts after its betas
        self.assertFalse(U.allowed("0.3.1-beta.4", "0.3.0", "stable")[0])   # never back down by itself
        self.assertTrue(U.allowed("0.3.1-beta.4", "0.3.1", "stable")[0])
        js = (Path(__file__).resolve().parents[1] / "dashboard/static/app/js/pages/updatesettings.js").read_text(encoding="utf-8")
        self.assertIn("installed_beta", js)

    def test_status_never_fetches(self):
        s = U.status(now=1000)
        self.assertEqual(self.calls, [])
        self.assertIsNone(s["checked_at"])

    def test_corrupt_state_is_ignored(self):
        self.state.write_text("{not json", encoding="utf-8")
        self.assertTrue(U.check(now=1000)["newer"])


class Save(Base):
    def test_save_writes_the_block_and_validates(self):
        ok, err = U.save({"check": False, "channel": "beta"})
        self.assertIsNone(err)
        self.assertEqual(json.loads(self.cfg.read_text())["updates"], {"check": False, "channel": "beta"})
        ok, err = U.save({"channel": "nightly"})
        self.assertIsNotNone(err)
        ok, err = U.save({"check": "yes"})
        self.assertIsNotNone(err)
        ok, err = U.save({"other": 1})
        self.assertIsNotNone(err)

    def test_save_keeps_other_config(self):
        self.cfg.write_text(json.dumps({"nav": "x", "updates": {"check": True}}), encoding="utf-8")
        U.save({"channel": "beta"})
        d = json.loads(self.cfg.read_text())
        self.assertEqual(d["nav"], "x")
        self.assertEqual(d["updates"], {"check": True, "channel": "beta"})


class Ctx:
    is_local, is_tailnet, proxied = True, False, False

    def __init__(self):
        self.logged = []

    def need_confirm(self, body, msg):
        pass

    def log(self, m):
        self.logged.append(m)


class Panel(Base):
    def setUp(self):
        super().setUp()
        import importlib.util
        spec = importlib.util.spec_from_file_location("updates_panel_test", ROOT / "dashboard" / "panels" / "updates.py")
        self.P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.P)

    def test_alert_when_newer(self):
        U.check(now=1000)
        res = self.P.get()
        self.assertTrue(res["data"]["newer"])
        a = res["alerts"][0]
        self.assertEqual(a["key"], "update-available")
        self.assertEqual(a["level"], "info")
        self.assertEqual(a["link"], "#/settings/updates")

    def test_no_alert_when_current_or_unchecked(self):
        self.assertEqual(self.P.get()["alerts"], [])

    def test_check_now_and_save(self):
        code, body = self.P.act("check", {}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(len(self.calls), 1)
        code, body = self.P.act("save", {"changes": {"channel": "beta"}}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(U.settings()["channel"], "beta")
        code, body = self.P.act("save", {"changes": {"channel": "x"}}, Ctx())
        self.assertEqual(code, 400)

    def test_remote_callers_are_refused(self):
        c = Ctx()
        c.is_local = False
        code, _ = self.P.act("check", {}, c)
        self.assertEqual(code, 403)

    def test_settings_tab_and_index_exist(self):
        pages = (ROOT / "dashboard/static/app/js/pages.js").read_text(encoding="utf-8")
        self.assertIn("{ id: 'updates', title: 'Updates' }", pages)
        idx = (ROOT / "dashboard/static/app/js/pages/settings.js").read_text(encoding="utf-8")
        self.assertIn("tab: 'updates'", idx)

    def test_popup_is_shown_once_per_version(self):
        js = (ROOT / "dashboard/static/app/js/updatepopup.js").read_text(encoding="utf-8")
        self.assertIn("navdash.update.seen", js)
        self.assertIn("/api/panel/updates", js)
        app = (ROOT / "dashboard/static/app/js/app.js").read_text(encoding="utf-8")
        self.assertIn("updatepopup.js", app)

    def test_privacy_doc_mentions_the_check(self):
        doc = (ROOT / "docs/PRIVACY.md").read_text(encoding="utf-8")
        self.assertIn("api.github.com", doc)
        self.assertIn('"check": false', doc)


if __name__ == "__main__":
    unittest.main()
