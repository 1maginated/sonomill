"""Release checks (8 Dec 2026): .github/scripts/release_notes.py, which the Release workflow runs before it tags.

Covered: a ready version prints its CHANGELOG section (and stops at the next one); a wrong format, a version that does not
match sonomill/__init__.py, a missing or undated section, and an empty section all refuse; the real CHANGELOG.md keeps an
Unreleased section; the workflow runs only by hand and passes the version through an env var, not into the script text.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_notes", REPO / ".github" / "scripts" / "release_notes.py")
RN = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RN)

CHANGELOG = """# Changelog

## [Unreleased]

### Added
- Something new.

## [0.2.0] - 2027-01-10

### Fixed
- A thing.

## [0.1.0] - 2026-12-20

### Added
- First release.

[0.1.0]: https://github.com/1maginated/sonomill/releases/tag/v0.1.0
"""


class ReleaseNotesTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="sono-rel-"))
        (self.repo / "sonomill").mkdir()
        self.set_version("0.2.0")
        (self.repo / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def set_version(self, v):
        (self.repo / "sonomill" / "__init__.py").write_text('"""x"""\n__version__ = "%s"\n' % v, encoding="utf-8")

    def test_ready_version_gives_its_section_only(self):
        notes, err = RN.check("0.2.0", self.repo)
        self.assertIsNone(err)
        self.assertEqual(notes, "### Fixed\n- A thing.")

    def test_leading_v_is_accepted(self):
        for typed in ("v0.2.0", "V0.2.0", " 0.2.0 "):
            notes, err = RN.check(typed, self.repo)
            self.assertIsNone(err, typed)
            self.assertEqual(RN.number(typed), "0.2.0")
        self.assertIn("not a version", RN.check("vv0.2.0", self.repo)[1])

    def test_a_wrong_number_names_the_right_one(self):
        self.assertIn("is 0.2.0", RN.check("2.0", self.repo)[1])

    def run_script(self, *args):
        """The script as the workflow runs it, with a summary file. Returns (exit code, stdout, summary text)."""
        script = self.repo / ".github" / "scripts" / "release_notes.py"
        script.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / ".github" / "scripts" / "release_notes.py", script)
        page = self.repo / "summary.md"
        r = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, encoding="utf-8",
                           env=dict(os.environ, GITHUB_STEP_SUMMARY=str(page)))
        return r.returncode, r.stdout, page.read_text(encoding="utf-8") if page.exists() else ""

    def test_number_prints_the_number_without_the_v(self):
        self.assertEqual(self.run_script("--number", "v0.2.0"), (0, "0.2.0\n", ""))

    def test_a_refusal_shows_its_reason_in_the_run_summary(self):
        code, out, page = self.run_script("--number", "2.0")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("'2.0' is not a version like 1.2.3", page)
        self.assertIn("Nothing was published", page)

    def test_last_section_drops_link_references(self):
        self.set_version("0.1.0")
        notes, err = RN.check("0.1.0", self.repo)
        self.assertIsNone(err)
        self.assertEqual(notes, "### Added\n- First release.")

    def test_repo_links_point_at_the_tag(self):
        # On the Release page a relative link resolves under /releases/tag/, so it must become a link to the tagged file.
        text = "See [INSTALL.md](INSTALL.md), [keys](docs/KEYS.md#top), [site](https://x.org/a), [up](#fixed)."
        out = RN.absolute_links(text, "0.2.0")
        base = "https://github.com/1maginated/sonomill/blob/v0.2.0/"
        self.assertEqual(out, "See [INSTALL.md](%sINSTALL.md), [keys](%sdocs/KEYS.md#top), [site](https://x.org/a), "
                              "[up](#fixed)." % (base, base))

    def test_refuses_bad_format(self):
        for bad in ("0.2", "0.2.0.1", "latest", "0.2.0-rc.1", "0.2.0; rm -rf /"):
            notes, err = RN.check(bad, self.repo)
            self.assertIsNone(notes, bad)
            self.assertIn("not a version", err)

    def test_refuses_version_not_in_package(self):
        notes, err = RN.check("0.1.0", self.repo)
        self.assertIsNone(notes)
        self.assertIn("bump __version__", err)

    def test_refuses_missing_or_undated_section(self):
        self.set_version("0.3.0")
        self.assertIn("no '## [0.3.0]", RN.check("0.3.0", self.repo)[1])
        (self.repo / "CHANGELOG.md").write_text("## [0.3.0]\n- x\n", encoding="utf-8")
        self.assertIsNotNone(RN.check("0.3.0", self.repo)[1])

    def test_refuses_empty_section(self):
        (self.repo / "CHANGELOG.md").write_text("## [0.2.0] - 2027-01-10\n\n## [0.1.0] - 2026-12-20\n- x\n",
                                                encoding="utf-8")
        self.assertIsNotNone(RN.check("0.2.0", self.repo)[1])


class RepoFilesTest(unittest.TestCase):
    def test_changelog_has_unreleased(self):
        text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## [Unreleased]", text)

    def test_package_version_is_semver(self):
        self.assertRegex(RN.package_version(REPO), RN.SEMVER.pattern)

    def test_workflows_use_node24_actions(self):
        # checkout@v4 and setup-python@v5 run on Node 20, which GitHub deprecated (warnings on every run).
        for wf in (REPO / ".github" / "workflows").glob("*.yml"):
            text = wf.read_text(encoding="utf-8")
            for old in ("actions/checkout@v4", "actions/setup-python@v5", "actions/configure-pages@v5",
                        "actions/deploy-pages@v4", "actions/upload-pages-artifact@v3"):
                self.assertNotIn(old, text, wf.name)

    def test_workflow_is_manual_and_uses_env_for_input(self):
        wf = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", wf)
        self.assertNotIn("push:", wf)
        self.assertIn("release_notes.py", wf)
        # The typed version must reach the shell only through an env var (no script injection), and only the check job
        # reads it: the tag, the notes and the image use the number that job checked, so a typed v can't be doubled.
        uses = [line.strip() for line in wf.splitlines() if "inputs.version" in line]
        self.assertEqual(uses, ["TYPED: ${{ inputs.version }}"])
        for line in wf.splitlines():
            if "outputs.version }}" in line:
                self.assertRegex(line.strip(), r"^(version: \$\{\{ steps\.ready\.outputs\.version \}\}|"
                                               r"VERSION: \$\{\{ needs\.check\.outputs\.version \}\}|"
                                               r"tag: v\$\{\{ needs\.check\.outputs\.version \}\})$")
        tests = (REPO / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_call:", tests)


if __name__ == "__main__":
    unittest.main()
