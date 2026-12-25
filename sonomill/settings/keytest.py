r"""sonomill/settings/keytest.py (19 Dec 2026, roadmap 61): Settings > Services and keys says whether each key works.

The owner's notes: "it says saved but it should only be green if Sonomill can ping the service and get a response to test
what you entered actually works." So each row gets one small call to its own service with the saved value, and the page
shows "Works", or the service's own reason it refused, with the time it was checked (sonokeys.record_test keeps it).

What each test sends, and where (a key only ever goes to its own service):
  musicbrainz_contact    one artist search on musicbrainz.org, with the contact in the User-Agent
  lastfm_api_key         chart.getTopArtists (1 artist) on ws.audioscrobbler.com
  mal_client_id          one anime search on api.myanimelist.net
  acoustid_key           a lookup with an empty fingerprint on api.acoustid.org: a wrong key is refused before the
                         fingerprint is read, so "invalid fingerprint" means the key was accepted
  ai_api_key             GET <hosted service address>/models (Settings > AI models; sonomill.models.services)
  freellm_key            GET /v1/models on the FreeLLMAPI gateway on this PC (port 31415)
  cloudflare_*           one Workers AI model search on api.cloudflare.com with the account ID and token together
  lidarr_*               Lidarr's system status at the saved address
  backup_*               restic cat config on the backup location (reads, never writes; can take up to a minute)
  heartbeat_url          one ping to the check-in address (the service counts it as a check-in, which is harmless)
  ntfy_url, alert_webhook_url   a real test alert ("Test from Sonomill"), only when the owner presses Send a test alert

Run one from the app folder:  python -m sonomill.settings.keytest lastfm_api_key   (prints Works or the reason; no key shown)
"""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import sonomill.settings  # noqa: F401  (puts the app folder on the import path)
from sonomill.core import sonokeys  # noqa: E402

TIMEOUT = 15
SENDS = {"ntfy_url", "alert_webhook_url"}                    # a test sends a real message: only on the owner's press
SLOW = {"backup_repository", "backup_password"}              # restic: only on the owner's press, never right after Save
UA = "Sonomill-keytest/%s (+%s)" % (sonokeys.VERSION, sonokeys.PROJECT_URL)


def kind(name):
    """How the page offers the test: "auto" (also run right after Save), "button" (only when pressed), "send" (sends a
    real test alert) or None (no test)."""
    if name not in TESTERS:
        return None
    return "send" if name in SENDS else ("button" if name in SLOW else "auto")


