"""Roadmap 44b (15 Dec 2026): the two Get started steps that used to need a terminal.

1. "This is me": listeners.py action link_me links the signed-in Navidrome admin to Owner and saves the jobs' login
   (ndlogin.py), the way set-nd-login.py does from a terminal.
2. "First sync": tasks.py action run_now writes digest/job-request.json; the running scheduler starts the library sync.
Plus: a listener-page session picks up the Owner link without signing out and back in.
Nothing here touches the real users.json, navidrome-login.key, digest/ or Navidrome.
"""
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.accounts import login as ndlogin  # noqa: E402
from sonomill.ops import scheduler  # noqa: E402
from sonomill.core import users  # noqa: E402


class Asked(Exception):
    pass


class Ctx:
    def __init__(self, user="boss", proxied=True):
        self.user, self.proxied, self.logs = user, proxied, []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise Asked(sentence)

    def log(self, m):
        self.logs.append(m)


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-me-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)


class KeyFile(Temp):
    def test_saved_privately_with_two_lines(self):
        f = ndlogin.save_key("boss", "s3cret", self.tmp / "navidrome-login.key")
        self.assertEqual(f.read_text(encoding="utf-8"), "boss\ns3cret\n")
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        self.assertEqual(ndlogin.key_user(f), "boss")
        self.assertFalse((self.tmp / "navidrome-login.key.tmp").exists())

    def test_refuses_line_breaks_and_empty(self):
        for u, p in (("bo\nss", "x"), ("boss", "a\nb"), ("", "x"), ("boss", "")):
            with self.assertRaises(ValueError):
                ndlogin.save_key(u, p, self.tmp / "k.key")
        self.assertFalse((self.tmp / "k.key").exists())

    def test_no_key_reads_empty(self):
        self.assertEqual(ndlogin.key_user(self.tmp / "none.key"), "")

    def test_sign_in_reads_navidrome_and_drops_its_tokens(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = json.dumps(
            {"id": "nd1", "username": "boss", "isAdmin": True, "token": "jwt", "subsonicToken": "t"}).encode()
        with mock.patch.object(ndlogin.urllib.request, "urlopen", return_value=resp) as op:
            self.assertEqual(ndlogin.sign_in("http://nd", "boss", "pw"),
                             ("ok", {"id": "nd1", "name": None, "username": "boss", "isAdmin": True}))
        req = op.call_args.args[0]
        self.assertNotIn("pw", req.full_url)                 # the password is in the POST body only
        self.assertEqual(req.get_method(), "POST")

    def test_sign_in_wrong_password_and_down(self):
        bad = ndlogin.urllib.error.HTTPError("http://nd/auth/login", 401, "Unauthorized", {}, None)
        with mock.patch.object(ndlogin.urllib.request, "urlopen", side_effect=bad):
            self.assertEqual(ndlogin.sign_in("http://nd", "boss", "pw"), ("refused", {}))
        with mock.patch.object(ndlogin.urllib.request, "urlopen", side_effect=OSError("down")):
            self.assertEqual(ndlogin.sign_in("http://nd", "boss", "pw"), ("down", {}))

    def test_no_md5_of_the_password(self):
        self.assertNotIn("hashlib", (ROOT / "sonomill" / "accounts" / "login.py").read_text(encoding="utf-8"))   # code scanning: no weak hash of a password


START = {"version": 1, "multiuser": False, "users": [
    {"uid": "u1", "display": "Owner", "role": "owner", "enabled": True, "nd_user_id": "PASTE-YOUR-NAVIDROME-USER-ID",
     "sources": [{"platform": "youtube", "id": "main", "role": "main", "name": "My playlist"}]},
    {"uid": "u2", "display": "Friend", "role": "user", "enabled": False, "nd_user_id": "nd-friend", "delivery": "files",
     "sources": [{"platform": "youtube", "id": "main", "role": "main"}]}]}


class LinkMe(Temp):
    def setUp(self):
        super().setUp()
        import listeners
        self.L = listeners
        self.cfg = self.tmp / "users.json"
        self.key = self.tmp / "navidrome-login.key"
        self.write(START)
        self.sign = mock.Mock(return_value=("ok", {"id": "nd-boss", "username": "boss", "isAdmin": True}))
        for p in (mock.patch.object(users, "CONFIG", self.cfg),
                  mock.patch.object(ndlogin, "KEY_FILE", self.key),
                  mock.patch.object(ndlogin, "sign_in", self.sign)):
            p.start()
            self.addCleanup(p.stop)

    def write(self, cfg):
        self.cfg.write_text(json.dumps(cfg), encoding="utf-8")

    def owner_id(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))["users"][0]["nd_user_id"]

    def act(self, body, ctx=None):
        return self.L.act("link_me", body, ctx or Ctx())

    def test_asks_first_then_links_and_saves(self):
        with self.assertRaises(Asked) as e:
            self.act({"password": "pw"})
        self.assertIn("Make boss the Owner", str(e.exception))
        self.assertFalse(self.key.exists())
        code, d = self.act({"password": "pw", "confirmed": True})
        self.assertEqual(code, 200, d)
        self.assertEqual(self.owner_id(), "nd-boss")
        self.assertEqual(self.key.read_text(encoding="utf-8"), "boss\npw\n")
        self.assertNotIn("pw", json.dumps(d))
        self.assertEqual(users.by_nd_id("nd-boss"), "u1")

    def test_through_the_admin_tab_it_is_always_the_signed_in_account(self):
        code, _ = self.act({"username": "someone-else", "password": "pw", "confirmed": True}, Ctx(user="boss"))
        self.assertEqual(code, 200)
        self.sign.assert_called_with(mock.ANY, "boss", "pw")
        self.assertEqual(ndlogin.key_user(self.key), "boss")

    def test_on_the_server_pc_the_name_is_typed(self):
        code, _ = self.act({"username": "boss", "password": "pw", "confirmed": True}, Ctx(user="owner", proxied=False))
        self.assertEqual(code, 200)
        self.assertEqual(self.act({"password": "pw", "confirmed": True}, Ctx(user="owner", proxied=False))[0], 400)

    def test_wrong_password_saves_nothing(self):
        self.sign.return_value = ("refused", {})
        code, d = self.act({"password": "nope", "confirmed": True})
        self.assertEqual(code, 400)
        self.assertIn("refused", d["error"])
        self.assertFalse(self.key.exists())
        self.assertEqual(self.owner_id(), "PASTE-YOUR-NAVIDROME-USER-ID")

    def test_navidrome_down_saves_nothing(self):
        self.sign.return_value = ("down", {})
        code, d = self.act({"password": "pw", "confirmed": True})
        self.assertEqual(code, 400)
        self.assertIn("couldn't reach Navidrome", d["error"])
        self.assertFalse(self.key.exists())

    def test_not_an_admin(self):
        self.sign.return_value = ("ok", {"id": "nd-boss", "isAdmin": False})
        self.assertEqual(self.act({"password": "pw", "confirmed": True})[0], 400)
        self.assertFalse(self.key.exists())

    def test_no_password(self):
        self.assertEqual(self.act({"confirmed": True})[0], 400)
        self.sign.assert_not_called()

    def test_owner_linked_to_someone_else_is_never_taken_over(self):
        cfg = json.loads(json.dumps(START))
        cfg["users"][0]["nd_user_id"] = "nd-first-admin"
        self.write(cfg)
        self.key.write_text("first\nold\n", encoding="utf-8")
        code, d = self.act({"password": "pw", "confirmed": True})
        self.assertEqual(code, 400)
        self.assertIn("already linked", d["error"])
        self.assertEqual(self.owner_id(), "nd-first-admin")
        self.assertEqual(self.key.read_text(encoding="utf-8"), "first\nold\n")

    def test_same_owner_again_only_renews_the_jobs_login(self):
        cfg = json.loads(json.dumps(START))
        cfg["users"][0]["nd_user_id"] = "nd-boss"
        self.write(cfg)
        before = self.cfg.read_text(encoding="utf-8")
        code, _ = self.act({"password": "new-pw", "confirmed": True})
        self.assertEqual(code, 200)
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), before)
        self.assertEqual(self.key.read_text(encoding="utf-8"), "boss\nnew-pw\n")

    def test_a_listeners_account_cannot_become_owner(self):
        self.sign.return_value = ("ok", {"id": "nd-friend", "isAdmin": True})
        self.assertEqual(self.act({"password": "pw", "confirmed": True})[0], 400)
        self.assertEqual(self.owner_id(), "PASTE-YOUR-NAVIDROME-USER-ID")

    def test_password_never_logged(self):
        ctx = Ctx()
        self.act({"password": "pw-secret", "confirmed": True}, ctx)
        self.assertTrue(ctx.logs)
        self.assertNotIn("pw-secret", "\n".join(ctx.logs))


