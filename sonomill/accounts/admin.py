r"""users-admin.py (21 Nov 2026, multi-user slice 9, docs/MULTI_USER_RUNBOOK.md): the owner's onboarding commands.
Every command is a DRY RUN unless --apply is given; every write backs up users.json / users.secrets.json first.

    python -m sonomill.accounts.admin add --uid u2 --display "Sam" --nd-login sam --youtube "<playlist link>" [--name "Sam's playlist"]
    python -m sonomill.accounts.admin check u2           preflight: Navidrome account, link readable without cookies, registry, switch
    python -m sonomill.accounts.admin enable | disable   the multi-user switch ("multiuser" in users.json)
    python -m sonomill.accounts.admin devices 100.x.y.z [100.a.b.c ...]   the owner's own devices for the dashboard ("owner_device_ips")
    python -m sonomill.accounts.admin pool on | off      keep other listeners' songs out of the owner's smart lists ("owner_pool_rule")
    python -m sonomill.accounts.admin remove u2          take a user out of the registry (their songs stay until a prune is approved);
                                             lists every place they leave behind (account, library, folders, logs) and deletes none

`add` resolves the Navidrome account by login from a database snapshot (it must exist and must not be an admin), writes the
record (default features and budgets from users.py, "delivery": "files"), puts the link and a new receiver token in
users.secrets.json, and writes the token to digest\users\<uid>\receiver-token.txt for the owner to pass on. The token is
never printed. Nothing here touches Tailscale.

22 Nov 2026 (one-step onboarding): `add --create-account` also makes the Navidrome account, so the owner never visits
Navidrome's Users page. It signs in as the service admin (navidrome-service.key), runs the safety checks below, backs up
navidrome.db, creates a normal user with a generated password, and writes the welcome message (server link, login,
password, AmpSonic settings) to digest\users\<uid>\welcome.txt. The password is never printed.

    python -m sonomill.accounts.admin preflight [<login>]          safety checks before a new account (read-only)
    python -m sonomill.accounts.admin add --create-account --uid u3 --display "Sam" --nd-login sam --youtube "<link>" [--apply]
    python -m sonomill.accounts.admin password u3 [--apply]        a new Navidrome password for a listener (welcome.txt again)

Safety checks (codes): SERVICE_KEY, SERVICE_LOGIN, SERVICE_ADMIN, SERVICE_NOT_OWNER, LOGIN_FORMAT, LOGIN_FREE,
NO_DEFAULT_LIBRARY (a library marked "default for new users" would be visible to the new account: verified on a 0.64.2
sandbox, 22 Nov 2026), ONE_ADMIN (warning only).
"""
import sonomill.accounts  # noqa: F401,E402  (puts the app folder on the import path)
import argparse, copy, json, os, re, secrets, shutil, subprocess, sys, time
from pathlib import Path

from sonomill.core import users
from sonomill.core.durable import replace_retry  # noqa: E402

UID_RE = users.UID_RE
IP_RE = re.compile(r"^100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.\d{1,3}\.\d{1,3}$")   # 100.64.0.0/10
LOGIN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
MIN_PASSWORD = 12           # the login page is on the public Funnel link (runbook A-bis)
_PW_CHARS = "abcdefghjkmnpqrstuvwxyz23456789"   # no 0/o, 1/l/i: easy to read out and to type on a phone

# What the listener sets in AmpSonic (22 Nov 2026). Names from the owner's AmpSonic iOS Client Profile (13 Nov 2026) and
# docs/AMPSONIC_BRAIN_RADIO_PLAN.md; "must" rows are the ones Sonomill depends on. (setting, value, why, must)
AMPSONIC = [
    ("Add a server", "Navidrome / Subsonic, with the server link, their login and password (all in the welcome message)",
     "The link is HTTPS with a real certificate: no VPN. Leave any 'allow insecure / self-signed certificates' switch OFF: "
     "songs may be handed to the fast direct link, and an app that accepts any certificate would send their login to "
     "whoever answers if that link's port has moved (security review 24 Nov 2026).", True),
    ("Scrobbling: Report completed plays to server", "On",
     "The one that matters. Without it Sonomill learns nothing: no brain lists, no Discovery, no digest. "
     "Check setup flags it (PLAYS_REPORTED) once they have streamed a few songs.", True),
    ("Scrobbling: timing", "Leave the default",
     "A play counts once the app reports it; very long minimums lose short songs.", False),
    ("ReplayGain", "Smart",
     "Even volume between songs (album gain for whole albums, track gain otherwise).", False),
    # 23 Nov 2026 (listener play speed, docs/designs/listener-stream-latency.md): the public link (Tailscale Funnel) moves
    # about 0.3 MB/s, so a 7-9 MB song takes 25-35 s to arrive and every song cached ahead shares that. AmpSonic plays the
    # original file by default (server transcoding never applies), its smallest Cache Ahead is 3, and on iOS older than 26
    # Opus waits for a full server conversion: hence downloads on Wi-Fi, Cache Ahead 3 and 128 kbps on cellular.
    ("Download Library", "On, Wi-Fi only",
     "Their songs then live on the phone and start at once, whatever the connection. It keeps up with new songs and "
     "their library holds only their own songs (about 2 GB for 200 songs); the first download runs overnight on Wi-Fi.", False),
    ("Cache Ahead", "3 songs (the smallest)",
     "The public link is slow (about half a minute per song). More songs cached ahead make the song you tap wait behind them.", False),
    ("Cellular bitrate", "128 kbps",
     "Songs not downloaded yet arrive about twice as fast on mobile data, and playback stops skipping.", False),
    ("Sync Queue Between Devices", "Their choice (Off is fine)",
     "Brain Radio's queue refill is the owner's only; nothing on the server reads a listener's queue.", False),
]

