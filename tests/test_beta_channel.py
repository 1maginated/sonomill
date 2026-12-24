"""Beta channel (15 Dec 2026): a Beta pre-release after each green merge, and a Beta server that installs it once.

Covers .github/scripts/beta_tag.py (which tag, when none) on real temporary git repos, updatecheck.installed() reading
the Beta tag a checkout sits on, the hourly Beta check, and the quieter news for a Beta the updater installs itself."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import updatecheck as U  # noqa: E402

GIT = shutil.which("git")
_spec = importlib.util.spec_from_file_location("beta_tag", ROOT / ".github" / "scripts" / "beta_tag.py")
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


def run(repo, *args):
    return subprocess.run(["git", "-C", str(repo)] + list(args), check=True, capture_output=True, text=True).stdout


@unittest.skipUnless(GIT, "git is not installed")
class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        run(self.repo, "init", "-q", "-b", "main")
        run(self.repo, "config", "user.email", "t@example.invalid")
        run(self.repo, "config", "user.name", "t")
        run(self.repo, "config", "commit.gpgsign", "false")
        run(self.repo, "config", "tag.gpgsign", "false")
        (self.repo / "sonomill").mkdir()
        (self.repo / "changelog.d").mkdir()
        (self.repo / "tools").mkdir()
        shutil.copy(ROOT / "tools" / "changelog.py", self.repo / "tools" / "changelog.py")
        self.commit("0.3.0", "release 0.3.0")
        run(self.repo, "tag", "v0.3.0")
        U._tags_cache.clear()

    def tearDown(self):
        U._tags_cache.clear()
        self.tmp.cleanup()

    def commit(self, version, msg, fragment=None):
        (self.repo / "sonomill" / "__init__.py").write_text('__version__ = "%s"\n' % version, encoding="utf-8")
        if fragment:
            (self.repo / "changelog.d" / fragment[0]).write_text(fragment[1] + "\n", encoding="utf-8")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "--allow-empty", "-m", msg)


class BetaTag(Repo):
    def test_first_beta_after_a_release(self):
        self.commit("0.3.0", "fix a thing")
        self.assertEqual(B.next_tag(self.repo)[0], "v0.3.1-beta.1")

    def test_numbers_go_up(self):
        self.commit("0.3.0", "one")
        run(self.repo, "tag", "v0.3.1-beta.1")
        self.commit("0.3.0", "two")
        run(self.repo, "tag", "v0.3.1-beta.2")
        self.commit("0.3.0", "three")
        self.assertEqual(B.next_tag(self.repo)[0], "v0.3.1-beta.3")

    def test_a_tagged_commit_gets_none(self):
        self.assertIsNone(B.next_tag(self.repo)[0], "the release commit already has v0.3.0")
        self.commit("0.3.0", "one")
        run(self.repo, "tag", "v0.3.1-beta.1")
        tag, why = B.next_tag(self.repo)
        self.assertIsNone(tag)
        self.assertIn("already", why)

    def test_a_release_commit_gets_none(self):
        self.commit("0.3.0", "one")
        self.commit("0.4.0", "Release 0.4.0")
        tag, why = B.next_tag(self.repo)
        self.assertIsNone(tag)
        self.assertIn("release", why)

    def test_no_beta_until_the_release_is_published(self):
        """24 Dec 2026: merges after the 0.4.0 release PR made v0.4.1-beta.1 before v0.4.0 existed."""
        self.commit("0.4.0", "Release 0.4.0")
        self.commit("0.4.0", "one more merge")
        tag, why = B.next_tag(self.repo)
        self.assertIsNone(tag)
        self.assertIn("isn't published yet", why)
        run(self.repo, "tag", "v0.4.0", "HEAD")
        self.commit("0.4.0", "after the release")
        self.assertEqual(B.next_tag(self.repo)[0], "v0.4.1-beta.1")

    def test_a_beta_sorts_between_releases(self):
        self.assertTrue(U.newer("0.3.1-beta.1", "0.3.0"))
        self.assertTrue(U.newer("0.3.1-beta.10", "0.3.1-beta.9"))
        self.assertTrue(U.newer("0.3.1", "0.3.1-beta.10"))
        self.assertTrue(U.newer("0.4.0", "0.3.1-beta.10"))

    def test_notes_list_the_waiting_changelog_lines(self):
        self.commit("0.3.0", "fix", fragment=("mixes.fixed.md", "- Mixes close when you click outside."))
        sha = run(self.repo, "rev-parse", "HEAD").strip()
        text = B.notes(self.repo, "v0.3.1-beta.1", sha)
        self.assertIn(sha[:12], text)
        self.assertIn("### Fixed", text)
        self.assertIn("- Mixes close when you click outside.", text)
        self.assertIn("Stable", text)

    def test_notes_say_only_what_the_last_beta_did_not_have(self):
        """22 Dec 2026: every Beta repeated all waiting lines, until GitHub's list was too long for a server to read."""
        self.commit("0.3.0", "one", fragment=("one.fixed.md", "- One old thing."))
        run(self.repo, "tag", "v0.3.1-beta.9")
        self.commit("0.3.0", "two", fragment=("two.fixed.md", "- Two new thing."))
        run(self.repo, "tag", "v0.3.1-beta.10")
        self.commit("0.3.0", "three", fragment=("three.added.md", "- Three newest thing."))
        text = B.notes(self.repo, "v0.3.1-beta.11", "abc")
        self.assertIn("New since 0.3.1-beta.10:", text)
        self.assertIn("Three newest", text)
        self.assertNotIn("One old", text)
        self.assertNotIn("Two new", text)
        self.assertIn("/tree/v0.3.1-beta.11/changelog.d", text)

    def test_notes_have_a_limit(self):
        self.commit("0.3.0", "lots", fragment=("lots.fixed.md", "\n".join("- Line %d %s" % (i, "y" * 90) for i in range(400))))
        text = B.notes(self.repo, "v0.3.1-beta.1", "abc")
        self.assertLess(len(text), B.MAX_NOTES + 400)
        self.assertIn("There is more", text)

    def test_notes_without_lines(self):
        self.commit("0.3.0", "tests only")
        self.assertIn("No changelog lines", B.notes(self.repo, "v0.3.1-beta.1", "abc"))