def _http(method, url, headers=None, data=None, timeout=TIMEOUT):     # replaced in tests
    """(status, text). An HTTP error answer is returned, not raised; no answer at all raises OSError."""
    req = urllib.request.Request(url, data=data, method=method, headers=dict({"User-Agent": UA}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read(200_000).decode("utf-8", "replace")
        except Exception:
            return e.code, ""


def _json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _unreachable(service, e):
    why = "it didn't answer in time" if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError) \
        else "it couldn't be reached"
    return False, "%s: %s. Check this server's internet connection or the address." % (service, why)


def _status_reason(service, status, msg=""):
    base = {401: "refused the key", 403: "refused the key", 404: "says that address doesn't exist",
            429: "says too many requests were made; try again in a minute"}.get(status, "answered with error %d" % status)
    return False, "%s %s%s" % (service, base, (": " + msg.strip()[:200]) if msg and msg.strip() else ".")


# ---- one tester per service: each returns (ok, why); ok None = could not be tried ---------------------------------------
def _musicbrainz(http):
    q = urllib.parse.urlencode({"query": "artist:Nujabes", "limit": 1, "fmt": "json"})
    try:
        status, text = http("GET", "https://musicbrainz.org/ws/2/artist/?" + q, {"User-Agent": sonokeys.user_agent("test")})
    except OSError as e:
        return _unreachable("MusicBrainz", e)
    if status == 200:
        return True, "MusicBrainz answered with this contact in the User-Agent."
    if status == 503:
        return None, "MusicBrainz is busy right now (it limits requests); try again in a minute."
    return _status_reason("MusicBrainz", status)


def _lastfm(http):
    q = urllib.parse.urlencode({"method": "chart.gettopartists", "limit": 1, "format": "json",
                                "api_key": sonokeys.get("lastfm_api_key")})
    try:
        status, text = http("GET", "https://ws.audioscrobbler.com/2.0/?" + q)
    except OSError as e:
        return _unreachable("Last.fm", e)
    d = _json(text) or {}
    if status == 200 and isinstance(d, dict) and "artists" in d:
        return True, "Last.fm accepted the key."
    if isinstance(d, dict) and d.get("error") == 33:
        return False, ("Last.fm wants a Pro subscription on this key's owner since 1 December 2026, so it no longer answers. "
                       "Sonomill works without it: similar artists come from Deezer, and ListenBrainz is a free taste source.")
    if isinstance(d, dict) and d.get("error"):
        return False, "Last.fm refused it: %s" % str(d.get("message") or "error %s" % d["error"])[:200]
    return _status_reason("Last.fm", status)


def _mal(http):
    q = urllib.parse.urlencode({"q": "frieren", "limit": 1})
    try:
        status, text = http("GET", "https://api.myanimelist.net/v2/anime?" + q, {"X-MAL-CLIENT-ID": sonokeys.get("mal_client_id")})
    except OSError as e:
        return _unreachable("MyAnimeList", e)
    if status == 200:
        return True, "MyAnimeList accepted the Client ID."
    d = _json(text) or {}
    msg = (d.get("message") or d.get("error") or "") if isinstance(d, dict) else ""
    if status in (400, 401, 403):
        return False, "MyAnimeList refused the Client ID%s. Copy the Client ID (32 characters) from myanimelist.net/apiconfig." % (
            (" (" + str(msg)[:120] + ")") if msg else "")
    return _status_reason("MyAnimeList", status, str(msg))


def _acoustid(http):
    if not sonokeys.get("acoustid_key"):
        return False, "AcoustID needs the application key too (AcoustID key, the row above)."
    form = {"client": sonokeys.get("acoustid_key"), "duration": 60, "fingerprint": "", "format": "json"}
    if sonokeys.get("acoustid_user_key"):
        form["user"] = sonokeys.get("acoustid_user_key")
    body = urllib.parse.urlencode(form)
    try:
        status, text = http("POST", "https://api.acoustid.org/v2/lookup", {"Content-Type": "application/x-www-form-urlencoded"},
                            body.encode("ascii"))
    except OSError as e:
        return _unreachable("AcoustID", e)
    d = _json(text) or {}
    err = d.get("error") if isinstance(d, dict) else None
    if isinstance(err, dict) and (err.get("code") == 4 or "api key" in str(err.get("message") or "").lower()):
        return False, "AcoustID refused the key: %s" % str(err.get("message") or "invalid API key")[:200]
    if isinstance(err, dict) and err.get("code") == 21:
        return False, "AcoustID needs your own user key too. Add it in the AcoustID user key row."
    if isinstance(d, dict) and (d.get("status") == "ok" or err):
        return True, "AcoustID accepted the key."
    return _status_reason("AcoustID", status)


def _models(service, url, headers, http):
    try:
        status, text = http("GET", url, headers)
    except OSError as e:
        return _unreachable(service, e)
    d = _json(text)
    if status == 200 and isinstance(d, dict) and isinstance(d.get("data"), list):
        return True, "%s answered and lists %d model%s." % (service, len(d["data"]), "" if len(d["data"]) == 1 else "s")
    msg = ""
    if isinstance(d, dict):
        e = d.get("error")
        msg = (e.get("message") if isinstance(e, dict) else e) or d.get("message") or ""
    return _status_reason(service, status, str(msg))


def _hosted_ai(http):
    """21 Dec 2026 (roadmap 63): the hosted service in Settings > AI models (or the old ai_backend "openai" / ai_url, which
    that list starts from). The key goes only to that service's own address."""
    from sonomill.models import services
    conf = services.load()
    b = services.base("hosted", conf)
    if not b:
        return None, "No address yet, so this key has nowhere to go. Add the service's address in Settings > AI and Worker."
    url = b.rstrip("/") + "/models"
    return _models("The hosted AI service", url, services.headers("hosted", url, conf), http)


def _freellm(http):
    return _models("The FreeLLMAPI gateway", "http://127.0.0.1:31415/v1/models",
                   {"Authorization": "Bearer " + sonokeys.get("freellm_key")}, http)


def _cloudflare(http):
    acct, token = sonokeys.get("cloudflare_account_id"), sonokeys.get("cloudflare_ai_token")
    if not (acct and token):
        return None, "Fill in both the Cloudflare account ID and the Workers AI token; they are tested together."
    url = "https://api.cloudflare.com/client/v4/accounts/%s/ai/models/search?per_page=1" % urllib.parse.quote(acct, safe="")
    try:
        status, text = http("GET", url, {"Authorization": "Bearer " + token})
    except OSError as e:
        return _unreachable("Cloudflare", e)
    d = _json(text) or {}
    if status == 200 and isinstance(d, dict) and d.get("success"):
        return True, "Cloudflare accepted the account ID and token for Workers AI."
    errs = d.get("errors") if isinstance(d, dict) else None
    msg = "; ".join(str(e.get("message") or "") for e in errs if isinstance(e, dict))[:200] if isinstance(errs, list) else ""
    return _status_reason("Cloudflare", status, msg)


def _lidarr(http):
    url, key = sonokeys.get("lidarr_url"), sonokeys.get("lidarr_api_key")
    if not (url and key):
        return None, "Fill in both the Lidarr address and its API key; they are tested together."
    from sonomill.ops import lidarr

    def call(method, u, k, body=None, timeout=TIMEOUT):
        status, text = http(method, u, {"X-Api-Key": k, "Accept": "application/json"})
        return status, _json(text)
    try:
        st = lidarr.Lidarr(url, key, http=call).status()
    except lidarr.LidarrError as e:
        return False, str(e)
    except OSError as e:
        return _unreachable("Lidarr", e)
    return True, "Lidarr %s answered%s." % (st.get("version") or "", ", with %d root folder%s" % (
        len(st["root_folders"]), "" if len(st["root_folders"]) == 1 else "s") if st.get("root_folders") else "")


def _backup(restic=None):
    from sonomill.ops import backup
    if not sonokeys.get("backup_password"):           # restic would make one here; the test must not change anything
        return None, "No backup password yet: the first nightly backup makes one, then this can be tested."
    run = restic or backup.restic
    try:
        r = run(["cat", "config"], timeout=60)
    except FileNotFoundError:
        return None, "restic isn't installed on this computer, so the backup can't be checked. Press Get it on System > Backups, then test again."
    except Exception as e:
        return False, "restic couldn't open it: %s" % (str(e)[:200] or type(e).__name__)
    if r.returncode == 0:
        return True, "restic opened the backup with this password."
    err = (r.stderr or "") + (r.stdout or "")
    low = err.lower()
    if "wrong password" in low or "no key found" in low:
        return False, "The backup password doesn't open the backup at this location."
    if r.returncode == 10 or "does not exist" in low or "unable to open config file" in low:
        return True, "The location answers and has no backup yet; the next nightly backup creates it there."
    return False, "restic couldn't open it: %s" % (" ".join(err.split())[:200] or "exit %d" % r.returncode)


def _heartbeat(http):
    try:
        status, _t = http("GET", sonokeys.get("heartbeat_url"))
    except OSError as e:
        return _unreachable("The check-in address", e)
    if 200 <= status < 300:
        return True, "The check-in address took a ping."
    return _status_reason("The check-in address", status)


def _alert(name, http):
    from sonomill.ops import health_alerts as ha
    url = sonokeys.get(name)
    title, text = "Test from Sonomill", "If you can read this, Sonomill's alerts reach you here."
    if name == "ntfy_url":
        headers, data = {"Title": title, "Priority": "low", "Tags": "white_check_mark"}, text.encode("utf-8")
        service = "ntfy"
    else:
        if ha.host_is(url, "discord.com", "discordapp.com"):
            body = {"content": "**%s**\n%s" % (title, text)}
        elif ha.host_is(url, "slack.com"):
            body = {"text": "*%s*\n%s" % (title, text)}
        else:
            body = {"title": title, "text": text, "level": "ok", "source": "sonomill"}
        headers, data, service = {"Content-Type": "application/json"}, json.dumps(body).encode("utf-8"), "The webhook"
    try:
        status, _t = http("POST", url, headers, data)
    except OSError as e:
        return _unreachable(service, e)
    if 200 <= status < 300:
        ha._record("ntfy" if name == "ntfy_url" else "webhook")       # Get started asks "did it arrive?" once one was sent
        return True, "%s took a test alert. Check that it arrived." % service
    return _status_reason(service, status)


TESTERS = {
    "musicbrainz_contact": _musicbrainz, "lastfm_api_key": _lastfm, "mal_client_id": _mal, "acoustid_key": _acoustid,
    "acoustid_user_key": _acoustid,
    "ai_api_key": _hosted_ai, "freellm_key": _freellm, "cloudflare_account_id": _cloudflare, "cloudflare_ai_token": _cloudflare,
    "lidarr_url": _lidarr, "lidarr_api_key": _lidarr, "heartbeat_url": _heartbeat,
    "backup_repository": None, "backup_password": None,
    "ntfy_url": lambda http: _alert("ntfy_url", http), "alert_webhook_url": lambda http: _alert("alert_webhook_url", http),
}


def run(name, http=None, restic=None, now=None):
    """Test one row with its saved value and record the result. -> {"ok": True|False|None, "why", "at"}."""
    if name not in TESTERS:
        raise KeyError(name)
    if name not in ("backup_repository", "backup_password") and not sonokeys.get(name):
        return {"ok": None, "why": "Nothing saved yet.", "at": int(now if now is not None else time.time())}
    try:
        if name in ("backup_repository", "backup_password"):
            ok, why = _backup(restic)
        else:
            ok, why = TESTERS[name](http or _http)
    except Exception as e:                                   # a tester bug must never take the Settings page down
        ok, why = None, "The test itself failed (%s); nothing is known about the key." % type(e).__name__
    return sonokeys.record_test(name, ok, why, at=now)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in TESTERS:
        print("usage: python -m sonomill.settings.keytest <%s>" % "|".join(TESTERS))
        return 2
    r = run(argv[0])
    print({True: "Works", False: "Not working", None: "Not tested"}[r["ok"]] + ": " + r["why"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
