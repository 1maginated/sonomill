"""Docker images on GHCR (16 Dec 2026): which image tags a release gets, and the workflow that pushes them.

The workflow itself only runs on GitHub, so these check its file: it is called after a release and after each Beta,
writes packages only inside the job, pins its actions, labels the image with its source repository, and runs no tag it
hasn't checked through image_tags.py."""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows"
_spec = importlib.util.spec_from_file_location("image_tags", ROOT / ".github" / "scripts" / "image_tags.py")
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)

TAGS = ["v0.2.0", "v0.3.0", "v0.3.1-beta.1", "v0.3.1-beta.12", "v0.3.1-beta.2", "not-a-version", "v0.1.0"]


class ImageTags(unittest.TestCase):
    def test_a_new_stable_release_is_latest_and_beta(self):
        self.assertEqual(T.image_tags("v0.3.1", TAGS + ["v0.3.1"]), ["0.3.1", "latest", "beta"])

    def test_a_new_beta_moves_only_beta(self):
        self.assertEqual(T.image_tags("v0.3.1-beta.13", TAGS), ["0.3.1-beta.13", "beta"])

    def test_the_newest_stable_release_is_latest_but_not_beta_when_a_beta_is_newer(self):
        # v0.3.0 was released before this workflow: building it by hand gives it :0.3.0 and :latest, while :beta stays on
        # the newer Beta, like a Beta server that installs 0.3.1-beta.12 over 0.3.0.
        self.assertEqual(T.image_tags("v0.3.0", TAGS), ["0.3.0", "latest"])

    def test_rebuilding_an_old_release_moves_nothing(self):
        self.assertEqual(T.image_tags("v0.2.0", TAGS), ["0.2.0"])
        self.assertEqual(T.image_tags("v0.3.1-beta.2", TAGS), ["0.3.1-beta.2"])

    def test_beta_twelve_sorts_after_beta_two(self):
        self.assertEqual(T.image_tags("v0.3.1-beta.12", TAGS), ["0.3.1-beta.12", "beta"])

    def test_a_first_ever_release(self):
        self.assertEqual(T.image_tags("v1.0.0", []), ["1.0.0", "latest", "beta"])

    def test_anything_else_is_refused(self):
        for bad in ("0.3.1", "v0.3", "v0.3.1-rc.1", "v0.3.1; rm -rf /", "v0.3.1\nlatest", "", None, "latest"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                T.image_tags(bad, TAGS)

    def test_the_script_exits_2_for_a_bad_tag(self):
        self.assertEqual(T.main(["v0.3.1$(id)", "--repo", str(ROOT)]), 2)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.wf = (WF / "images.yml").read_text(encoding="utf-8")

    def test_called_after_releases_and_betas_and_by_hand(self):
        self.assertIn("workflow_call:", self.wf)
        self.assertIn("workflow_dispatch:", self.wf)
        rel = (WF / "release.yml").read_text(encoding="utf-8")
        self.assertIn("uses: ./.github/workflows/images.yml", rel)
        self.assertIn("needs: [check, release]", rel)
        self.assertIn("tag: v${{ needs.check.outputs.version }}", rel)
        beta = (WF / "beta.yml").read_text(encoding="utf-8")
        self.assertIn("uses: ./.github/workflows/images.yml", beta)
        self.assertIn("if: needs.beta.outputs.tag != ''", beta)
        self.assertIn("tag: ${{ steps.publish.outputs.tag }}", beta)
        self.assertIn('echo "tag=$TAG" >> "$GITHUB_OUTPUT"', beta)

    def test_built_on_intel_and_on_arm_and_the_tags_move_only_when_both_are_there(self):
        self.assertIn("{arch: amd64, os: ubuntu-latest}", self.wf)
        self.assertIn("{arch: arm64, os: ubuntu-24.04-arm}", self.wf)
        build, tags = self.wf.split("\n  tags:\n")
        self.assertIn('docker push "$image:${TAG#v}-$ARCH"', build)
        self.assertNotIn("image_tags.py \"$TAG\"", build)          # latest and beta are not touched here
        self.assertTrue(tags.startswith("    needs: image\n"))
        self.assertIn('-t "$image:$t" "$image:${TAG#v}-amd64" "$image:${TAG#v}-arm64"', tags)

    def test_the_build_refuses_anything_but_a_release_tag(self):
        pattern = re.search(r'\[\[ "\$TAG" =~ (\S+) \]\]', self.wf).group(1)
        for good in ("v0.3.1", "v0.3.1-beta.13"):
            self.assertRegex(good, pattern)
        for bad in ("0.3.1", "v0.3", "v0.3.1-rc.1", "v0.3.1; rm -rf /", "latest"):
            self.assertNotRegex(bad, pattern)

    def test_package_write_only_inside_the_job(self):
        self.assertIn("permissions:\n  contents: read\n", self.wf)
        self.assertIn("    permissions:\n      contents: read\n      packages: write\n", self.wf)
        for name in ("release.yml", "beta.yml"):
            text = (WF / name).read_text(encoding="utf-8")
            self.assertIn("permissions:\n  contents: read\n", text, name)
            self.assertEqual(text.count("packages: write"), 1, name)

    def test_signs_in_with_the_workflow_token_from_stdin(self):
        self.assertIn('echo "$GH_TOKEN" | docker login ghcr.io -u "$ACTOR" --password-stdin', self.wf)
        self.assertIn("GH_TOKEN: ${{ github.token }}", self.wf)
        self.assertNotIn("secrets.", self.wf)

    def test_image_links_to_the_repository(self):
        self.assertIn('--label "org.opencontainers.image.source=https://github.com/$REPO"', self.wf)
        self.assertIn('image="ghcr.io/${REPO,,}"', self.wf)

    def test_input_reaches_shell_only_through_env_and_the_checked_tag_list(self):
        for line in self.wf.splitlines():
            if "${{ inputs.tag }}" in line:
                self.assertRegex(line.strip(), r"^(TAG: |ref: refs/tags/|group: images-)", line)
        run_blocks = re.findall(r"run: \|\n((?:          .*\n)+)", self.wf)
        self.assertTrue(run_blocks)
        for block in run_blocks:
            self.assertNotIn("${{", block)
        self.assertIn('python .github/scripts/image_tags.py "$TAG"', self.wf)

    def test_actions_are_pinned(self):
        for line in self.wf.splitlines():
            if line.strip().startswith("- uses:"):
                self.assertRegex(line, r"@[0-9a-f]{40}")


class Docs(unittest.TestCase):
    def test_install_and_update_docs_say_how_to_pull(self):
        self.assertIn("SONO_IMAGE=ghcr.io/1maginated/sonomill:latest", (ROOT / "INSTALL.md").read_text(encoding="utf-8"))
        self.assertIn("docker compose pull", (ROOT / "docs" / "UPDATING.md").read_text(encoding="utf-8"))
        self.assertIn("# SONO_IMAGE=ghcr.io/1maginated/sonomill:latest", (ROOT / ".env.example").read_text(encoding="utf-8"))
        self.assertIn("${SONO_IMAGE:-sonomill:local}", (ROOT / "docker-compose.yml").read_text(encoding="utf-8"))

    def test_releasing_names_the_one_manual_step(self):
        text = (ROOT / "docs" / "RELEASING.md").read_text(encoding="utf-8")
        self.assertIn("## Docker images", text)
        self.assertIn("Change visibility", text)


if __name__ == "__main__":
    unittest.main()
