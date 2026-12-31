r"""twostep.py - two-step sign-in for the listener page (roadmap 56, 21 Dec 2026).

Each account can turn on a second step for itself on the You page: after the password, the page asks for the 6-digit
code from an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password, Aegis, the iPhone's Passwords
app...). It is the usual TOTP of RFC 6238 that every one of those apps reads: SHA-1, 6 digits, a new code every 30 s,
one step either side allowed for a phone clock that is a little off, and a code never accepted twice. Turning it on
shows a QR code and the key as text, and takes effect only once a code from the app is typed back, so a bad scan never
locks anyone out. Ten one-time recovery codes are shown once, for a lost phone; only their hashes are kept.

The code is asked only somewhere new: sonoweb/places.py remembers the networks and browsers where one worked.

What it covers: signing in to this page (and so the Admin tab, which goes through it). It does not change Navidrome's own
sign-in or the music apps, which keep using the password alone (Navidrome has no second step of its own); the You page
says so. A listener who loses both the phone and the recovery codes asks the admin, who turns it off on the server:

    python -m sonoweb.twostep list                 who has it on (usernames only)
    python -m sonoweb.twostep off USERNAME         turn it off for that login (lost phone)
    python -m sonoweb.twostep reset                a damaged file and no backup: what starting over does (--yes does it)

Storage: two-step.secrets.json in Sonomill's home folder (beside users.secrets.json; not the digest folder, which some
owners sync elsewhere), file mode 0600 where the system has modes, each key sealed with two-step.key from the same folder
(HMAC-SHA256 counter-mode keystream plus an HMAC tag, the same standard-library seal the sessions file uses), so a copy of
the json alone opens nothing. The backup (sonomill/ops/backup.py) copies both, encrypted with the backup password.

31 Dec 2026: no store file means nobody has turned it on. A store or key that is there and can't be read raises Unreadable:
it never counts as "off", nothing is written over it, and no new key is made while the store still lists somebody.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from sonomill.core.durable import read_bytes_retry, read_text_retry, replace_retry

STEP = 30
DIGITS = 6
WINDOW = 1                 # steps either side
RECOVERY_N = 10
ISSUER = "Sonomill"
_LOCK = threading.Lock()
DAMAGED, REFUSED = "damaged", "refused"     # what is inside is broken or missing; the system wouldn't let us read it
HOME = None                # tests point this at a folder; None = sonopaths.NAV


class Unreadable(Exception):
    """The store or its key can't be read, so nobody can tell who has two-step sign-in on or check a code. str() is for the
    admin (it names the file and what to do). Not an OSError on purpose: places that shrug those off must not shrug this off."""
    def __init__(self, path, why, detail):
        self.path, self.why, self.about_key = Path(path), why, Path(path) == key_path()
        fix = ("Check that the disk is fine and that the account Sonomill runs as may read that file." if why == REFUSED else
               "Put two-step.secrets.json and two-step.key back from a backup, both from the same one. Without a backup, "
               "\"python -m sonoweb.twostep reset\" on the server starts over: it says what that means first.")
        super().__init__("Two-step sign-in's file %s can't be used (%s). %s" % (path, detail, fix))


def _home() -> Path:
    if HOME is not None:
        return Path(HOME)
    import sonopaths
    return Path(sonopaths.NAV)


def store_path() -> Path:
    return _home() / "two-step.secrets.json"


def key_path() -> Path:
    return _home() / "two-step.key"


# ------------------------------------------------------------------------------------------------------------ TOTP
def new_secret() -> str:
    """A fresh key as base32 text (160 bits, the RFC's recommended length), no padding."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _b32(secret: str) -> bytes:
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret: str, step: int) -> str:
    """RFC 4226 HOTP for counter step (RFC 6238 TOTP when step = time // 30)."""
    mac = hmac.new(_b32(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    n = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(n).zfill(DIGITS)


def match(secret: str, code: str, now: float, after: int = -1) -> int | None:
    """The time step the code belongs to (within WINDOW of now and later than after, so a code is used once), or None."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    t = int(now) // STEP
    for st in range(t - WINDOW, t + WINDOW + 1):
        if st > after and hmac.compare_digest(code_at(secret, st), code):
            return st
    return None


def otpauth_uri(secret: str, username: str, issuer: str = ISSUER) -> str:
    """The otpauth:// link authenticator apps read from the QR code (Google's Key Uri Format)."""
    label = urllib.parse.quote("%s:%s" % (issuer, username), safe="")
    q = urllib.parse.urlencode({"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": DIGITS, "period": STEP})
    return "otpauth://totp/%s?%s" % (label, q)


# ---------------------------------------------------------------------------------------------------- recovery codes
def _norm_recovery(code: str) -> str:
    return "".join(ch for ch in str(code or "").lower() if ch.isalnum())


def new_recovery() -> list:
    """Ten codes like "k7q2-m9xp-4tdw": 60 bits each, easy to type, no look-alike letters."""
    alpha = "abcdefghjkmnpqrstuvwxyz23456789"
    return ["-".join("".join(secrets.choice(alpha) for _ in range(4)) for _ in range(3)) for _ in range(RECOVERY_N)]


def _hash_recovery(code: str, salt: str) -> str:
    return hashlib.sha256(("sonomill-recovery:%s:%s" % (salt, _norm_recovery(code))).encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------------------------------------- storage
def _server_key(make=False) -> bytes:
    """The key the authenticator keys are sealed with. Only make=True (nobody has two-step sign-in on yet) may write a new
    one: a new key over one that can't be read just now would make every sealed key in the store useless for good."""
    p = key_path()
    try:
        raw = read_bytes_retry(p)
    except FileNotFoundError:
        raw = b""
    except OSError as e:
        raise Unreadable(p, REFUSED, type(e).__name__) from e
    if len(raw) >= 32:
        return raw[:32]
    if not make:
        raise Unreadable(p, DAMAGED, "too short" if raw else "missing")
    raw = secrets.token_bytes(32)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    return raw


def _keys(key: bytes):
    return (hmac.new(key, b"sonomill-2step-enc", hashlib.sha256).digest(),
            hmac.new(key, b"sonomill-2step-mac", hashlib.sha256).digest())


def _stream(key, nonce, n):
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(key, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest()
        i += 1
    return out[:n]


def _seal(text: str, make=False) -> str:
    enc, mac = _keys(_server_key(make))
    nonce = secrets.token_bytes(16)
    data = text.encode("utf-8")
    ct = bytes(a ^ b for a, b in zip(data, _stream(enc, nonce, len(data))))
    return base64.urlsafe_b64encode(nonce + ct + hmac.new(mac, nonce + ct, hashlib.sha256).digest()).decode("ascii")


def _unseal(blob: str) -> str | None:
    try:
        raw = base64.urlsafe_b64decode(str(blob).encode("ascii"))
    except (ValueError, TypeError, UnicodeError):
        return None
    if len(raw) < 16 + 32 + 1:
        return None
    nonce, ct, tag = raw[:16], raw[16:-32], raw[-32:]
    enc, mac = _keys(_server_key())
    if not hmac.compare_digest(tag, hmac.new(mac, nonce + ct, hashlib.sha256).digest()):
        return None
    try:
        return bytes(a ^ b for a, b in zip(ct, _stream(enc, nonce, len(ct)))).decode("utf-8")
    except UnicodeError:
        return None


def _load() -> dict:
    """{user id: entry}, {} when nobody ever turned it on. Unreadable when the file is there and can't be read: answering {}
    then would sign everybody in with the password alone, and the next write would drop everybody else's entry."""
    p = store_path()
    try:
        d = json.loads(read_text_retry(p))                   # read while it is being replaced: wait, or it would look "off"
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise Unreadable(p, REFUSED, type(e).__name__) from e
    except ValueError as e:                                  # not JSON, or not even text (a power cut can leave zeros)
        raise Unreadable(p, DAMAGED, "not valid JSON") from e
    users = d.get("users") if isinstance(d, dict) else None
    if not isinstance(users, dict) or not all(isinstance(e, dict) for e in users.values()):
        raise Unreadable(p, DAMAGED, "not a list of accounts")
    return users


def _save(users: dict):
    p = store_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "users": users}, f, indent=1)
        f.flush()
        os.fsync(f.fileno())                                 # or a power cut can leave the new name on an empty file
    replace_retry(str(tmp), str(p))


def status(uid) -> dict:
    """{"on", "since", "recovery_left"} for one Navidrome user id."""
    e = _load().get(str(uid))
    if e is None:                                            # as is_on() sees it
        return {"on": False, "since": None, "recovery_left": 0}
    return {"on": True, "since": e.get("since"), "recovery_left": len(e.get("recovery") or [])}


def is_on(uid) -> bool:
    return str(uid) in _load()


def enable(uid, username, secret, code, now=None) -> list:
    """Turn it on with a key the app has and a code from it; -> the recovery codes (shown once). ValueError on a wrong code."""
    now = time.time() if now is None else now
    st = match(secret, code, now)
    if st is None:
        raise ValueError("That code didn't match. Check the phone's time is set automatically, and type the newest code.")
    codes = new_recovery()
    salt = secrets.token_hex(8)
    with _LOCK:
        users = _load()
        users.pop(str(uid), None)
        users[str(uid)] = {"username": str(username), "key": _seal(secret, make=not users), "since": int(now), "last": st,
                           "salt": salt, "recovery": [_hash_recovery(c, salt) for c in codes]}
        _save(users)
    _forget_places(uid)
    return codes


def _forget_places(uid):
    """The places a code isn't asked at (sonoweb/places.py). They stop working by themselves when two-step sign-in is turned
    off or on again; this also takes them out of their file."""
    try:
        from sonoweb import places
        places.forget(uid)
    except OSError:
        pass


def check(uid, code, now=None) -> str | None:
    """A sign-in's second step: "code" for an app code, "recovery" for a recovery code (now used up), None when wrong.
    An app code is never taken twice."""
    now = time.time() if now is None else now
    with _LOCK:
        users = _load()
        e = users.get(str(uid))
        if not e:
            return None
        raw = str(code or "").strip()
        digits = "".join(ch for ch in raw if ch.isdigit())
        if len(digits) == DIGITS and len(_norm_recovery(raw)) == DIGITS:
            secret = _unseal(e.get("key"))
            if not secret:
                return None
            st = match(secret, digits, now, after=int(e.get("last", -1)))
            if st is None:
                return None
            e["last"] = st
            _save(users)
            return "code"
        h = _hash_recovery(raw, e.get("salt", ""))
        left = [x for x in e.get("recovery") or [] if not hmac.compare_digest(x, h)]
        if len(left) == len(e.get("recovery") or []):
            return None
        e["recovery"] = left
        _save(users)
        return "recovery"


def new_recovery_codes(uid) -> list:
    """Replace the recovery codes (the old ones stop working); -> the new ones, shown once."""
    codes = new_recovery()
    with _LOCK:
        users = _load()
        e = users.get(str(uid))
        if not e:
            raise ValueError("Two-step sign-in isn't on for this account.")
        e["salt"] = secrets.token_hex(8)
        e["recovery"] = [_hash_recovery(c, e["salt"]) for c in codes]
        _save(users)
    return codes


def disable(uid) -> bool:
    with _LOCK:
        users = _load()
        if str(uid) not in users:
            return False
        users.pop(str(uid))
        _save(users)
    _forget_places(uid)
    return True


def who() -> list:
    return sorted((e.get("username") or uid) for uid, e in _load().items())


def reset(yes=False, now=None) -> list:
    """Start over when the store or its key is damaged and there is no backup: two-step sign-in is then off for everybody.
    -> the damaged files, renamed and kept beside the old ones (yes=False: which ones, nothing changed). ValueError when
    nothing is damaged; Unreadable when the system refuses a file, which may well be whole."""
    with _LOCK:
        bad = []
        try:
            users = _load()
        except Unreadable as e:
            if e.why != DAMAGED:
                raise
            users = None
            bad.append(store_path())
        try:
            _server_key()
        except Unreadable as e:
            if e.why != DAMAGED:
                raise
            if users:
                bad.append(store_path())                     # the accounts in it can't be checked without their key
            if key_path().exists():
                bad.append(key_path())
        if not bad:
            raise ValueError("Two-step sign-in's files are fine, so there is nothing to start over. "
                             "For a lost phone: python -m sonoweb.twostep off USERNAME")
        if yes:
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
            for i, p in enumerate(bad):
                kept = p.with_name("%s.damaged-%s%s" % (p.name.split(".")[0], stamp, p.name[p.name.index("."):]))
                replace_retry(str(p), str(kept))
                bad[i] = kept
        return bad


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m sonoweb.twostep", description="Two-step sign-in for the listener page.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    o = sub.add_parser("off")
    o.add_argument("username")
    z = sub.add_parser("reset")
    z.add_argument("--yes", action="store_true")
    ns = ap.parse_args(argv)
    try:
        return _run(ns)
    except Unreadable as e:
        print(e, file=sys.stderr)
        return 2


def _run(ns):
    if ns.cmd == "reset":
        try:
            files = reset(ns.yes)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        if not ns.yes:
            print("Damaged: %s\nA backup of two-step.secrets.json and two-step.key is the better way back. Starting over turns two-step "
                  "sign-in off for everybody: they sign in with the password alone until they turn it on again on the You page. The "
                  "damaged files are renamed, not deleted.\nTo do it: python -m sonoweb.twostep reset --yes" % ", ".join(map(str, files)))
            return 1
        print("Two-step sign-in is off for everybody. Tell them to turn it on again on the You page.\nKept: %s" % ", ".join(map(str, files)))
        return 0
    if ns.cmd == "list":
        names = who()
        print("\n".join(names) if names else "No one has two-step sign-in on.")
        return 0
    hit = [uid for uid, e in _load().items() if str(e.get("username", "")).lower() == ns.username.strip().lower()]
    if not hit:
        print("%s doesn't have two-step sign-in on." % ns.username, file=sys.stderr)
        return 1
    for uid in hit:
        disable(uid)
    print("Two-step sign-in is off for %s. They sign in with the password alone and can turn it on again on the You page."
          % ns.username)
    return 0


if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[1]
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    sys.exit(main())
