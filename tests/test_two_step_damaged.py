r"""Two-step sign-in when its own files can't be read (31 Dec 2026, a bug search with Codex): sonoweb/twostep.py read a damaged or
locked two-step.secrets.json as "nobody has it on", so the password alone signed in, and the next write dropped everybody
else's entry; a key file that couldn't be read was replaced by a new one, which made every sealed key useless.
    python -m unittest tests.test_two_step_damaged -v
"""
import contextlib
import io
import os
import time
import unittest
from pathlib import Path
from unittest import mock

from sonoweb import places, twostep
from tests import test_sonoweb as TS
from tests.test_two_step import Home

DAMAGE = {"cut short": b'{"v": 1, "users": {"nd-user": {"user', "empty": b"", "zeros": b"\0" * 64, "not text": b"\xff\xfe\xfa",
          "a list": b"[]", "no users": b"{}", "users is a list": b'{"users": []}', "an entry is text": b'{"users": {"nd-user": "on"}}'}


def turn_on(uid="nd-user", name="lis"):
    key, now = twostep.new_secret(), time.time()
    return key, twostep.enable(uid, name, key, twostep.code_at(key, int(now) // 30), now)


def next_code(key):
    return twostep.code_at(key, int(time.time()) // 30 + 1)


@contextlib.contextmanager
def refused(path):
    """The system refuses this one file (rights, or another program holding it), as PermissionError."""
    real = open

    def fake(p, *a, **k):
        if not isinstance(p, int) and Path(p) == path:
            raise PermissionError(13, "Permission denied", str(p))
        return real(p, *a, **k)
    with mock.patch("sonomill.core.durable.open", fake, create=True), mock.patch("sonomill.core.durable.time.sleep"):
        yield


class Files(Home, unittest.TestCase):
    def test_no_file_means_nobody_turned_it_on(self):
        self.assertFalse(twostep.is_on("nd-user"))
        self.assertFalse(twostep.status("nd-user")["on"])
        self.assertEqual(twostep.who(), [])
        self.assertFalse(twostep.disable("nd-user"))
        self.assertFalse(twostep.key_path().exists())
        turn_on()                                                     # and the first one makes the key
        self.assertTrue(twostep.is_on("nd-user"))

    def test_a_damaged_file_is_never_off_and_never_written_over(self):
        turn_on()
        for name, raw in DAMAGE.items():
            with self.subTest(name):
                twostep.store_path().write_bytes(raw)
                for call in (lambda: twostep.is_on("nd-user"), lambda: twostep.status("nd-user"), twostep.who, lambda: turn_on("u2", "sam"),
                             lambda: twostep.check("nd-user", "123456"), lambda: twostep.disable("nd-user"), lambda: twostep.new_recovery_codes("nd-user")):
                    with self.assertRaises(twostep.Unreadable) as c:
                        call()
                    self.assertEqual(c.exception.why, twostep.DAMAGED)
                    self.assertFalse(c.exception.about_key)
                    self.assertIn("two-step.secrets.json", str(c.exception))
                    self.assertIn("backup", str(c.exception))
                self.assertEqual(twostep.store_path().read_bytes(), raw)

    def test_a_refused_file_is_never_off_and_never_written_over(self):
        turn_on()
        raw = twostep.store_path().read_bytes()
        with refused(twostep.store_path()):
            for call in (lambda: twostep.is_on("nd-user"), lambda: turn_on("u2", "sam")):
                with self.assertRaises(twostep.Unreadable) as c:
                    call()
                self.assertEqual(c.exception.why, twostep.REFUSED)
        self.assertEqual(twostep.store_path().read_bytes(), raw)
        self.assertTrue(twostep.is_on("nd-user"))                      # and it is all back once the file is

    def test_a_key_that_cannot_be_read_is_not_replaced(self):
        key, _codes = turn_on()
        raw = twostep.key_path().read_bytes()
        with refused(twostep.key_path()):
            for call in (lambda: twostep.check("nd-user", next_code(key)), lambda: turn_on("u2", "sam"), lambda: places.password_key("nd-user", "pw")):
                with self.assertRaises(twostep.Unreadable) as c:
                    call()
                self.assertTrue(c.exception.about_key)
        self.assertEqual(twostep.key_path().read_bytes(), raw)
        self.assertEqual(twostep.check("nd-user", next_code(key)), "code")

    def test_a_missing_or_short_key_is_not_made_anew_while_somebody_has_it_on(self):
        key, codes = turn_on()
        raw = twostep.key_path().read_bytes()
        for bad in (None, raw[:5]):
            twostep.key_path().unlink() if bad is None else twostep.key_path().write_bytes(bad)
            for call in (lambda: twostep.check("nd-user", next_code(key)), lambda: turn_on("u2", "sam")):
                with self.assertRaises(twostep.Unreadable):
                    call()
            self.assertEqual(twostep.key_path().read_bytes() if twostep.key_path().exists() else None, bad)
        self.assertEqual(twostep.check("nd-user", codes[0]), "recovery")            # their hashes need no key
        self.assertEqual(twostep.who(), ["lis"])
        twostep.key_path().write_bytes(raw)                                       # back from the backup
        self.assertEqual(twostep.check("nd-user", next_code(key)), "code")
        twostep.key_path().write_bytes(raw[:5])
        self.assertTrue(twostep.disable("nd-user"))
        turn_on()                                                                 # the last one left: a new key harms nobody
        self.assertEqual(len(twostep.key_path().read_bytes()), 32)


class StartingOver(Home, unittest.TestCase):
    def run_it(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = twostep.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def names(self):
        return sorted(os.listdir(self._home.name))

    def test_a_damaged_store(self):
        turn_on()
        twostep.store_path().write_bytes(b"{")
        code, _out, err = self.run_it("list")
        self.assertEqual(code, 2)
        self.assertIn("twostep reset", err)
        self.assertEqual(self.run_it("off", "lis")[0], 2)
        code, out, _err = self.run_it("reset")                             # says what it means, changes nothing
        self.assertEqual(code, 1)
        self.assertIn("password alone", out)
        self.assertEqual(self.names(), ["two-step.key", "two-step.secrets.json"])
        self.assertEqual(self.run_it("reset", "--yes")[0], 0)
        self.assertRegex(" ".join(self.names()), r"^two-step\.damaged-\d{8}-\d{6}\.secrets\.json two-step\.key$")
        self.assertFalse(twostep.is_on("nd-user"))
        turn_on()

    def test_a_lost_key(self):
        turn_on()
        twostep.key_path().unlink()
        self.assertEqual(self.run_it("reset", "--yes")[0], 0)
        self.assertRegex(" ".join(self.names()), r"^two-step\.damaged-\d{8}-\d{6}\.secrets\.json$")
        turn_on()

    def test_never_when_the_files_are_fine_or_only_refused(self):
        self.assertEqual(self.run_it("reset", "--yes")[0], 1)
        turn_on()
        code, _out, err = self.run_it("reset", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("fine", err)
        for p in (twostep.store_path(), twostep.key_path()):
            with refused(p):
                code, _out, err = self.run_it("reset", "--yes")
            self.assertEqual(code, 2)
            self.assertNotIn("reset", err)
        self.assertTrue(twostep.is_on("nd-user"))


class SigningIn(Home, TS.ServerTest):
    def lis(self):
        return self.call("POST", "/api/login", {"username": "lis", "password": "pw"})

    def test_a_right_password_alone_gets_no_session(self):
        ck, _me = self.login()
        key, codes = turn_on()
        raw = twostep.store_path().read_bytes()
        for name, bad in DAMAGE.items():
            with self.subTest(name):
                twostep.store_path().write_bytes(bad)
                st, d, set_ck = self.lis()
                self.assertEqual((st, set_ck), (503, None))
                self.assertIn("tell the admin", d["error"])
                self.assertNotIn(self._home.name, d["error"])                # where it is on the server is for the log
        self.assertEqual(self.call("POST", "/api/login", {"username": "lis", "password": "no"})[0], 401)
        st, me, _ = self.call("GET", "/api/me", cookie=ck)                   # who was signed in keeps the page
        self.assertEqual((st, me["two_step"]["unknown"], me["two_step"]["on"]), (200, True, False))
        self.assertEqual(self.call("POST", "/api/me/two-step/start", {}, cookie=ck)[0], 503)
        twostep.store_path().write_bytes(raw)
        st, d, set_ck = self.lis()
        self.assertEqual((st, d["step"], set_ck), (200, "code", None))
        self.assertNotIn("unknown", self.call("GET", "/api/me", cookie=ck)[1]["two_step"])

    def test_refused_by_the_system(self):
        turn_on()
        with refused(twostep.store_path()):
            st, _d, set_ck = self.lis()
        self.assertEqual((st, set_ck), (503, None))

    def test_damaged_between_the_password_and_the_code(self):
        key, _codes = turn_on()
        t = self.lis()[1]["ticket"]
        twostep.store_path().write_bytes(b"{")
        st, _d, set_ck = self.call("POST", "/api/login/code", {"ticket": t, "code": next_code(key)})
        self.assertEqual((st, set_ck), (503, None))

    def test_without_the_key_a_recovery_code_still_signs_in(self):
        key, codes = turn_on()
        twostep.key_path().unlink()
        t = self.lis()[1]["ticket"]
        st, d, set_ck = self.call("POST", "/api/login/code", {"ticket": t, "code": next_code(key)})
        self.assertEqual((st, set_ck), (503, None))
        self.assertIn("recovery codes still works", d["error"])
        self.assertEqual(self.call("POST", "/api/login/code", {"ticket": t, "code": codes[0]})[0], 200)


if __name__ == "__main__":
    unittest.main()