class InstalledBeta(Repo):
    def test_checkout_on_a_beta_tag_reports_the_beta(self):
        self.commit("0.3.0", "one")
        run(self.repo, "tag", "v0.3.1-beta.1")
        self.assertEqual(U.installed(self.repo), "0.3.1-beta.1")

    def test_untagged_commit_reports_the_package(self):
        self.commit("0.3.0", "one")
        self.assertEqual(U.installed(self.repo), "0.3.0")

    def test_highest_tag_wins_and_junk_is_ignored(self):
        self.commit("0.3.0", "one")
        for t in ("v0.3.1-beta.1", "v0.3.1-beta.2", "my-own-tag"):
            run(self.repo, "tag", t)
        self.assertEqual(U.installed(self.repo), "0.3.1-beta.2")

    def test_no_reinstall_loop(self):
        """The updater asks best_allowed() with installed(): once on beta.2, beta.2 is not offered again."""
        self.commit("0.3.0", "one")
        run(self.repo, "tag", "v0.3.1-beta.2")
        have = U.installed(self.repo)
        st = {"channel": "beta", "releases": [{"version": "0.3.1-beta.2", "tag": "v0.3.1-beta.2", "prerelease": True},
                                              {"version": "0.3.0", "tag": "v0.3.0", "prerelease": False}]}
        self.assertIsNone(U.best_allowed(st, have, "beta"))
        st["releases"].insert(0, {"version": "0.3.1-beta.3", "tag": "v0.3.1-beta.3", "prerelease": True})
        self.assertEqual(U.best_allowed(st, have, "beta")["tag"], "v0.3.1-beta.3")


def rel(tag, pre=False):
    return {"tag_name": tag, "prerelease": pre, "draft": False, "name": tag, "published_at": "2026-12-16T01:00:00Z"}


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.cfg, self.state = d / "config.json", d / "update-check.json"
        self.calls, self.sent = [], []
        self.releases = [rel("v0.3.1-beta.2", True), rel("v0.3.0")]
        self.old = (U.STATE, U.CONFIG, U._fetch, U.installed, U._send, U._targets)
        U.STATE, U.CONFIG = str(self.state), str(self.cfg)
        U._fetch = lambda: self.calls.append(1) or self.releases
        U.installed = lambda: "0.3.1-beta.1"
        U._send = lambda title, text: self.sent.append(title) or 1
        U._targets = lambda: {"ntfy": "https://ntfy.example/x"}

    def tearDown(self):
        U.STATE, U.CONFIG, U._fetch, U.installed, U._send, U._targets = self.old
        self.tmp.cleanup()

    def config(self, **kw):
        self.cfg.write_text(json.dumps({"updates": kw}), encoding="utf-8")

    def test_beta_checks_every_hour_stable_every_week(self):
        self.config(channel="beta")
        U.check(now=1000)
        U.check(now=1000 + U.BETA_S - 1)
        self.assertEqual(len(self.calls), 1)
        U.check(now=1000 + U.BETA_S)
        self.assertEqual(len(self.calls), 2)
        self.config(channel="stable")
        U.check(now=1000 + U.BETA_S + 1)            # a channel change checks at once
        U.check(now=1000 + 3 * U.BETA_S)
        self.assertEqual(len(self.calls), 3)

    def test_a_beta_the_updater_installs_is_not_announced(self):
        self.config(channel="beta", auto=True)
        s = U.check(now=1000)
        self.assertTrue(s["newer"])
        self.assertTrue(s["auto"])
        self.assertEqual(self.sent, [])
        self.assertEqual(U.load().get("notified"), "0.3.1-beta.2", "counted as told, so it is not sent later")

    def test_a_beta_without_auto_is_announced(self):
        self.config(channel="beta")
        s = U.check(now=1000)
        self.assertFalse(s["auto"])
        self.assertEqual(self.sent, ["Sonomill 0.3.1-beta.2 is out"])

    def test_a_major_beta_is_announced_even_with_auto(self):
        self.releases.insert(0, rel("v1.0.0-beta.1", True))
        self.config(channel="beta", auto=True)
        s = U.check(now=1000)
        self.assertFalse(s["auto"], "a new major version is never installed by itself")
        self.assertEqual(self.sent, ["Sonomill 1.0.0-beta.1 is out"])

    def test_stable_releases_are_still_announced_with_auto(self):
        U.installed = lambda: "0.2.0"
        self.config(channel="stable", auto=True, allow_minor=True)
        U.check(now=1000)
        self.assertEqual(self.sent, ["Sonomill 0.3.0 is out"])


