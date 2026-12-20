"""15 Dec 2026 (roadmap 37b): the Worker says which files it runs, and the dashboard says whether that matches the server.

The agent's /status carries {"agent": {"code", "version"}}; worker_version.py works out the same fingerprint from the
server's worker/ folder, keeps the last answer and compares. A Worker installed before this sends nothing and reads as
"Update recommended", never as an error."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

from sonomill.worker import version as W  # noqa: E402

_spec = importlib.util.spec_from_file_location("worker_agent_version_test", ROOT / "worker" / "worker-agent.py")
A = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(A)

NODE = shutil.which("node")
PAGE = ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "workersettings.js"
EXP = {"code": "abc123abc123", "version": "0.3.1"}


class FingerprintTest(unittest.TestCase):
    def test_agent_and_server_agree(self):
        self.assertEqual(A._fingerprint(ROOT / "worker"), W.fingerprint(ROOT / "worker"))
        self.assertEqual(A.AGENT_FILES, W.FILES)

    def test_line_endings_dont_matter_and_content_does(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            Path(a, "worker-agent.py").write_bytes(b"x = 1\nprint(x)\n")
            Path(b, "worker-agent.py").write_bytes(b"x = 1\r\nprint(x)\r\n")
            self.assertEqual(W.fingerprint(a), W.fingerprint(b))
            Path(b, "worker-agent.py").write_bytes(b"x = 2\n")
            self.assertNotEqual(W.fingerprint(a), W.fingerprint(b))

    def test_no_files_no_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(W.fingerprint(d))

    def test_status_reports_who_it_is(self):
        A._identity_cache.clear()
        ident = A._identity({"version": "0.3.0"})
        self.assertEqual(ident, {"code": W.fingerprint(ROOT / "worker"), "version": "0.3.0"})

    def test_installer_writes_the_version(self):
        ps = (ROOT / "worker" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("$config.version", ps)
        self.assertIn("sonomill\\__init__.py", ps)
        self.assertLess(ps.index("$config.version"), ps.index("$config | ConvertTo-Json"))


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "digest" / "worker-seen.json"

    def test_new_worker(self):
        W.record({"ok": True, "agent": {"code": "abc", "version": "0.3.1"}}, now=100, path=self.path)
        self.assertEqual(W.load(self.path), {"code": "abc", "version": "0.3.1", "seen_at": 100})

    def test_old_worker_is_recorded_as_seen_without_a_code(self):
        W.record({"ok": True, "cpu_pct": 3}, now=100, path=self.path)
        self.assertEqual(W.load(self.path), {"code": None, "version": None, "seen_at": 100})

    def test_same_answer_is_not_rewritten_every_time(self):
        W.record({"agent": {"code": "abc"}}, now=100, path=self.path)
        W.record({"agent": {"code": "abc"}}, now=200, path=self.path)
        self.assertEqual(W.load(self.path)["seen_at"], 100)
        W.record({"agent": {"code": "abc"}}, now=100 + W.REWRITE_S, path=self.path)
        self.assertEqual(W.load(self.path)["seen_at"], 100 + W.REWRITE_S)
        W.record({"agent": {"code": "new"}}, now=100 + W.REWRITE_S + 1, path=self.path)
        self.assertEqual(W.load(self.path)["code"], "new")

    def test_odd_answers_never_raise(self):
        for bad in (None, [], {"agent": "x"}, {"agent": {"code": 5, "version": ["x"]}}):
            W.record(bad, path=self.path)
        self.assertEqual(W.load(self.path)["code"], None)


class CompareTest(unittest.TestCase):
    def test_match_is_up_to_date(self):
        r = W.compare({"code": "abc123abc123", "version": "0.3.1", "seen_at": 5}, EXP)
        self.assertEqual((r["state"], r["label"]), ("current", "Up to date"))
        self.assertIn("Sonomill 0.3.1", r["text"])

    def test_matching_files_show_the_servers_beta_version(self):
        # 16 Dec 2026: a Beta is only a tag, so a Worker installed from a main download says 0.3.0 while its files are
        # the server's 0.3.1-beta.13 files. Same files means the server's version is the true one.
        r = W.compare({"code": "abc123abc123", "version": "0.3.0", "seen_at": 5},
                      {"code": "abc123abc123", "version": "0.3.1-beta.13"})
        self.assertEqual(r["state"], "current")
        self.assertEqual(r["version"], "0.3.1-beta.13")
        self.assertIn("Sonomill 0.3.1-beta.13", r["text"])
        self.assertNotIn("0.3.0", r["text"])

    def test_old_worker_is_update_recommended_not_an_error(self):
        r = W.compare({"code": None, "version": None, "seen_at": 5}, EXP)
        self.assertEqual((r["state"], r["label"]), ("update", "Update recommended"))
        self.assertIn("still works", r["text"])
        self.assertIn("install.ps1", r["text"])

    def test_different_files(self):
        r = W.compare({"code": "zzz", "version": "0.3.0", "seen_at": 5}, EXP)
        self.assertEqual(r["state"], "update")
        self.assertIn("installed from Sonomill 0.3.0; the server runs 0.3.1", r["text"])

    def test_not_seen_yet(self):
        self.assertEqual(W.compare({}, EXP)["state"], "unknown")

    def test_server_without_a_worker_folder(self):
        self.assertEqual(W.compare({"code": "x", "seen_at": 1}, {"code": None, "version": "0.3.1"})["state"], "unknown")

    def test_expected_reads_this_checkout(self):
        e = W.expected(ROOT)
        self.assertEqual(e["code"], W.fingerprint(ROOT / "worker"))
        self.assertTrue(e["version"])


class PanelTest(unittest.TestCase):
    def test_worker_panel_carries_the_files_state(self):
        spec = importlib.util.spec_from_file_location("panel_worker_version_test", ROOT / "dashboard" / "panels" / "worker.py")
        P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(P)
        with mock.patch.object(W, "compare", return_value={"state": "update", "label": "Update recommended", "text": "t"}), \
                mock.patch.object(P, "_view", return_value={"switch": True, "free": True, "reasons": [], "age": 1}):
            d = P.get()["data"]
        self.assertEqual(d["files"]["label"], "Update recommended")

    def test_laptop_panel_records_and_shows_it(self):
        spec = importlib.util.spec_from_file_location("panel_laptop_version_test", ROOT / "dashboard" / "panels" / "laptop.py")
        P = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(P)
        with mock.patch.object(W, "record") as rec:
            P._note_version({"agent": {"code": "a"}})
        rec.assert_called_once_with({"agent": {"code": "a"}})
        with mock.patch.object(W, "compare", return_value={"state": "current", "label": "Up to date", "version": "0.3.1", "text": ""}):
            self.assertEqual(P._version_stat(), {"label": "Worker files", "value": "Up to date", "sub": "Sonomill 0.3.1"})

    def test_worker_check_records_too(self):
        src = (ROOT / "sonomill" / "worker" / "llm.py").read_text(encoding="utf-8")
        self.assertIn("worker_version.record(st)", src)


FAKE = r"""
const el = () => ({ style: {}, dataset: {}, classList: { add(){}, remove(){}, toggle(){} }, addEventListener(){}, appendChild(){},
  setAttribute(){}, querySelector(){ return null; }, querySelectorAll(){ return []; } });
