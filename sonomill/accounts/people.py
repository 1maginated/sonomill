r"""sonomill/accounts/people.py - each person's Navidrome account and the apps they play with (24 Dec 2026, roadmap 78i).

Listeners > People shows it on their card: name, email, admin right, and per app a limit on the sound quality. Everything goes
through the interface Navidrome's own website uses, with Sonomill's admin login.

  overview()     every account with its apps
  person()       a new name or email
  admin()        give or take the admin right. The only admin, and the account Sonomill signs in with, stay admins
  app(), forget_app()

An admin holds every library in Navidrome, and keeps them all when the right is taken away again (persistence/user_repository.go,
0.65.0 and 0.66.0), so admin() puts back what the person should see, or leaves them an admin when it can't.
Never returned: Navidrome's account ids, addresses of devices, the command behind a sound format.
"""
import sonomill.accounts  # noqa: F401  (puts the app folder on the import path)
import re

import sonopaths
from sonomill.core import users

BITRATES = (32, 48, 64, 80, 96, 112, 128, 160, 192, 256, 320)          # what Navidrome's own page offers
OURS = {"sonomill", "sonomill-web", "brain", "genre-tagger"}           # Sonomill's own calls in somebody's name: not an app of theirs
EMAIL_RE = re.compile(r"^[^\s@<>\"]+@[^\s@<>\"]+$")


class Refused(ValueError):
    """What was asked can't be done; the message says why in plain words."""


def _api():
    from sonomill.accounts import navidrome as nd_admin
    try:
        return nd_admin.connect(sonopaths.NAVIDROME_URL)
    except Exception:
        raise Refused("Sonomill can't sign in to Navidrome as an admin. Finish \"This is me\" in Get started, or check that Navidrome is running.") from None


def _ours():
    """The login Sonomill does its admin work with, in lower case."""
    from sonomill.accounts import navidrome as nd_admin
    return str((nd_admin.admin_login() or ("",))[0]).lower()


def _uids():
    """{Navidrome account id: uid} of everyone registered here."""
    return {r["nd_user_id"]: r["uid"] for r in users._records() if r.get("nd_user_id")}


def _when(v):
    v = str(v or "")
    return "" if v.startswith("0001-") else v                         # Go's "never"


def device(agent):
    """What the app runs on, as far as it says so. "" when it doesn't."""
    for word, rx in (("iPad", r"ipad"), ("iPhone", r"iphone|\bios\b"), ("Android", r"android|okhttp|dalvik"), ("Windows", r"windows"),
                     ("Mac", r"macos|mac os|macintosh"), ("Apple device", r"darwin|cfnetwork"), ("Linux", r"linux")):
        if re.search(rx, str(agent or ""), re.I):
            return word
    return ""


def _app(p):
    client = str(p.get("client") or "")
    # an app with a key of its own keeps the name its owner gave it; Navidrome names the others "<app> [<what it runs on>]"
    name = (str(p.get("name") or "") if p.get("hasApiKey") else "") or ("Navidrome in a browser" if client == "NavidromeUI" else client) or "Unnamed app"
    return {"id": str(p.get("id") or ""), "name": name, "device": device(p.get("userAgent")), "bitrate": int(p.get("maxBitRate") or 0),
            "format": str(p.get("transcodingId") or ""), "plays": bool(p.get("scrobbleEnabled")), "key": bool(p.get("hasApiKey")), "seen": _when(p.get("lastSeen"))}


def _lock(acc, accounts, ours):
    """Why this account has to stay an admin, or ""."""
    if not acc.get("isAdmin"):
        return ""
    if ours and str(acc.get("userName") or "").lower() == ours:
        return "Sonomill signs in to Navidrome with this account, so it stays an admin."
    if sum(1 for a in accounts if a.get("isAdmin")) < 2:
        return "The only admin. Make somebody else an admin first."
    return ""


def overview(api=None):
    """{"accounts": [...], "formats": [...], "bitrates": [...]}"""
    api = api or _api()
    accounts, uids, ours, apps = api.users(), _uids(), _ours(), {}
    for p in api.players() or []:
        if str(p.get("client") or "").lower() not in OURS:
            apps.setdefault(p.get("userId"), []).append(_app(p))
    out = [{"login": str(a.get("userName") or ""), "uid": uids.get(a.get("id"), ""), "name": str(a.get("name") or ""), "email": str(a.get("email") or ""),
            "admin": bool(a.get("isAdmin")), "lock": _lock(a, accounts, ours), "ours": bool(ours) and str(a.get("userName") or "").lower() == ours,
            "seen": _when(a.get("lastAccessAt")), "apps": sorted(apps.get(a.get("id"), []), key=lambda x: x["seen"], reverse=True)} for a in accounts]
    return {"accounts": sorted(out, key=lambda a: a["login"].lower()), "bitrates": list(BITRATES),
            "formats": [{"id": str(t["id"]), "name": str(t.get("targetFormat") or t.get("name") or "").upper()} for t in api.transcodings() or []]}


def find(api, login):
    """-> (that account as Navidrome's list has it, every account)"""
    accounts, want = api.users(), str(login or "").strip().lower()
    acc = next((a for a in accounts if want and str(a.get("userName") or "").lower() == want), None)
    if not acc:
        raise Refused("Navidrome has no such account any more. Reload the page.")
    return acc, accounts


def shown(acc):
    return str(acc.get("name") or acc.get("userName") or "this person")