class Files(unittest.TestCase):
    def test_popup_skips_a_beta_the_updater_installs(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "updatepopup.js").read_text(encoding="utf-8")
        self.assertIn("if (d.auto && d.latest.prerelease) return;", js)

    def test_workflow_runs_only_after_green_tests_on_main(self):
        wf = (ROOT / ".github" / "workflows" / "beta.yml").read_text(encoding="utf-8")
        self.assertIn("workflows: [Tests]", wf)
        self.assertIn("branches: [main]", wf)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", wf)
        self.assertIn("github.event.workflow_run.event == 'push'", wf)
        self.assertIn("head_repository.full_name == github.repository", wf)
        self.assertIn("--prerelease", wf)
        self.assertIn("permissions:\n  contents: read", wf, "write access only inside the job")
        for line in wf.splitlines():
            if "uses:" in line and "uses: ./" not in line:   # ./ = a workflow of this repository (images.yml)
                self.assertRegex(line, r"@[0-9a-f]{40}", "actions are pinned to a commit")

    def test_several_merges_in_a_row_cannot_cancel_the_newest_beta(self):
        """22 Dec 2026: with one group for all, an older commit's run that came last cancelled the waiting run of the newest."""
        wf = (ROOT / ".github" / "workflows" / "beta.yml").read_text(encoding="utf-8")
        self.assertIn("group: beta-${{ github.event.workflow_run.head_sha }}", wf)
        self.assertIn("cancel-in-progress: false", wf)

    @unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "the job runs on Ubuntu")
    def test_a_github_error_does_not_lose_the_beta(self):
        """22 Dec 2026: one error 500 from GitHub, and six merges had no Beta. The step runs here with a stand-in for gh."""
        wf = (ROOT / ".github" / "workflows" / "beta.yml").read_text(encoding="utf-8")
        step = textwrap.dedent(wf.split("id: publish")[1].split("run: |\n")[1].split("\n  images:")[0])
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            for name, text in (("sleep", "#!/bin/sh\n"), ("gh", """#!/bin/sh
echo "$2" >> "$CALLS"
if [ "$2" = view ]; then [ -e "$CALLS.made" ] && echo false; exit 0; fi
n=$(grep -c create "$CALLS")
[ "$n" = "$LATE" ] && touch "$CALLS.made"
[ "$n" -ge "$GOOD" ]
""")):
                (t / name).write_text(text)
                (t / name).chmod(0o755)
            (t / "step.sh").write_text(step)

            def run(good, late=0):
                calls, out = t / ("calls-%s-%s" % (good, late)), t / ("out-%s-%s" % (good, late))
                out.touch()
                env = dict(os.environ, PATH="%s:%s" % (t, os.environ["PATH"]), TAG="v0.3.1-beta.9", SHA="abc", CALLS=str(calls),
                           GOOD=str(good), LATE=str(late), GITHUB_OUTPUT=str(out))
                r = subprocess.run(["bash", "-e", str(t / "step.sh")], env=env, capture_output=True, text=True, timeout=30)
                return r.returncode, calls.read_text().split().count("create"), out.read_text().strip()
            self.assertEqual(run(1), (0, 1, "tag=v0.3.1-beta.9"))
            self.assertEqual(run(3), (0, 3, "tag=v0.3.1-beta.9"))
            self.assertEqual(run(99, late=2), (0, 2, "tag=v0.3.1-beta.9"))       # an error, but the Beta was made
            self.assertEqual(run(99), (1, 4, ""))

    def test_docs_explain_the_beta_channel(self):
        text = (ROOT / "docs" / "UPDATING.md").read_text(encoding="utf-8")
        self.assertIn("Beta channel", text)
        self.assertIn("beta.yml", (ROOT / "docs" / "RELEASING.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