# 30 Nov 2026 (section C, player picker): the welcome text follows the "onboarding_player" player switch in
# dashboard\config.json "players" (ampsonic, feishin, symfonium or other); welcome_text(player=...) picks one per listener.
_SERVER_ROW = ("Add a server", "Navidrome / Subsonic, with the server link, their login and password (all in the welcome message)",
               "The link is HTTPS with a real certificate: leave any 'allow insecure / self-signed certificates' option off.", True)
FEISHIN = [
    _SERVER_ROW,
    ("Settings > Playback > Scrobble", "On",
     "Without it Sonomill learns nothing from what they play. Feishin also sends exact play and pause reports.", True),
]
SYMFONIUM = [
    _SERVER_ROW,
    ("Scrobbling (report plays to the server)", "On",
     "Without it Sonomill learns nothing from what they play.", True),
]
OTHER_PLAYER = [
    _SERVER_ROW,
    ("Scrobbling / report plays to server", "On (the name differs per app)",
     "Without it Sonomill learns nothing from what they play.", True),
]
PLAYER_SETUP = {"ampsonic": ("AmpSonic", AMPSONIC), "feishin": ("Feishin", FEISHIN), "symfonium": ("Symfonium", SYMFONIUM),
                "other": ("your Subsonic app", OTHER_PLAYER)}


def player_setup(player=None):
    """(app name, settings rows) for a player key; None = the "onboarding_player" switch (AmpSonic by default)."""
    if player is None:
        try:
            import sonopaths
            player = sonopaths.player_switch("onboarding_player")
        except Exception:
            player = "ampsonic"
    return PLAYER_SETUP.get(str(player).strip().lower(), PLAYER_SETUP["other"])


def _load(p):
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}


def _save(p, obj, apply, what):
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    name = "users.json" if p == users.CONFIG else "users.secrets.json" if p == users.SECRETS else "the file"
    if not apply:
        print("DRY RUN: would write %s (%s); add --apply" % (name, what)); return False
    if p.exists():
        b = p.with_name(p.name + time.strftime(".bak-mu-%Y%m%d-%H%M%S"))
        shutil.copy2(p, b)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8"); replace_retry(tmp, p)
    print("wrote %s (%s)" % (name, what)); return True


def _snapshot_user(login):
    from sonomill.core import ndread
    con = ndread.connect(max_age=0, row_factory=None)
    return con.execute("select id, is_admin from user where user_name = ?", (login,)).fetchone()


# ------------------------------------------------------------------ one-step onboarding (22 Nov 2026)
def gen_password():
    """Four groups of four from 31 characters (about 79 bits): strong enough for a login on the public link, easy to type."""
    return "-".join("".join(secrets.choice(_PW_CHARS) for _ in range(4)) for _ in range(4))


def public_url():
    """The address listeners put in their app: the Funnel link, else the tailnet address (needs Tailscale)."""
    try:
        from sonomill.ops import funnelstat
        u = funnelstat.status().get("url")
    except Exception:
        u = None
    return u or "http://%s:4533 (needs Tailscale)" % users.sonopaths.TAILSCALE_IP


_SESSION = {"t": 0.0, "api": None, "who": None}


def service_api(svc):
    """One signed-in service-admin session, reused for 10 minutes. Navidrome allows about 5 sign-ins per 20 s from one address
    (HTTP 429 seen 22 Nov 2026) and the Funnel makes every public login come from 127.0.0.1 too, so the safety checks and
    the create must not sign in afresh each time. The session is checked with a cheap call before reuse."""
    # 23 Nov 2026 (MU-07): the cache now lives in nd_admin.session(), shared with nd_admin.connect() and every other caller
    from sonomill.accounts import navidrome as nd_admin
    return nd_admin.session(users.sonopaths.NAVIDROME_URL, *svc)


