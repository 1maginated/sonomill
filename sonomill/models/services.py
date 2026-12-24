r"""AI services in the order you choose (roadmap item 63, step 1, 21 Dec 2026).

One list of the language-model services Sonomill may use, and the order it tries them in, the way LiteLLM's router and
Open WebUI's connections do it. Before this, config.json "ai_backend" picked one service for every job, and the Hosted AI
key was only used when that one service was a hosted one.

config.json (all optional; with neither key the list is built from the old "ai_backend" / "ai_url", so nothing changes):

  "ai_services": {
    "local":   {"enabled": true, "app": "lmstudio"},                       LM Studio or Ollama on this PC (ai_host)
    "worker":  {"enabled": false},                                         LM Studio on the Worker laptop, through LM Link
    "hosted":  {"enabled": true, "url": "https://.../v1", "model": "gemini-3.5-flash-lite", "daily_limit": 500},
    "freellm": {"enabled": false}                                          a FreeLLMAPI gateway on this PC (port 31415)
  },
  "ai_order": {"default": ["local"], "genre": ["hosted", "local"]}

Each kind of service appears once. A job with its own order uses it; every other job uses "default". Services that are
switched off, not set up (hosted with no address), stopped for today or past their daily limit are skipped.

Keys: the hosted service uses the Hosted AI key (sonokeys "ai_api_key"), the gateway the FreeLLMAPI key; each key is sent
only to its own service's address (headers()).

Usage per UTC day (ai-usage.json next to config.json): calls counted per service; a refused key or a used-up allowance
stops that service until 00:00 UTC ("stop for today"), and the next service in the order takes over. "Too many requests"
(429) comes in two kinds (short_break): a used-up daily allowance stops the day too (Google's until its own day starts
again, _new_day), and a limit per minute only gives the service a short break, after which it is used again. A Test that
gets an answer ends a stop.

    python -m sonomill.models.services            the list, each job's order and today's use
"""
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import sonomill.settings  # noqa: F401  (puts the app folder on the import path)
import sonopaths  # noqa: E402
from sonomill.models import chatcall  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

KINDS = ("local", "worker", "hosted", "freellm")
LABELS = {
    "local": "This PC (LM Studio or Ollama)",
    "worker": "The Worker laptop (LM Studio through LM Link)",
    "hosted": "A hosted service (OpenAI-style address)",
    "freellm": "FreeLLMAPI gateway on this PC",
}
WHAT = {
    "local": "Runs on this computer. Nothing leaves it.",
    "worker": "Runs on the Worker laptop on your tailnet. Nothing leaves your machines.",
    "hosted": ("Google AI Studio (Gemini), OpenRouter, OpenAI or any service with an OpenAI-style address. What a job sends "
               "goes to that company. Free tiers change without notice."),
    "freellm": ("A gateway you run yourself that forwards to free cloud models (its own readme calls it personal use). What "
                "a job sends goes to those clouds. Never a default."),
}
# Services whose answers come from someone else's computer: they get a daily limit and "stop for today".
CLOUD = {"hosted", "freellm"}
KEYS = {"hosted": "ai_api_key", "freellm": "freellm_key"}
FREELLM_BASE = "http://127.0.0.1:31415/v1"
DAILY_LIMIT_DEFAULT = 500
DAILY_LIMIT_MAX = 100000

# The jobs that call a language model today, and what each one sends. Artist lookup and lyrics checks do not call one yet;
# they get a row when they do.
JOBS = {
    "genre": {"label": "Genre tagging",
              "sends": "Each new song's title, channel, YouTube tags, the start of its description and lyrics, and a few "
                       "audio numbers (tempo, loudness)."},
    "playlistbox": {"label": "Playlist box",
                    "sends": "What you type in the playlist box and the genre names in your library."},
    "names": {"label": "Playlist names",
              "sends": "For each of your own mixes: its top artists, genres, tempo range and why it was made. Never song "
                       "titles, and never another listener's mixes."},
    "ask": {"label": "Ask box",
            "sends": "Your question and the dashboard facts that answer it (job results, disk space, errors)."},
    "covers": {"label": "Cover checks (vision)",
               "sends": "The video thumbnail and the cover made from it. No title or file name."},
}

REFUSED = {401: "the service refused the key", 403: "the service refused the key",
           402: "the allowance is used up", 429: "the service says too many requests"}
