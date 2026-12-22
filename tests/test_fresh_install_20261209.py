"""Fresh-install run for launch prep G3a (9 Dec 2026): wording a brand-new install shows on its first day."""
import importlib.util, io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for p in (ROOT / "dashboard",):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import feedhealth  # noqa: E402

_spec = importlib.util.spec_from_file_location("set_nd_login", ROOT / "sonomill" / "accounts" / "set_login.py")
NDL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(NDL)


class FirstDayFeedWording(unittest.TestCase):
    """A new install has no browser listens or song starts yet: say so, not "last ... never ago"."""

    def test_no_listens_yet_reads_plainly(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(feedhealth, "DIGEST", Path(d)), \
                mock.patch.object(feedhealth, "_http_ok", return_value=True), \
                mock.patch.object(feedhealth, "_proc_running", return_value=True):
            rows = {r["key"]: r["text"] for r in feedhealth.check()}
        self.assertNotIn("never ago", rows["feed:receiver"])
        self.assertNotIn("never ago", rows["feed:poller"])
        self.assertIn("no browser listen yet", rows["feed:receiver"])
        self.assertIn("no song start seen yet", rows["feed:poller"])

    def test_with_a_listen_it_still_says_how_long_ago(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(feedhealth, "DIGEST", Path(d)), \
                mock.patch.object(feedhealth, "_http_ok", return_value=True), \
                mock.patch.object(feedhealth, "_last_t", return_value=__import__("time").time() - 1800):
            rows = {r["key"]: r["text"] for r in feedhealth.check()}
        self.assertIn("last browser listen 30 min ago", rows["feed:receiver"])


class SetNdLoginSaysWhatItDid(unittest.TestCase):
    """set-nd-login.py fills the owner's id into users.json itself; the message must not read as a to-do."""

    def test_message_reports_the_save(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "users.json"
            f.write_text(json.dumps({"users": [{"uid": "u1", "nd_user_id": "PASTE-YOUR-ID"}]}), encoding="utf-8")
            resp = mock.MagicMock()
            resp.__enter__.return_value.read.return_value = json.dumps({"id": "abc123"}).encode()
            out = io.StringIO()
            with mock.patch.object(NDL.sonopaths, "NAV", Path(d)), \
                    mock.patch.object(NDL.urllib.request, "urlopen", return_value=resp), redirect_stdout(out):
                NDL.fill_owner_id("http://127.0.0.1:4533", "owner", "pw")
            self.assertEqual(json.loads(f.read_text(encoding="utf-8"))["users"][0]["nd_user_id"], "abc123")
            self.assertNotIn("Put it into", out.getvalue())
            self.assertIn("Saved it in users.json", out.getvalue())


if __name__ == "__main__":
    unittest.main()