def account_preflight(login=None, api=None):
    """Safety checks before Sonomill makes a Navidrome account. Read-only (Navidrome's native API, never the snapshot, so a
    change made seconds ago is seen). -> (rows, api); rows are {"ok", "code", "text", "block"} and any row with ok False
    and block True stops the create. With login None the login rows are left out (the dashboard's Before you start)."""
    from sonomill.accounts import navidrome as nd_admin
    rows = []
    def say(ok, code, text, block=True):
        rows.append({"ok": bool(ok), "code": code, "text": text, "block": block})
    svc = nd_admin.service_login()
    if not svc:
        say(False, "SERVICE_KEY", "Sonomill has no admin account of its own in Navidrome yet, and it needs one to make accounts for people. Press Make it "
            "for me on Listeners > Add someone, or save an admin account you made with python -m sonomill.accounts.set_login --service")
        return rows, None
    try:
        api = api or service_api(svc)
    except Exception as e:
        busy = "429" in str(e)
        say(False, "SERVICE_LOGIN", "Navidrome is refusing sign-ins for a few seconds (too many in a row): wait 30 s and "
            "check again" if busy else "the service admin could not sign in to Navidrome (%s): is Navidrome running, and is "
            "navidrome-service.key current?" % type(e).__name__)
        return rows, None
    say(api.is_admin, "SERVICE_ADMIN", "service admin signs in as a Navidrome admin" if api.is_admin
        else "the service login is not a Navidrome admin, so it cannot make accounts")
    accounts = api.users()
    try:
        me = users.nd_user_id(users.OWNER_UID)
    except Exception:
        me = None
    owner_login = next((u.get("userName") for u in accounts if u.get("id") == me), None)
    say(svc[0] != owner_login, "SERVICE_NOT_OWNER", "service admin is a separate account from yours" if svc[0] != owner_login
        else "the service key holds your own login; it must be a separate admin account (docs/MU-02_PLAN.md)")
    if login is not None:
        good = bool(LOGIN_RE.match(login))
        say(good, "LOGIN_FORMAT", "login %r is valid" % login if good else
            "login %r: use 3 to 32 lowercase letters, digits, dot, dash or underscore, starting with a letter or digit" % login)
        taken = next((u for u in accounts if str(u.get("userName", "")).lower() == login.lower()), None)
        say(not taken, "LOGIN_FREE", "login %r is free in Navidrome" % login if not taken else
            "Navidrome already has an account %r: pick another login, or choose 'They already have an account'" % login)
    try:
        dflt = sorted(str(l.get("name") or l.get("path")) for l in api._raw("GET", "/api/library") if l.get("defaultNewUsers"))
        say(not dflt, "NO_DEFAULT_LIBRARY", "no library is 'default for new users', so the new account sees nothing until its "
            "own library is set up" if not dflt else "library %s is marked 'default for new users', so a new account would see "
            "it. Navidrome marks its first library that way by itself. Open Settings > Library, switch off 'New accounts get it' "
            "for %s, then check again" % (", ".join(dflt), ", ".join(dflt)))
    except Exception as e:
        say(False, "NO_DEFAULT_LIBRARY", "could not read Navidrome's libraries (%s)" % type(e).__name__)
    admins = sum(1 for u in accounts if u.get("isAdmin"))
    say(True, "ONE_ADMIN", "%d admin account(s) in Navidrome%s" % (admins, "" if admins == 1 else
        ", and each sees everybody's music"), block=False)
    return rows, api


def blocking(rows):
    return [r for r in rows if not r["ok"] and r["block"]]


def backup_ndb(tag):
    """A consistent copy of navidrome.db before an account write (AGENTS.md), in agent-backups\\navidrome-db\\. Fails closed:
    dbsnap raises rather than copy SQLite sidecars. -> the backup path."""
    from sonomill.core import dbsnap
    d = users.sonopaths.NAV / "agent-backups" / "navidrome-db"
    d.mkdir(parents=True, exist_ok=True)
    dst = d / ("navidrome-%s-%s.db" % (tag, time.strftime("%Y%m%d-%H%M%S")))
    dbsnap.snapshot(users.sonopaths.NDB, dst)
    return dst