class RunRequest(Temp):
    def test_round_trip(self):
        f = self.tmp / "job-request.json"
        scheduler.request_run("library-sync", f)
        self.assertEqual(scheduler.take_requests(f), ["library-sync"])
        self.assertFalse(f.exists())
        self.assertEqual(scheduler.take_requests(f), [])

    def test_two_jobs_asked_for_in_one_minute(self):
        f = self.tmp / "job-request.json"
        for name in ("backup", "library-sync", "backup"):
            scheduler.request_run(name, f)
        self.assertEqual(scheduler.take_requests(f), ["library-sync", "backup"])
        f.write_text(json.dumps({"job": "backup"}), encoding="utf-8")       # written by the version before
        self.assertEqual(scheduler.take_requests(f), ["backup"])

    def test_only_allowed_jobs(self):
        with self.assertRaises(ValueError):
            scheduler.request_run("nightly", self.tmp / "r.json")                # 21 Dec 2026: the backup may start now
        f = self.tmp / "r.json"
        f.write_text(json.dumps({"job": "nightly"}), encoding="utf-8")      # written by hand: still refused, and removed
        self.assertEqual(scheduler.take_requests(f), [])
        self.assertFalse(f.exists())
        f.write_text("not json", encoding="utf-8")
        self.assertEqual(scheduler.take_requests(f), [])
        self.assertFalse(f.exists())

    def test_running_scheduler_starts_the_sync_now(self):
        f = self.tmp / "job-request.json"
        job = mock.Mock(next_run_time=None)
        s = scheduler.Scheduler.__new__(scheduler.Scheduler)
        s.timed, s.jobs = True, {"library-sync": {"name": "library-sync", "enabled": True}}
        s.sched = mock.Mock()
        s.sched.get_job.return_value = job
        with mock.patch.object(scheduler, "REQUEST_FILE", f), mock.patch.object(scheduler, "STATUS_FILE", self.tmp / "st.json"):
            self.assertEqual(s._run_requested(), [])         # nothing asked
            scheduler.request_run("library-sync")
            self.assertEqual(s._run_requested(), [True])
            job.modify.assert_called_once()
            self.assertIn("next_run_time", job.modify.call_args.kwargs)
            s.jobs["library-sync"]["enabled"] = False
            scheduler.request_run("library-sync")
            self.assertEqual(s._run_requested(), [False])
            self.assertEqual(job.modify.call_count, 1)