# A 429 that means "come back tomorrow": Google's quotaId (GenerateRequestsPerDay...), Groq's "requests per day (RPD)",
# OpenRouter's "free-models-per-day", OpenAI's code for an account with nothing left. Google words the short limit and the
# daily one the same ("You exceeded your current quota, please check your plan and billing details") and gives a retry
# time of seconds with both, so only these words tell them apart.
_DAY_LIMIT = re.compile(r"per[ _-]?day|\bdaily\b|\b[rt]pd\b|insufficient_quota|insufficient credits", re.I)
_RETRY = (re.compile(r'"retryDelay"\s*:\s*"([\d.]+)s"'),
          re.compile(r"(?:retry|try again) (?:in|after) ((?:[\d.]+ ?(?:ms|h|m|s)[a-z]* ?)+)", re.I))
# How many a day, in the service's own words: Google's "quotaValue" next to a per-day quotaId, Groq's "(RPD): Limit 1000".
_DAY_VALUE = (re.compile(r'"quotaId"\s*:\s*"[^"]*PerDay[^"]*"(?:(?!"quotaId").)*?"quotaValue"\s*:\s*"(\d+)"', re.S),
              re.compile(r"\brequests per day \(RPD\): Limit (\d+)", re.I))
GOOGLE = "generativelanguage.googleapis.com"
BREAK_S = 60                  # a break when the service doesn't say how long; doubled each time it asks again in a row
BREAK_MAX_S = 3600            # a longer one is a used-up allowance, whatever it is called
_URL = re.compile(r"^https?://[^\s/?#@]+(/[^\s?#]*)?$")
_MODEL = re.compile(r"^[\w.:/@+-]{1,120}$")


# ---- config --------------------------------------------------------------------------------------------------------
def _config_path():
    return Path(os.environ.get("SONO_CONFIG") or sonopaths.CONFIG_FILE)