def make_service_admin():
    """26 Dec 2026: the service admin with one press. Until now it took a command, so on a new Docker install nobody could be
    added from the pages. Signed in as the owner ("This is me" saved that login), it makes a second Navidrome admin with a
    generated password, checks that it signs in, and keeps it in navidrome-service.key, where the command put it. The password is
    shown to nobody. The owner's own account isn't touched. -> the new account's login."""
    from sonomill.accounts import login as key, navidrome as nd_admin
    if nd_admin.service_login():
        raise SystemExit("Sonomill already has an admin account of its own in Navidrome. Press Check again")
    mine = nd_admin._read_key(nd_admin.KEYFILE)
    if not mine:
        raise SystemExit("finish This is me in Settings > Get started first: Sonomill signs in as you to make the account")
    api = service_api(mine)
    if not api.is_admin:
        raise SystemExit("%s isn't a Navidrome admin any more, so Sonomill can't make an admin account with it" % mine[0])
    taken = {str(u.get("userName", "")).lower() for u in api.users()}      # one whose key was lost can still be there
    name = next(n for n in ["sonomill-service"] + ["sonomill-service-%d" % i for i in range(2, 100)] if n not in taken)
    password = gen_password()
    backup_ndb("service")
    nd = api._raw("POST", "/api/user", {"userName": name, "name": "Sonomill (jobs)", "email": "", "password": password, "isAdmin": True}).get("id")
    if not nd:
        raise SystemExit("Navidrome answered without an account id; check its Users page")
    try:
        if not service_api((name, password)).is_admin:
            raise RuntimeError("the new account is not an admin")
        key.save_key(name, password, nd_admin.SERVICE_KEYFILE)
    except Exception as e:                       # an admin account nobody has the password of must not stay behind
        try:
            api._raw("DELETE", "/api/user/%s" % nd)
            left = "it was taken away again"
        except Exception:
            left = "delete the account %s on Navidrome's Users page" % name
        raise SystemExit("the account was made but couldn't be used (%s), so %s" % (type(e).__name__, left))
    return name


def create_account(api, login, name, password):
    """A normal (not admin) Navidrome account, made by the service admin. Navidrome 0.64.2 accepts a missing password (sandbox,
    22 Nov 2026), so one is required here. -> (Navidrome id, library ids it was granted: [] when the preflight passed)."""
    if len(password or "") < MIN_PASSWORD:
        raise SystemExit("the password must be at least %d characters (the login page is public)" % MIN_PASSWORD)
    if not LOGIN_RE.match(login or ""):
        raise SystemExit("login %r is not valid" % login)
    made = api._raw("POST", "/api/user", {"userName": login, "name": name or login, "email": "", "password": password,
                                          "isAdmin": False})
    nd = made.get("id")
    if not nd:
        raise SystemExit("Navidrome answered without an account id; check its Users page")
    got = api._raw("GET", "/api/user/%s" % nd)
    if got.get("isAdmin"):
        raise SystemExit("the new account %r came back as an admin: make it a normal user in Navidrome now" % login)
    return nd, sorted(int(l["id"]) for l in (got.get("libraries") or []))


def set_password(api, nd, password, min_len=MIN_PASSWORD):
    """A new password for a listener's account (an admin may set another user's; their libraries stay: sandbox, 22 Nov 2026).
    `min_len`: the listener page's own rule when a listener picks it themselves (forgot password, item 27); the default stays
    12 for passwords the owner sets from the command line."""
    if len(password or "") < min_len:
        raise SystemExit("the password must be at least %d characters (the login page is public)" % min_len)
    cur = api._raw("GET", "/api/user/%s" % nd)
    if cur.get("isAdmin"):
        raise SystemExit("that account is an admin; change its password in Navidrome yourself")
    api._raw("PUT", "/api/user/%s" % nd, dict(cur, password=password))


def welcome_text(display, login, password=None, url=None, player=None):
    """The message the owner sends a new listener: link, login, password (or a pointer to it) and their player's settings
    (AmpSonic unless the "onboarding_player" switch or `player` says otherwise)."""
    app, rows = player_setup(player)
    url = url or public_url()
    lines = ["Hi %s! Your Sonomill music server is ready." % display, "",
             "Server: %s" % url, "Username: %s" % login,
             "Password: %s" % (password or "(the one I sent you before)"), "",
             ("Use AmpSonic (or any Subsonic app). In AmpSonic:" if app == "AmpSonic" else
              "Use %s (or any Subsonic app). In %s:" % (app, app))]
    for i, (k, v, why, must) in enumerate(rows, 1):
        if i == 1:                     # the table's first row is written for the owner; say it to the listener
            v = "type Navidrome (Subsonic), then the Server, Username and Password above"
        lines.append("%d. %s: %s%s" % (i, k, v, " (important)" if must else ""))
    lines += ["", ("Turning on 'Report completed plays to server'" if app == "AmpSonic" else "Turning on scrobbling") +
              " is what lets it learn your taste: your own mixes, "
              "taste lists and new songs to try each week build from what you play and skip.",
              "Add songs to your YouTube playlist any time and they arrive by themselves."]
    return "\n".join(lines) + "\n"


def write_welcome(uid, text):
    d = users.dir(uid); d.mkdir(parents=True, exist_ok=True)
    f = d / "welcome.txt"
    f.write_text(text + "\nPass it on privately, then delete this file.\n", encoding="utf-8")
    return f