class RunNowAction(Temp):
    def setUp(self):
        super().setUp()
        import tasks
        self.T = tasks
        self.req = self.tmp / "job-request.json"
        self.status = {"jobs": {"_scheduler": {"heartbeat": datetime.now().replace(microsecond=0).isoformat()}}}
        for p in (mock.patch.object(scheduler, "REQUEST_FILE", self.req),
                  mock.patch.object(scheduler, "read_status", lambda: self.status),
                  mock.patch.object(tasks, "_kind", lambda: "builtin")):
            p.start()
            self.addCleanup(p.stop)

    def test_writes_the_request(self):
        code, d = self.T.act("run_now", {"job": "library-sync"}, Ctx())
        self.assertEqual(code, 200, d)
        self.assertEqual(scheduler.take_requests(self.req), ["library-sync"])

    def test_scheduler_down(self):
        self.status["jobs"]["_scheduler"]["heartbeat"] = (datetime.now() - timedelta(minutes=10)).isoformat()
        code, d = self.T.act("run_now", {}, Ctx())
        self.assertEqual(code, 409)
        self.assertIn("docker compose up -d scheduler", d["error"])
        self.assertFalse(self.req.exists())

    def test_other_jobs_and_windows(self):
        self.assertEqual(self.T.act("run_now", {"job": "nightly"}, Ctx())[0], 400)
        self.assertEqual(self.T.act("explode", {}, Ctx())[0], 400)
        with mock.patch.object(self.T, "_kind", lambda: "windows"):
            self.assertEqual(self.T.act("run_now", {}, Ctx())[0], 400)
        self.assertFalse(self.req.exists())


class SessionPicksUpTheLink(unittest.TestCase):
    def test_uid_filled_on_the_next_request(self):
        from sonoweb import server as W
        s = {"user": {"id": "nd-boss", "username": "boss", "uid": None}}
        fake = mock.Mock(_sid=lambda: "sid")
        with mock.patch.object(W, "get_session", return_value=s), mock.patch.object(W, "uid_for", return_value="u1"):
            W.Handler._session(fake, listener=True)
        self.assertEqual(s["user"]["uid"], "u1")

    def test_still_refused_when_not_linked(self):
        from sonoweb import server as W
        s = {"user": {"id": "nd-x", "username": "x", "uid": None}}
        fake = mock.Mock(_sid=lambda: "sid")
        with mock.patch.object(W, "get_session", return_value=s), mock.patch.object(W, "uid_for", return_value=None):
            with self.assertRaises(W.ApiError):
                W.Handler._session(fake, listener=True)


if __name__ == "__main__":
    unittest.main()