def _read():
    try:
        d = json.loads(_config_path().read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _legacy(raw):
    """The list and order an install had before step 1, from ai_backend / ai_url / ai_model."""
    b = str(raw.get("ai_backend") or "lmstudio").strip().lower()
    svc = {k: {"enabled": False} for k in KINDS}
    svc["local"]["app"] = b if b in ("lmstudio", "ollama") else "lmstudio"
    order = []
    if b in ("lmstudio", "ollama"):
        svc["local"]["enabled"] = True
        order = ["local"]
    elif b == "laptop":
        svc["worker"]["enabled"] = True
        order = ["worker"]
    elif b == "openai":
        url = str(raw.get("ai_url") or "").strip().rstrip("/")
        if url and not url.endswith("/v1"):                 # sonopaths.llm_base() added /v1 to ai_url
            url += "/v1"
        svc["hosted"].update(enabled=True, url=url, model=str(raw.get("ai_model") or "").strip())
        order = ["hosted"]
    return svc, {"default": order}


def _clean_service(kind, s):
    s = s if isinstance(s, dict) else {}
    out = {"enabled": bool(s.get("enabled"))}
    if kind == "local":
        out["app"] = s.get("app") if s.get("app") in ("lmstudio", "ollama") else "lmstudio"
    if kind == "hosted":
        url = str(s.get("url") or "").strip().rstrip("/")
        out["url"] = url if _URL.match(url) else ""
        m = str(s.get("model") or "").strip()
        out["model"] = m if _MODEL.match(m) else ""
    if kind in CLOUD:
        try:
            lim = int(s.get("daily_limit", DAILY_LIMIT_DEFAULT))
        except (TypeError, ValueError):
            lim = DAILY_LIMIT_DEFAULT
        out["daily_limit"] = max(0, min(lim, DAILY_LIMIT_MAX))
    return out


def _clean_order(lst):
    out = []
    for k in lst if isinstance(lst, list) else []:
        if k in KINDS and k not in out:
            out.append(k)
    return out


def load(raw=None):
    """{"services": {kind: {...}}, "order": {"default": [...], job: [...]}, "legacy": bool}, always every kind."""
    if raw is None:
        raw = _read()
        for k in ("ai_backend", "ai_url", "ai_model"):        # sonopaths.CFG also holds SONO_<KEY> (Docker sets these)
            if sonopaths.CFG.get(k):
                raw[k] = sonopaths.CFG[k]
    if not isinstance(raw.get("ai_services"), dict):
        svc, order = _legacy(raw)
        legacy = True
    else:
        svc = {k: raw["ai_services"].get(k) for k in KINDS}
        o = raw.get("ai_order") if isinstance(raw.get("ai_order"), dict) else {}
        order = dict(o)
        legacy = False
    services = {k: _clean_service(k, svc.get(k)) for k in KINDS}
    clean = {"default": _clean_order(order.get("default"))}
    for job in JOBS:
        lst = _clean_order(order.get(job))
        if lst:
            clean[job] = lst
    return {"services": services, "order": clean, "legacy": legacy}


def base(kind, conf=None):
    """The service's OpenAI-style base address ending in /v1, or "" when it isn't set up."""
    conf = conf or load()
    s = conf["services"][kind]
    if kind == "local":
        host = (sonopaths.CFG.get("ai_host") or "127.0.0.1").strip()
        return "http://%s:%d/v1" % (host, sonopaths.AI_PORTS.get(s.get("app"), 1234))
    if kind == "worker":
        return sonopaths.LAPTOP_LMS + "/v1"
    if kind == "freellm":
        return FREELLM_BASE
    return s.get("url") or ""                              # as the provider gives it (…/openai, …/api/v1, …/v1)


def usable(kind, conf=None):
    """(True, "") or (False, why) for a service that is on: off, not set up, or missing its key."""
    conf = conf or load()
    s = conf["services"][kind]
    if not s.get("enabled"):
        return False, "switched off"
    if not base(kind, conf):
        return False, "no address yet"
    if kind in KEYS:
        from sonomill.core import sonokeys
        if not sonokeys.get(KEYS[kind]):
            return False, "no key yet (Settings > Services and keys)"
    return True, ""


def order_for(job, conf=None):
    """The kinds a job tries, first to last, before today's stops: the job's own order or the default."""
    conf = conf or load()
    return list(conf["order"].get(job) or conf["order"]["default"])


def headers(kind, url, conf=None):
    """{"Authorization": "Bearer <key>"} for a call to a service's own address, else {}. A key never goes anywhere else."""
    if kind not in KEYS:
        return {}
    b = base(kind, conf).rstrip("/")
    u = str(url or "")
    if not b or not (u == b or u.startswith(b + "/")):
        return {}
    from sonomill.core import sonokeys
    key = sonokeys.get(KEYS[kind])
    return {"Authorization": "Bearer " + key} if key else {}


def hosted_bases(conf=None):
    """Base addresses of the cloud services that are in some job's order (for sonokeys.llm_headers and the key test)."""
    conf = conf or load()
    used = {k for lst in conf["order"].values() for k in lst}
    return {k: base(k, conf) for k in CLOUD if k in used and conf["services"][k].get("enabled") and base(k, conf)}


# ---- usage per UTC day ---------------------------------------------------------------------------------------------
def _today(now=None):
    return datetime.fromtimestamp(now if now is not None else time.time(), timezone.utc).strftime("%Y-%m-%d")


def usage_path():
    return _config_path().with_name("ai-usage.json")


def _load_usage():
    try:
        d = json.loads(usage_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_usage(d):
    p = usage_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    replace_retry(tmp, p)


def _day(d, now=None):
    """Today's block, dropping older days."""
    t = _today(now)
    if d.get("day") != t:
        at = now if now is not None else time.time()
        still = {k: v for k, v in (d.get("stopped") or {}).items() if float((v or {}).get("until") or 0) > at}
        d.clear()
        d.update({"day": t, "calls": {}, "stopped": still})
    d.setdefault("calls", {})
    d.setdefault("stopped", {})
    return d


def today(now=None):
    """{"day": "YYYY-MM-DD", "calls": {kind: n}, "stopped": {kind: {"why": ..., "t": ...}}}"""
    return _day(_load_usage(), now)


def count(kind, now=None):
    d = _day(_load_usage(), now)
    d["calls"][kind] = int(d["calls"].get(kind, 0)) + 1
    (d.get("breaks") or {}).pop(kind, None)              # it answers again
    _save_usage(d)
    return d["calls"][kind]


def stop_for_today(kind, why, now=None, until=None):
    """Stop a service until 00:00 UTC, or until the given time. Returns True the first time (so the caller sends one alert,
    not one per song)."""
    now = now if now is not None else time.time()
    d = _day(_load_usage(), now)
    first = not _stop(d, kind, now)
    if first:
        d["stopped"][kind] = {"why": str(why)[:200], "t": int(now)}
        if until:
            d["stopped"][kind]["until"] = int(until)
        _save_usage(d)
    return first


def _stop(d, kind, now):
    """The stop that holds now, or None."""
    st = d["stopped"].get(kind)
    return st if st and not (st.get("until") and st["until"] <= now) else None


def answers_again(kind, now=None):
    """The service just answered: a stop or a break is over."""
    d = _day(_load_usage(), now)
    if [part for part in ("stopped", "breaks") if (d.get(part) or {}).pop(kind, None)]:
        _save_usage(d)


def _new_day(address, now=None):
    """When a used-up daily allowance starts again, for a service that doesn't count UTC days, else None. Google's starts at
    midnight Pacific time, which is 07:00 UTC in summer and 08:00 UTC in winter: 08:00 is right or an hour late."""
    if GOOGLE not in str(address):
        return None
    t = datetime.fromtimestamp(now if now is not None else time.time(), timezone.utc)
    new = t.replace(hour=8, minute=0, second=0, microsecond=0)
    return (new if new > t else new + timedelta(days=1)).timestamp()


def used_up(e):
    """What to say for a "too many requests" answer that is no short break: today's allowance is gone, and how big it is
    when the service tells."""
    text = chatcall.error_text(e)
    n = next((m.group(1) for m in (p.search(text) for p in _DAY_VALUE) if m), "")
    return "today's allowance is used up" + (": the service allows %s request%s a day" % (n, "" if n == "1" else "s") if n else "")


def refusal(status):
    """The "stop for today" reason for an HTTP status from a cloud service, or None when a retry later today may work."""
    return REFUSED.get(int(status or 0))


def _said_wait(e):
    """Seconds the service asked to wait, from Retry-After or its own words, or None."""
    head = (getattr(e, "headers", None) or {}).get("Retry-After")
    if head:
        try:
            return max(0.0, float(head))
        except ValueError:
            try:
                return max(0.0, parsedate_to_datetime(head).timestamp() - time.time())
            except (TypeError, ValueError):
                pass
    text = chatcall.error_text(e)
    m = _RETRY[0].search(text)
    if m:
        return float(m.group(1))
    m = _RETRY[1].search(text)
    if not m:
        return None
    unit = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}
    return sum(float(n) * unit[u.lower()] for n, u in re.findall(r"(\d+(?:\.\d+)?) ?(ms|h|m|s)", m.group(1), re.I))


def short_break(e):
    """For a "too many requests" answer: the seconds to leave the service alone (0 = it didn't say), or None when today's
    allowance is used up."""
    if _DAY_LIMIT.search(chatcall.error_text(e)):
        return None
    wait = _said_wait(e)
    if wait is None:
        return 0
    return None if wait > BREAK_MAX_S else wait


def take_break(kind, seconds, now=None):
    """Leave a service alone for a while. -> how long. Asked again in a row, a break grows: a service that says how long gets
    that, then at least 1 minute, 2, 4 and so on; one that doesn't say gets 1 minute, 2, 4. The first two waits of a service
    that says how long stay under what a background job accepts (Chain's wait), so one early refusal doesn't end its run."""
    now = now if now is not None else time.time()
    d = _day(_load_usage(), now)
    b = d.setdefault("breaks", {})
    n = int((b.get(kind) or {}).get("n", 0)) + 1
    step = n - 1 if not seconds else n - 2
    least = BREAK_S * 2 ** min(step, 6) if step >= 0 else 0
    seconds = min(BREAK_MAX_S, max(least, seconds + 1))
    b[kind] = {"until": now + seconds, "n": n}
    _save_usage(d)
    return seconds


def on_break(kind, now=None):
    """Seconds left of a service's short break, 0 when it can be used."""
    now = now if now is not None else time.time()
    b = (today(now).get("breaks") or {}).get(kind) or {}
    return min(BREAK_MAX_S, max(0, float(b.get("until") or 0) - now))


def _about(seconds):
    if seconds < 90:
        return "%d seconds" % max(1, round(seconds))
    return "%d minutes" % round(seconds / 60)


def skip_today(kind, conf=None, now=None):
    """Why a service is skipped for the rest of today ("" when it isn't)."""
    if kind not in CLOUD:
        return ""
    conf = conf or load()
    d = today(now)
    st = _stop(d, kind, now if now is not None else time.time())
    if st:
        till = datetime.fromtimestamp(st["until"], sonopaths.TZ).strftime(" until %H:%M") if st.get("until") else " for today"
        return "stopped%s: %s" % (till, st.get("why", ""))
    lim = conf["services"][kind].get("daily_limit", DAILY_LIMIT_DEFAULT)
    if lim and int(d["calls"].get(kind, 0)) >= lim:
        return "today's %d calls are used (resets at 00:00 UTC)" % lim
    return ""


def chain(job, conf=None, now=None):
    """What a job should try, first to last: [{"kind", "label", "base", "model", "cloud"}]. Empty = no AI for this job now."""
    conf = conf or load()
    out = []
    for k in order_for(job, conf):
        ok, _why = usable(k, conf)
        if not ok or skip_today(k, conf, now):
            continue
        out.append({"kind": k, "label": LABELS[k], "base": base(k, conf),
                    "model": conf["services"][k].get("model", "") or ("auto" if k == "freellm" else ""),   # the gateway picks
                    "cloud": k in CLOUD})
    return out


# ---- using it in a job (step 2, 21 Dec 2026) ---------------------------------------------------------------------
class Chain:
    """Walks a job's order for one run. call(fn) runs fn(service) on the first service that is still in play, where
    service is a chain() entry plus "headers" (the service's own key, if any) and "model" (the hosted one's model, or
    pick_model(base) for this PC and the Worker, asked once). A cloud service that refuses the key or is used up is
    stopped for today (one alert, through alert(text)), and the next service answers the same request. One that says "too
    many requests" for the minute gets a short break: the next service answers until it is over. With nobody else to ask, a
    job that runs in the background waits for it (wait = the longest wait it accepts, in seconds); otherwise OnBreak. A
    service that doesn't answer is dropped for the rest of this run, as the tagger always did. A busy one (500 to 599), or
    fn raising NoAnswer, hands only this request to the next service; a cloud service that is busy BUSY_MAX times in a
    row is dropped for the run too. Returns fn's result. Raises the last busy answer when nobody answered this one but a
    service is still in play, or NoService once nothing is left."""

    BUSY_MAX = 3
    WAIT_TOTAL = 180                                 # seconds one run may spend waiting for breaks, all together

    def __init__(self, job, conf=None, pick_model=None, log=print, alert=None, now=None, wait=0, sleep=time.sleep):
        self.job, self.conf, self.log, self.alert, self.now = job, conf or load(), log, alert, now
        self.pick_model = pick_model
        self.left = chain(job, self.conf, now)
        self.used = []
        self.busy = {}                               # kind -> busy answers in a row
        self.wait, self.sleep, self.waited = wait, sleep, 0

    def __bool__(self):
        return bool(self.left)

    def first(self):
        return self.left[0]["label"] if self.left else ""

    def _ready(self, svc):
        if svc.get("model"):
            return True
        if svc["cloud"]:
            self.log("%s: no model name set in Settings > AI and Worker; skipped" % svc["label"])
            return False
        if self.pick_model is None:
            return True
        try:
            svc["model"] = self.pick_model(svc["base"])
            return True
        except Exception as e:                       # noqa: BLE001
            self.log("%s: no model to use (%s); skipped" % (svc["label"], e))
            return False

    def _drop(self, svc, why):
        if svc in self.left:
            self.left.remove(svc)
        nxt = self.first()
        self.log("%s %s%s" % (svc["label"], why, ("; %s takes over" % nxt) if nxt else "; no other service in the order"))

    def _busy(self, svc, e, passed):
        """This request goes to the next service; the service stays in play, unless it is a cloud one that keeps doing this."""
        k = svc["kind"]
        self.busy[k] = self.busy.get(k, 0) + 1
        why = "is busy (error %d)" % e.code if isinstance(e, urllib.error.HTTPError) else "gave no answer (%s)" % e
        if svc["cloud"] and self.busy[k] >= self.BUSY_MAX:
            self._drop(svc, "%s %d times in a row" % (why, self.busy[k]))
            return
        passed.append(k)
        nxt = next((s["label"] for s in self.left if s["kind"] not in passed), "")
        if nxt:
            self.log("%s %s; %s answers this one" % (svc["label"], why, nxt))

    def _break(self, svc, seconds, passed):
        """The service asked for fewer requests: a short break, and the next one answers until it is over."""
        k = svc["kind"]
        seconds = take_break(k, seconds, self.now)
        passed.append(k)
        nxt = next((s["label"] for s in self.left if s["kind"] not in passed), "")
        self.log("%s says too many requests; not asked for %s%s" % (
            svc["label"], _about(seconds), ("; %s answers until then" % nxt) if nxt else ""))

    def _wait_for_one(self, passed, resting):
        """Nobody else can answer: sit out the shortest break if this job may. -> True when a service can be asked again."""
        kind = min(resting, key=resting.get)
        s = resting[kind]
        if s > self.wait or self.waited + s > self.WAIT_TOTAL:
            return False
        self.log("waiting %s for %s" % (_about(s), LABELS[kind]))
        self.sleep(s)
        self.waited += s
        passed.remove(kind)
        return True

    def call(self, fn):
        passed, last = [], None                      # services that were busy for this request, and the last such error
        resting, sat_out = {}, set()                 # on a short break: kind -> seconds left; breaks this request waited for
        while True:
            svc = next((s for s in self.left if s["kind"] not in passed), None)
            if svc is None:
                if resting and last is None and self._wait_for_one(passed, resting):
                    sat_out.add(min(resting, key=resting.get))
                    resting = {}
                    continue
                break
            if not self._ready(svc):
                self._drop(svc, "can't be used this run")
                continue
            if svc["cloud"] and skip_today(svc["kind"], self.conf, self.now):
                self._drop(svc, "is done for today (%s)" % skip_today(svc["kind"], self.conf, self.now))
                continue
            left = on_break(svc["kind"], self.now) if svc["cloud"] and svc["kind"] not in sat_out else 0
            if left:
                resting[svc["kind"]] = left
                passed.append(svc["kind"])
                continue
            svc.setdefault("headers", headers(svc["kind"], svc["base"] + "/chat/completions", self.conf))
            try:
                out = fn(svc)
            except NoAnswer as e:
                last = e
                self._busy(svc, e, passed)
                continue
            except urllib.error.HTTPError as e:
                pause = short_break(e) if svc["cloud"] and e.code == 429 else None
                if pause is not None:
                    self._break(svc, pause, passed)
                    resting[svc["kind"]] = on_break(svc["kind"], self.now)
                    sat_out.discard(svc["kind"])
                    continue
                why = refusal(401 if chatcall.refused_key(e) else e.code) if svc["cloud"] else None
                if why:
                    spent = e.code == 429 and not chatcall.refused_key(e)
                    why = used_up(e) if spent else why
                    until = _new_day(svc["base"], self.now) if spent else None
                    if stop_for_today(svc["kind"], why, self.now, until) and self.alert:
                        self.alert("%s: %s stopped for today (%s). %s" % (
                            JOBS.get(self.job, {}).get("label", self.job), svc["label"], why,
                            ("%s answers instead." % self.left[1]["label"]) if len(self.left) > 1
                            else "Nothing else is in the order, so this job waits until tomorrow."))
                    self._drop(svc, "stopped for today (%s)" % why)
                    continue
                if svc["cloud"] and e.code == 404:      # wrong address or model name: no use trying it for every song
                    self._drop(svc, "says the address or model %s doesn't exist" % (svc.get("model") or ""))
                    continue
                if e.code >= 500:
                    last = e
                    self._busy(svc, e, passed)
                    continue
                raise                                   # a bad request about this one song: the caller decides
            except (OSError, ValueError, KeyError) as e:
                self._drop(svc, "didn't answer (%s)" % type(e).__name__)
                continue
            if svc["cloud"]:
                count(svc["kind"], self.now)
            self.busy.pop(svc["kind"], None)
            if svc["kind"] not in self.used:
                self.used.append(svc["kind"])
            return out
        if last is not None and self.left:
            raise last
        if resting:
            raise OnBreak("%s asked for a short break" % " and ".join(LABELS[k] for k in resting))
        raise NoService("no AI service left in the order for %s" % self.job)


class NoService(RuntimeError):
    pass


class OnBreak(NoService):
    """Nothing to ask now, but a service is back within the hour (short_break)."""


class NoAnswer(RuntimeError):
    """Raised by a job's fn when the service answered, but with nothing in it: the next one gets this request."""


# ---- changing it (Settings > AI models) ----------------------------------------------------------------------------
class Invalid(ValueError):
    pass


def _lock():
    try:
        from sonomill.core.config_lock import lock_config
        return lock_config(_config_path())
    except Exception:
        import contextlib
        return contextlib.nullcontext()


def _write(raw):
    p = _config_path()
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    replace_retry(tmp, p)


def _materialise(raw):
    """Write the list and order out the first time the owner changes either, starting from what is in use now."""
    conf = load(raw)
    raw["ai_services"] = conf["services"]
    raw["ai_order"] = conf["order"]
    return raw


def check_url(url):
    url = str(url or "").strip().rstrip("/")
    if url and not _URL.match(url):
        raise Invalid("The address must start with https:// (or http:// on your own network) and have no spaces.")
    return url


def check_model(model):
    model = str(model or "").strip()
    if model and not _MODEL.match(model):
        raise Invalid("A model name is letters, digits and . : / @ + - _ only, up to 120 characters.")
    return model


def save_service(kind, fields):
    """Change one service: enabled, and for hosted url/model, for cloud services daily_limit. Returns (before, after)."""
    if kind not in KINDS:
        raise Invalid("Unknown service.")
    fields = fields if isinstance(fields, dict) else {}
    with _lock():
        raw = _materialise(_read())
        before = dict(raw["ai_services"][kind])
        s = dict(before)
        if "enabled" in fields:
            s["enabled"] = bool(fields["enabled"])
        if kind == "local" and "app" in fields:
            if fields["app"] not in ("lmstudio", "ollama"):
                raise Invalid("Pick LM Studio or Ollama.")
            s["app"] = fields["app"]
        if kind == "hosted":
            if "url" in fields:
                s["url"] = check_url(fields["url"])
            if "model" in fields:
                s["model"] = check_model(fields["model"])
            if s.get("enabled") and not s.get("url"):
                raise Invalid("Add the service's address before switching it on.")
        if kind in CLOUD and "daily_limit" in fields:
            try:
                lim = int(fields["daily_limit"])
            except (TypeError, ValueError):
                raise Invalid("The daily limit is a whole number.")
            if not 0 <= lim <= DAILY_LIMIT_MAX:
                raise Invalid("The daily limit is between 0 (no limit) and %d." % DAILY_LIMIT_MAX)
            s["daily_limit"] = lim
        raw["ai_services"][kind] = _clean_service(kind, s)
        _write(raw)
        return before, raw["ai_services"][kind]


def set_order(job, kinds):
    """Set the default order (job "default") or a job's own order; an empty list for a job means "use the default"."""
    if job != "default" and job not in JOBS:
        raise Invalid("Unknown job.")
    if not isinstance(kinds, list) or any(k not in KINDS for k in kinds):
        raise Invalid("Unknown service in the order.")
    lst = _clean_order(kinds)
    with _lock():
        raw = _materialise(_read())
        if job == "default" or lst:
            raw["ai_order"][job] = lst
        else:
            raw["ai_order"].pop(job, None)
        _write(raw)
    return lst


# ---- test ----------------------------------------------------------------------------------------------------------
UA = "Sonomill-ai-services"


def _http(method, url, headers=None, timeout=15, data=None):        # replaced in tests
    h = dict({"User-Agent": UA}, **({"Content-Type": "application/json"} if data else {}), **(headers or {}))
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read(200_000).decode("utf-8", "replace")
        except Exception:
            return e.code, ""


def _say(text):
    """The service's own words in an error reply ("" when it gave none)."""
    try:
        d = json.loads(text)
    except (TypeError, ValueError):
        return ""
    if isinstance(d, list):                                             # Google's errors come as a list
        d = d[0] if d and isinstance(d[0], dict) else {}
    e = d.get("error") if isinstance(d, dict) else ""
    msg = (e.get("message") if isinstance(e, dict) else e) or (d.get("message") if isinstance(d, dict) else "") or ""
    return str(msg).strip()[:200]


def _test_model(b, model, head, http):
    """One very short question to the hosted model: a service can list a model it no longer answers with (Google does for
    accounts that never used it). (ok, sentence); ok None = busy, so nothing is known yet."""
    url = b.rstrip("/") + "/chat/completions"

    def post(body):
        status, text = http("POST", url, head, data=json.dumps(body).encode("utf-8"), timeout=30)
        if status != 200:
            raise urllib.error.HTTPError(url, status, "", {}, io.BytesIO(text.encode("utf-8")))
        return json.loads(text)
    try:
        d = chatcall.send(post, {"model": model, "temperature": 0, "max_tokens": 50, "reasoning_effort": "none",
                                 "messages": [{"role": "user", "content": "Answer with the word ok."}]}, b, cloud=True)
        said = (((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    except urllib.error.HTTPError as e:
        why = _say(chatcall.error_text(e))
        why = (": " + why) if why else "."
        if e.code == 404:
            return False, "The key works, but the service doesn't answer with %s; pick another model name%s" % (model, why)
        if e.code >= 500:
            return None, "The key works, but %s is busy (error %d). Try again in a few minutes." % (model, e.code)
        pause = short_break(e) if e.code == 429 else None
        if pause is not None:
            return None, "The key works, but the service wants fewer requests a minute. Try again in %s." % (
                _about(pause or BREAK_S))
        if e.code == 429:
            return False, "The key works, but %s." % used_up(e)
        return False, "%s: %s%s" % (model, REFUSED.get(e.code) or "answered with error %d" % e.code, why)
    except OSError:
        return None, "The key works, but %s took too long to answer a test question." % model
    except (ValueError, KeyError, AttributeError, IndexError):
        said = ""
    if not said:
        return False, "The key works, but %s answered a test question with nothing." % model
    return True, "%s answered a test question." % model


def test(kind, conf=None, http=None):
    """One small call (GET <base>/models) with the service's own key, then for the hosted service one very short question
    to its model. (ok, message); ok None = could not be tried."""
    if kind not in KINDS:
        return None, "Unknown service."
    conf = conf or load()
    b = base(kind, conf)
    if not b:
        return None, "Add the service's address first."
    if kind in KEYS:
        from sonomill.core import sonokeys
        if not sonokeys.get(KEYS[kind]):
            return None, ("Add the service's key first." if kind == "hosted" else
                          "Add the FreeLLMAPI key in Settings > Services and keys first.")
    url = b.rstrip("/") + "/models"
    try:
        status, text = (http or _http)("GET", url, headers(kind, url, conf))
    except OSError:
        return False, "%s didn't answer at %s." % (LABELS[kind], b)
    try:
        d = json.loads(text)
    except (TypeError, ValueError):
        d = None
    if status == 200 and isinstance(d, dict) and isinstance(d.get("data"), list):
        n = len(d["data"])
        model = conf["services"][kind].get("model")
        ids = {str(m.get("id", "")).split("/")[-1] for m in d["data"] if isinstance(m, dict)}
        tail = ""
        if model and ids and model.split("/")[-1] not in ids:
            tail = " It doesn't list %s; check the model name." % model
        works = "Works: answered and lists %d model%s.%s" % (n, "" if n == 1 else "s", tail)
        if kind != "hosted" or not model:
            return True, works
        ok, said = _test_model(b, model, headers(kind, b.rstrip("/") + "/chat/completions", conf), http or _http)
        if ok:
            answers_again(kind)
        return ok, (works + " " + said) if ok else said + tail
    msg = _say(text)
    why = REFUSED.get(status) or "answered with error %d" % status
    return False, "%s: %s%s" % (LABELS[kind], why, (": " + msg) if msg else ".")


# ---- the page ------------------------------------------------------------------------------------------------------
def _key_state(kind):
    """Whether the service's key is saved, for the page: {"set", "env"}, or None for a service without a key. No part of the
    key: the panel's answer is cached and doesn't know who is asking."""
    if kind not in KEYS:
        return None
    from sonomill.core import sonokeys
    value, source = sonokeys.lookup(KEYS[kind])
    return {"set": bool(value), "env": source == "env"}


def status(conf=None, now=None):
    conf = conf or load()
    d = today(now)
    rows = []
    for k in KINDS:
        s = conf["services"][k]
        ok, why = usable(k, conf)
        rows.append({"kind": k, "label": LABELS[k], "what": WHAT[k], "cloud": k in CLOUD, "enabled": s.get("enabled", False),
                     "app": s.get("app"), "url": s.get("url", ""), "model": s.get("model", ""),
                     "daily_limit": s.get("daily_limit"), "address": base(k, conf), "ready": ok, "why_not": why,
                     "calls_today": int(d["calls"].get(k, 0)), "skip_today": skip_today(k, conf, now),
                     "on_break": _about(on_break(k, now)) if k in CLOUD and on_break(k, now) else "", "key": _key_state(k)})
    jobs = [{"id": j, "label": v["label"], "sends": v["sends"], "own": j in conf["order"],
             "order": order_for(j, conf), "now": [c["kind"] for c in chain(j, conf, now)]} for j, v in JOBS.items()]
    return {"services": rows, "default": conf["order"]["default"], "jobs": jobs, "legacy": conf["legacy"]}


def main(argv=None, out=print):
    st = status()
    for r in st["services"]:
        out("%-8s %-3s %s%s%s" % (r["kind"], "on" if r["enabled"] else "off", r["address"] or "-",
                                  "  (%s)" % r["why_not"] if r["enabled"] and not r["ready"] else "",
                                  "  [%s]" % r["skip_today"] if r["skip_today"] else ""))
    out("default order: %s" % (", ".join(st["default"]) or "none"))
    for j in st["jobs"]:
        out("%-12s %s%s" % (j["id"], ", ".join(j["order"]) or "none", "" if j["own"] else "  (default)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