def cmd_preflight(a):
    rows, _api = account_preflight(a.login)
    for r in rows:
        print(("ok   " if r["ok"] else "FAIL " if r["block"] else "warn ") + r["text"] + "  [%s]" % r["code"])
    return 1 if blocking(rows) else 0


def _close_resets(nd):
    """Close the resets this account asked for on its sign-in page: the new password makes them pointless, and an approved one
    could still replace it (25 Dec 2026). The store lives in the dashboard's folder. -> how many; 0 when it can't be read."""
    try:
        d = str(users.sonopaths.NAV / "dashboard")
        if d not in sys.path:
            sys.path.append(d)
        import resetreq
        return resetreq.close_for(nd, "the command line")
    except Exception:
        return 0


def cmd_password(a):
    try:
        u = users.get(a.uid)
    except KeyError:
        sys.exit("password: no listener %r in users.json" % a.uid)
    if a.uid == users.OWNER_UID:
        sys.exit("change your own password in Navidrome")
    rows, api = account_preflight(None)
    if blocking(rows):
        sys.exit("password: " + "; ".join(r["text"] for r in blocking(rows)))
    login = next((x.get("userName") for x in api.users() if x.get("id") == u.get("nd_user_id")), None)
    if not login:
        sys.exit("password: their Navidrome account was not found")
    if not a.apply:
        print("DRY RUN: would back up navidrome.db, give %s (%s) a new password and write welcome.txt; add --apply" % (a.uid, login))
        return 0
    print("backed up navidrome.db to %s" % backup_ndb("password-%s" % a.uid))
    pw = gen_password()
    set_password(api, u["nd_user_id"], pw)
    if _close_resets(u["nd_user_id"]):
        print("closed the password reset they had asked for on their sign-in page")
    f = write_welcome(a.uid, welcome_text(u.get("display") or a.uid, login, pw))
    print("new password set; welcome message written to %s (not shown here)" % f)
    return 0


def cmd_add(a):
    if not UID_RE.match(a.uid) or a.uid == users.OWNER_UID:
        sys.exit("add: uid %r rejected (BAD_UID): use lowercase letters/digits starting with a letter, not %s; for example --uid u3"
                 % (a.uid, users.OWNER_UID))
    cfg = _load(users.CONFIG) or {"version": 1, "multiuser": False, "users": [copy.deepcopy(users._OWNER)]}
    if any(u.get("uid") == a.uid for u in cfg["users"]):
        sys.exit("%s already exists in users.json" % a.uid)
    nd = a.nd_id
    pw = None
    if getattr(a, "create_account", False):
        # 22 Nov 2026 (one-step onboarding): make the Navidrome account here, after every check that needs no write
        rows, api = account_preflight(a.nd_login)
        for r in rows:
            print(("ok   " if r["ok"] else "FAIL " if r["block"] else "warn ") + r["text"])
        if blocking(rows):
            sys.exit("add: no account made, a safety check failed (see FAIL above)")
        if not a.apply:
            print("DRY RUN: would back up navidrome.db and create Navidrome account %r (normal user, no library until "
                  "listener_library.py setup %s --apply)" % (a.nd_login, a.uid))
            nd = "<new account>"
        else:
            print("backed up navidrome.db to %s" % backup_ndb("add-%s" % a.uid))
            pw = gen_password()
            nd, libs = create_account(api, a.nd_login, a.display, pw)
            print("created Navidrome account %r (normal user)%s" % (a.nd_login, "" if not libs else
                  "; WARNING: Navidrome granted it libraries %s, run listener_library.py setup %s --apply now" % (libs, a.uid)))
    if not nd:
        row = _snapshot_user(a.nd_login)
        if not row:
            sys.exit("no Navidrome account with login %r yet: create it first (runbook step B)" % a.nd_login)
        if row[1]:
            sys.exit("that Navidrome account is an admin; listeners must be normal users")
        nd = row[0]
    if any(u.get("nd_user_id") == nd for u in cfg["users"]):
        sys.exit("that Navidrome account already belongs to another uid")
    sid = "main"
    rec = {"uid": a.uid, "display": a.display, "role": "user", "enabled": True, "nd_user_id": nd,
           "added": time.strftime("%Y-%m-%d"),          # 21 Nov 2026: start of the optional first-days ramp (sources.py)
           "sources": [{"platform": "youtube", "id": sid, "role": "main", "cookies": False, "name": a.name or ("%s - YouTube" % a.display)}],
           "features": dict(users.NEW_USER_FEATURES), "budgets": dict(users.NEW_USER_BUDGETS), "delivery": "files"}
    cfg["users"].append(rec)
    sec = _load(users.SECRETS)
    tok = secrets.token_hex(16)
    sec[a.uid] = {"sources": {sid: a.youtube}, "receiver_token": tok}
    print("record: %s" % json.dumps({k: v for k, v in rec.items() if k != "nd_user_id"}))
    if _save(users.CONFIG, cfg, a.apply, "add %s" % a.uid) and _save(users.SECRETS, sec, a.apply, "link and receiver token for %s" % a.uid):
        d = users.dir(a.uid); d.mkdir(parents=True, exist_ok=True)
        try:                    # 21 Nov 2026 (handoff item 3): the public URL once the receiver is published under /listen
            from sonomill.ops import funnelstat
            url = funnelstat.status().get("listen")
        except Exception:
            url = None
        url = url or "http://%s:8766/ (needs Tailscale)" % users.sonopaths.TAILSCALE_IP
        (d / "receiver-token.txt").write_text(
            "Web Scrobbler for %s: custom ListenBrainz API URL %s and this token:\n%s\n"
            "Pass it on privately, then delete this file.\n" % (a.display, url, tok), encoding="utf-8")
        print("receiver token written to %s (not shown here)" % (d / "receiver-token.txt"))
        if pw:
            f = write_welcome(a.uid, welcome_text(a.display, a.nd_login, pw))
            print("welcome message with their password written to %s (not shown here)" % f)
    elif pw:
        # the account exists but the record was not written: say so, so the next try uses it instead of making another
        print("NOTE: Navidrome account %r was created but %s was not registered; retry with --nd-login %s (without "
              "--create-account), then python -m sonomill.accounts.admin password %s --apply for a password" % (a.nd_login, a.uid, a.nd_login, a.uid))
    return 0