# ---- name and email ------------------------------------------------------------------------------------------------------
def _name(v):
    v = str(v or "").strip()
    if not v or len(v) > 60 or any(ord(c) < 32 or c in "<>" for c in v):
        raise Refused("Give a name of up to 60 ordinary characters.")
    return v


def _email(v):
    v = str(v or "").strip()
    if v and (len(v) > 200 or not EMAIL_RE.match(v)):
        raise Refused("That doesn't look like an email address. Leave it empty if you don't need it.")
    return v


def person(login, name=None, email=None, api=None):
    """-> (what changes in words, a function that does it). Nothing to do gives ("", None)."""
    api = api or _api()
    acc, _all = find(api, login)
    new, said = {}, []
    if name is not None and _name(name) != str(acc.get("name") or ""):
        new["name"] = _name(name)
        said.append("the name")
    if email is not None and _email(email) != str(acc.get("email") or ""):
        new["email"] = _email(email)
        said.append("the email address")
    if not new:
        return "", None
    return "%s of %s" % (" and ".join(said), shown(acc)), lambda: api.save_user(acc["id"], dict(api.user(acc["id"]), **new))


# ---- the admin right -----------------------------------------------------------------------------------------------------
def _sees_after(api, uid):
    """The libraries somebody holds once they aren't an admin: [(id, name)]; None = their own one, which listener_library sets up."""
    from sonomill.accounts import shared
    from sonomill.core import ndread
    libs = [l for l in api._raw("GET", "/api/library") or []]
    if uid and uid != users.OWNER_UID:
        return None
    if uid:                                                             # the owner: the main library, and the collections they are in
        extra = set(shared.wanted_ids(uid, {l.get("path"): int(l["id"]) for l in libs}))
        keep = [l for l in libs if ndread.same(l.get("path"), ndread.owner_path()) or int(l["id"]) in extra]
    else:                                                               # not registered here: everything that isn't somebody's own or shared with a few
        root = ndread.roots()[1]
        keep = [l for l in libs if not ndread.under(l.get("path"), root)]
    if not keep:
        raise Refused("Navidrome has no library left for them, so they stay an admin.")
    return [(int(l["id"]), str(l.get("name") or "")) for l in keep]


def admin(login, on, api=None):
    """-> (the account, {"libraries": names they see afterwards or None}, a function that does it). (acc, None, None) = nothing to do."""
    api = api or _api()
    acc, accounts = find(api, login)
    if bool(acc.get("isAdmin")) == bool(on):
        return acc, None, None
    if on:
        return acc, {"libraries": None}, lambda: api.save_user(acc["id"], dict(api.user(acc["id"]), isAdmin=True))
    why = _lock(acc, accounts, _ours())
    if why:
        raise Refused(why)
    uid = _uids().get(acc["id"], "")
    after = _sees_after(api, uid)
    return acc, {"libraries": None if after is None else [n for _i, n in after]}, lambda: _demote(api, acc, uid, after)


def _demote(api, acc, uid, after):
    api.save_user(acc["id"], dict(api.user(acc["id"]), isAdmin=False))
    try:
        if after is None:
            from sonomill.accounts import library
            library.setup(uid, True, log=lambda _line: None)
        else:
            api._raw("PUT", "/api/user/%s/library" % acc["id"], {"libraryIds": sorted(i for i, _n in after)})
    except (Exception, SystemExit):
        try:                                                           # not an admin, but every library still open: worse than either
            api.save_user(acc["id"], dict(api.user(acc["id"]), isAdmin=True))
        except Exception:
            raise Refused("%s isn't an admin any more, but Navidrome stopped answering before Sonomill could close other people's music to them. "
                          "Make them an admin and take it away again once Navidrome answers." % shown(acc)) from None
        raise Refused("Sonomill couldn't set which music %s sees afterwards, so nothing was changed. Try again in a minute." % shown(acc)) from None


# ---- their apps ----------------------------------------------------------------------------------------------------------
def _player(api, login, app_id):
    acc, _all = find(api, login)
    p = next((x for x in api.players() or [] if str(x.get("id")) == str(app_id) and x.get("userId") == acc["id"]), None)
    if not p:
        raise Refused("That app isn't there any more. Reload the page.")
    return acc, p


def app(login, app_id, bitrate=None, fmt=None, plays=None, api=None):
    """Change one app: bitrate (0 = no limit), fmt (a sound format's id, "" = as the app asks), plays (send them on). -> its name"""
    api = api or _api()
    _acc, p = _player(api, login, app_id)
    new = {}
    if bitrate is not None:
        if isinstance(bitrate, bool) or bitrate not in (0,) + BITRATES:
            raise Refused("Pick one of the sound qualities in the list.")
        new["maxBitRate"] = bitrate
    if fmt is not None:
        if fmt != "" and fmt not in {str(t["id"]) for t in api.transcodings() or []}:
            raise Refused("Navidrome doesn't have that sound format.")
        new["transcodingId"] = fmt
    if plays is not None:
        new["scrobbleEnabled"] = plays is True
    if new:
        api.save_player(p["id"], new)
    return _app(p)["name"]


def forget_app(login, app_id, api=None):
    """-> (the app, whose it is, a function that takes it off the list)"""
    api = api or _api()
    acc, p = _player(api, login, app_id)
    return _app(p), shown(acc), lambda: api.forget_player(p["id"])