globalThis.document = { body: el(), documentElement: el(), createElement: el, getElementById(){ return null; },
  querySelector(){ return null; }, addEventListener(){} };
globalThis.window = globalThis; globalThis.addEventListener = () => {};
globalThis.localStorage = { getItem(){ return null; }, setItem(){}, removeItem(){} };
globalThis.location = { hash: '', pathname: '/', search: '' }; globalThis.history = { replaceState(){}, pushState(){} };
const m = await import(process.env.PAGE);
console.log(JSON.stringify({
  old: m.filesHtml({ state: 'update', label: 'Update recommended', text: 'It still works. <run>', seen_at: 1 }),
  ok: m.filesHtml({ state: 'current', label: 'Up to date', text: 'same', seen_at: 1 }),
  none: m.filesHtml({ state: 'unknown', label: 'Not checked yet', text: 'x', seen_at: null }),
  missing: m.filesHtml(null),
}));
"""


@unittest.skipUnless(NODE, "node is not installed")
class PageTest(unittest.TestCase):
    def test_files_line(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "t.mjs"
            f.write_text(FAKE, encoding="utf-8")
            r = subprocess.run([NODE, str(f)], capture_output=True, text=True, env=dict(os.environ, PAGE=PAGE.as_uri()), timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertIn("Worker files: Update recommended", out["old"])
        self.assertNotIn("pill warn", out["old"])
        self.assertNotIn("pill bad", out["old"])
        self.assertIn("&lt;run&gt;", out["old"])
        self.assertIn('data-s="ok"', out["ok"])
        self.assertEqual(out["none"], "")
        self.assertEqual(out["missing"], "")


if __name__ == "__main__":
    unittest.main()