def cmd_check(a):
    # 22 Nov 2026 (DX review): every line has a stable code; --json prints [{"ok", "code", "text"}] instead of the lines
    results = []
    def say(good, text, code):
        results.append({"ok": bool(good), "code": code, "text": text})
        if not getattr(a, "json", False):
            print(("ok   " if good else "FAIL ") + text)
    def done():
        if getattr(a, "json", False):
            print(json.dumps(results, ensure_ascii=False, indent=1))
        return 0 if all(r["ok"] for r in results) else 1
    try:
        u = users.get(a.uid)
    except KeyError:
        say(False, "%s is not in users.json: add them with python -m sonomill.accounts.admin add --uid %s ... --apply" % (a.uid, a.uid),
            "NO_SUCH_LISTENER")
        return done()
    from sonomill.core import ndread
    con = ndread.connect(max_age=0, row_factory=None)
    row = con.execute("select is_admin from user where id = ?", (u.get("nd_user_id"),)).fetchone()
    say(bool(row), "Navidrome account exists", "ND_ACCOUNT")
    say(bool(row) and not row[0], "account is a normal user (not admin)", "ND_NOT_ADMIN")
    # 21 Nov 2026 (listener isolation): granted exactly their own library /listeners/<uid> (listener_library.py setup).
    # Read through Navidrome's native API, not the snapshot: a grant made seconds ago can still sit in the container's WAL,
    # which a read from the Windows side misses (review fix, 21 Nov 2026).
    try:
        from sonomill.accounts import navidrome as nd_admin
        api = nd_admin.connect()
        path_of = {int(l["id"]): l.get("path") for l in api._raw("GET", "/api/library")}
        granted = (api._raw("GET", "/api/user/%s" % u.get("nd_user_id")).get("libraries") or []) if u.get("nd_user_id") else []
        libs = sorted(str(path_of.get(int(l["id"])) or l.get("path") or l["id"]) for l in granted)
        # 22 Nov 2026 (multi-user readiness): the owner's own library is /music (ndread.OWNER_LIBRARY_PATH), not
        # /listeners/<uid>; checking every user in users.all() used to FAIL the owner and suggest setup for them.
        is_owner = a.uid == users.OWNER_UID
        own = ndread.owner_path() if is_owner else ndread.listener_path(a.uid)   # 21 Dec 2026: host paths without Docker
        from sonomill.accounts import shared as shared_collections
        made = set(path_of.values())                                     # 17 Dec 2026: plus their shared collections
        want = sorted([own] + [p for p in shared_collections.wanted_paths(a.uid) if p in made])
        good = [ndread._slash(x).lower() for x in libs] == [ndread._slash(x).lower() for x in want]
        fix = ("; any python listener_library.py setup <listener uid> --apply resets the owner to only %s" % own if is_owner
               else "; run python listener_library.py setup %s --apply" % a.uid)
        say(good, "account sees only their own library (granted: %s)%s" % (", ".join(libs) or "none",
            "" if good else fix), "OWN_LIBRARY")
    except Exception as e:
        say(False, "could not read their library grants from Navidrome (%s): check navidrome-service.key "
                   "(python -m sonomill.accounts.set_login --service) and that Navidrome answers" % type(e).__name__, "OWN_LIBRARY")
    # 22 Nov 2026 (DX review): their app streams but sends no plays (u2 on 22 Nov: 27 streams, 0 scrobbles ever)
    try:
        from sonomill.ops import feedhealth
        ns, first = feedhealth._recent_streams(users, a.uid, con)
        t = con.execute("select max(submission_time) from scrobbles where user_id = ?", (u.get("nd_user_id"),)).fetchone()[0]
        silent = bool(ns) and (not t or t < first)
        say(not silent, "their app reports plays (%d stream(s) in 48 h, last play %s)%s" % (
            ns, time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else "never",
            "; turn on scrobbling in their player app (%s settings) on their phone" % player_setup()[0] if silent else ""), "PLAYS_REPORTED")
    except Exception as e:
        say(True, "plays not checked (%s)" % type(e).__name__, "PLAYS_REPORTED")
    from sonomill.fetch import sources
    for src in u.get("sources", []):
        obj = sources.source_obj(a.uid, src)
        if obj is None:
            say(False, "source %s has a link" % src["id"], "SOURCE_LINK"); continue
        if a.uid == users.OWNER_UID:      # the owner's own sources may use the owner's cookies (users.py _OWNER)
            say(True, "source %s is the owner's own (cookies allowed)" % src["id"], "SOURCE_NO_COOKIES")
        else:
            say(not obj.cookies, "source %s is read without the owner's cookies" % src["id"], "SOURCE_NO_COOKIES")
        if a.read:
            all_ids, playable, why = obj.read(timeout=120)
            say(bool(all_ids), "source %s readable without cookies (%d ids; %s)" % (src["id"], len(all_ids), why), "SOURCE_READABLE")
    say(bool(users.receiver_tokens()) and a.uid in set(users.receiver_tokens().values()) or not users.multiuser(),
        "receiver token registered (active once multi-user is on)", "RECEIVER_TOKEN")
    if not getattr(a, "json", False):
        print("multi-user switch: %s; owner_device_ips: %d; owner_pool_rule: %s" % (
            "ON" if users.multiuser() else "off", len(users.setting("owner_device_ips") or []), users.setting("owner_pool_rule") is True))
    return done()


def cmd_switch(a, key, value, what):
    cfg = _load(users.CONFIG)
    if not cfg:
        sys.exit("users.json is missing")
    cfg[key] = value
    return 0 if _save(users.CONFIG, cfg, a.apply, what) or not a.apply else 1


def _leftovers(uid, rec):
    """[(state, what, hint)] for every place a listener leaves behind after `remove` (readiness item 15, 23 Nov 2026).
    Read-only: looks, counts files, never deletes. state is "exists", "none" or "unknown". Never prints a login or name."""
    mus, lib = users.sonopaths.MUSIC, users.sonopaths.LIB
    try:
        from sonomill.fetch import sources
        src_root = sources.SOURCES_DIR
    except Exception:
        src_root = mus / "sources"
    out = []
    try:
        from sonomill.core import ndread
        con = ndread.connect(max_age=0, row_factory=None)
        nd = rec.get("nd_user_id")
        acc = bool(nd) and con.execute("select 1 from user where id = ?", (nd,)).fetchone() is not None
        out.append(("exists" if acc else "none", "Navidrome account (users.json nd_user_id)",
                    "delete or disable it on Navidrome's Users page; until then it can still sign in"))
        lp = ndread.listener_path(uid, con)
        hit = con.execute("select id from library where path = ?", (lp,)).fetchone()
        out.append(("exists" if hit else "none", "Navidrome library %s%s" % (lp, " (id %d)" % hit[0] if hit else ""),
                    "remove it in Navidrome's Libraries page; listener_library.py check flags it as ORPHAN_LIBRARIES"))
    except Exception as e:
        out.append(("unknown", "Navidrome account and the library of %s" % uid, "could not read a DB snapshot (%s)" % type(e).__name__))
    for p, hint in (
            (mus / "listeners" / uid, "their library: hard links to their songs and lists (the song files stay in _store)"),
            (src_root / uid, "their accepted playlist reads and failed-download counts"),
            (lib / "_playlists" / uid, "their playlist files (.m3u8)"),
            (lib / "_trials" / uid, "their Discovery trial songs"),
            (users.USERS_DIR / uid, "their state; it can also hold their receiver token and welcome message, and their taste "
                                    "sources (python taste_sources.py forget --uid %s deletes those)" % uid),
            (mus / ("daily-mixes-%s.log" % uid), "their Daily mixes log")):
        if p.is_dir():
            n = sum(len(f) for _r, _d, f in os.walk(p))
            out.append(("exists", "%s (%d file%s)" % (p, n, "" if n == 1 else "s"), hint))
        elif p.exists():
            out.append(("exists", "%s (%.1f KB)" % (p, p.stat().st_size / 1024.0), hint))
        else:
            out.append(("none", str(p), hint))
    return out


def cmd_remove(a):
    if a.uid == users.OWNER_UID:
        sys.exit("the owner cannot be removed")
    cfg = _load(users.CONFIG)
    before = len(cfg.get("users", []))
    rec = next((u for u in cfg.get("users", []) if u.get("uid") == a.uid), None)
    cfg["users"] = [u for u in cfg.get("users", []) if u.get("uid") != a.uid]
    if len(cfg["users"]) == before:
        sys.exit("%s is not in users.json" % a.uid)
    sec = _load(users.SECRETS); sec.pop(a.uid, None)
    print("note: %s's songs stay in the library; once removed from the registry they become prune candidates (dry run, "
          "your approval)" % a.uid)
    # Readiness item 15: name every leftover, so nothing is forgotten. Print only; removing any of them is the owner's call.
    left = _leftovers(a.uid, rec or {})
    print("left behind after remove (nothing below is deleted; %d of %d still exist):" % (
        sum(1 for s, _w, _h in left if s == "exists"), len(left)))
    for state, what, hint in left:
        print("  %-7s  %s\n           %s" % (state, what, hint))
    if _save(users.CONFIG, cfg, a.apply, "remove %s" % a.uid):
        _save(users.SECRETS, sec, a.apply, "drop %s's link and token" % a.uid)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd")
    p = sp.add_parser("add"); p.add_argument("--uid", required=True); p.add_argument("--display", required=True)
    p.add_argument("--nd-login"); p.add_argument("--nd-id", help=argparse.SUPPRESS); p.add_argument("--youtube", required=True)
    p.add_argument("--name"); p.add_argument("--apply", action="store_true")
    p.add_argument("--create-account", action="store_true", help="also make their Navidrome account (service admin)")
    p = sp.add_parser("preflight"); p.add_argument("login", nargs="?")
    p = sp.add_parser("password"); p.add_argument("uid"); p.add_argument("--apply", action="store_true")
    p = sp.add_parser("check"); p.add_argument("uid"); p.add_argument("--read", action="store_true", help="also read the playlist (network)")
    p.add_argument("--json", action="store_true", help="results as JSON with a stable 'code' each")
    for n in ("enable", "disable"):
        p = sp.add_parser(n); p.add_argument("--apply", action="store_true")
    p = sp.add_parser("devices"); p.add_argument("ips", nargs="*"); p.add_argument("--apply", action="store_true")
    p = sp.add_parser("pool"); p.add_argument("state", choices=["on", "off"]); p.add_argument("--apply", action="store_true")
    p = sp.add_parser("remove"); p.add_argument("uid"); p.add_argument("--apply", action="store_true")
    # 22 Nov 2026 (DX review): name an unknown flag instead of argparse's "the following arguments are required: cmd"
    a, extra = ap.parse_known_args(argv)
    if extra:
        ap.error("unrecognized arguments: %s" % " ".join(extra))
    if not a.cmd:
        ap.error("choose a command: add, preflight, password, check, enable, disable, devices, pool or remove")
    if a.cmd == "add":
        if not (a.nd_login or a.nd_id):
            sys.exit("--nd-login is required")
        if a.create_account and (a.nd_id or not a.nd_login):
            sys.exit("--create-account needs --nd-login (the login to make) and no --nd-id")
        return cmd_add(a)
    if a.cmd == "preflight":
        return cmd_preflight(a)
    if a.cmd == "password":
        return cmd_password(a)
    if a.cmd == "check":
        return cmd_check(a)
    if a.cmd in ("enable", "disable"):
        return cmd_switch(a, "multiuser", a.cmd == "enable", "multi-user %s" % ("ON" if a.cmd == "enable" else "off"))
    if a.cmd == "devices":
        bad = [ip for ip in a.ips if not IP_RE.match(ip)]
        if bad:
            sys.exit("not tailnet addresses (100.64.0.0/10): %s" % ", ".join(bad))
        if a.ips and users.sonopaths.TAILSCALE_IP not in a.ips:
            print("note: this PC's own tailnet address is not in the list; the dashboard still allows this PC via localhost")
        return cmd_switch(a, "owner_device_ips", a.ips, "%d owner device(s); restart the dashboard to load it" % len(a.ips))
    if a.cmd == "pool":
        return cmd_switch(a, "owner_pool_rule", a.state == "on", "owner_pool_rule %s" % a.state)
    if a.cmd == "remove":
        return cmd_remove(a)


if __name__ == "__main__":
    sys.exit(main())
