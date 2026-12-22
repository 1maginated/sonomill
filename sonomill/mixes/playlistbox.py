r"""playlistbox.py (30 Nov 2026, section B #18): the "describe a playlist you want" box.

    python -m sonomill.mixes.playlistbox "high-energy Brazilian funk for a 30-minute run: fast percussion, punchy bass, no lyrics"  dry run for the owner: shows the recipe and the songs
    python -m sonomill.mixes.playlistbox "late night lo-fi to study" --user u2 --scope mine --n 25
    python -m sonomill.mixes.playlistbox "..." --apply                                    also writes the playlist "[Box] <title>" to Navidrome

Design (docs: /mnt/project-files/reports/Next day recs and playlist box.md; skill sonomill-recommendations-ai):
  1. A small local model (any OpenAI-compatible URL; LM Studio here) turns the request into a JSON RECIPE: a one-line
     interpretation, a short title, genres chosen only from tags that exist in the library, moods, an energy range,
     seed artists and 1-3 short English sound descriptions. It never picks songs, so it can't invent one.
     World knowledge: small models can miss niche references. Names in the request (capitalised phrases, plus any the model
     marks as unknown) are looked up on Wikipedia (only those names are sent, never the whole request), or the request is
     sent to the bigger model on the laptop helper ("knowledge": "big_model").
  2. Scope comes first: "mine" = the listener's liked songs and their own playlists; "server" = every song in the
     libraries that listener can open in Navidrome.
  3. Ordinary code finds tracks: AudioMuse-AI's CLAP text-to-sound search (a separate AGPL service, called over HTTP by
     audiomuse_client.py) for each sound description, plus genre-tag overlap and seed artists, from a pool about 25x the
     playlist length. Scores are combined, then capped per artist and de-duplicated.
  4. Optional (off by default): the model sees ~50 numbered finalists and returns numbers only.
  5. Repairs: bad JSON or a model that is down -> a keyword recipe; too few songs -> one relaxed retry -> a direct sound
     search on the listener's own words -> tag/keyword matches -> liked songs. It never returns an empty playlist while
     the scope has songs.
Writes: nothing without --apply (CLI) or the Save button (dashboard). Then only a playlist named "[Box] ..." owned by that
listener: created by the service admin and handed to the listener (nd_admin.set_owner), or replaced in place if that
listener already has a [Box] playlist with the same name. No music file, tag or database row is written.
Settings: the "playlist_box" block of dashboard\config.json (see DEFAULTS); env SONO_PLAYLIST_BOX_ENABLED=0/1 wins.
AI order (21 Dec 2026, roadmap 63 step 3): when Settings > AI models puts a cloud service in the box's order, the box asks
the services in that order (ai_order, ask_in_order); "this PC" and "the Worker" there still mean the box's own two
models. Without a cloud service in its order, the box works exactly as before.
"""
import argparse, json, os, random, re, sys, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from pathlib import Path

import sonomill.mixes  # noqa: F401,E402  (puts the app folder, where sonopaths.py lives, on the import path)

import sonopaths as _sp  # noqa: E402

CONFIG_FILE = _sp.NAV / "dashboard" / "config.json"      # tests point this at a temp file
PREFIX = "[Box] "
DEFAULTS = {
    "enabled": False,                                     # dashboard switch; heavy features are off until switched on
    "model_url": "http://127.0.0.1:1234/v1",              # any OpenAI-compatible endpoint (LM Studio, Ollama, llama.cpp)
    "model": "qwen/qwen3.5-4b",                           # small and quick on CPU; any loaded model name works
    "big_model_url": _sp.LAPTOP_LMS + "/v1",              # the laptop helper's bigger model
    "big_model": "gemma-4-26b-a4b-it-qat@q4_k_xl",
    "knowledge": "wikipedia",                             # wikipedia | big_model | off
    "audiomuse_url": "http://127.0.0.1:8010",
    "length": 30,
    "per_artist": 3,
    "pool_factor": 25,
    "rerank": False,                                      # step 4: the model orders ~50 finalists by number
    "model_timeout": 180,
}
GENRES_IN_PROMPT = 80                                     # prompt reading costs seconds on a CPU
MOODS = ["energetic", "intense", "aggressive", "hype", "happy", "uplifting", "romantic", "chill", "calm", "relaxed",
         "dreamy", "melancholic", "sad", "dark", "epic", "triumphant", "playful", "nostalgic", "focus", "party"]
_cache = {"t": -1e9, "v": None}
_STOP = {"i", "a", "an", "the", "music", "songs", "song", "playlist", "some", "something", "me", "my", "for", "to", "of",
         "and", "or", "with", "like", "in", "on", "at", "while", "when", "that", "this", "please", "make", "give", "want",
         "need", "play", "vibes", "vibe", "stuff", "tracks", "mix", "read", "reading", "listen", "it", "is", "be", "from",
         "about", "get", "something", "kind", "sort", "really", "very", "more", "less", "but", "no", "not"}


# ----------------------------------------------------------------------------------------------------------- settings
def _as_bool(v, default):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return True if s in ("1", "true", "on", "yes") else False if s in ("0", "false", "off", "no") else default


def settings(refresh=False):
    """DEFAULTS, then config.json "playlist_box", then SONO_PLAYLIST_BOX_ENABLED. Never raises; unknown keys are ignored."""
    now = time.monotonic()
    if not refresh and _cache["v"] is not None and now - _cache["t"] < 30:
        return dict(_cache["v"])
    try:
        with open(CONFIG_FILE, encoding="utf-8-sig") as f:
            blk = json.load(f).get("playlist_box") or {}
        blk = blk if isinstance(blk, dict) else {}
    except Exception:
        blk = {}
    s = dict(DEFAULTS)
    for k, v in blk.items():
        if k not in DEFAULTS:
            continue
        d = DEFAULTS[k]
        if isinstance(d, bool):
            s[k] = _as_bool(v, d)
        elif isinstance(d, int):
            try:
                s[k] = int(v)
            except (TypeError, ValueError):
                pass
        elif isinstance(v, str) and v.strip():
            s[k] = v.strip()
    env = os.environ.get("SONO_PLAYLIST_BOX_ENABLED")
    if env is not None:
        s["enabled"] = _as_bool(env, s["enabled"])
    if s["knowledge"] not in ("wikipedia", "big_model", "off"):
        s["knowledge"] = "wikipedia"
    s["length"] = max(5, min(100, s["length"]))
    s["per_artist"] = max(1, min(10, s["per_artist"]))
    s["pool_factor"] = max(5, min(60, s["pool_factor"]))
    _cache.update(t=now, v=dict(s))
    return s


# ------------------------------------------------------------------------------------------------------------ helpers
def norm(s):
    """Lower case, no accents, no punctuation, single spaces: for matching names and titles."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


def song_key(artist, title):
    """Same song in two libraries (or a re-upload): artist + title with bracketed extras like (Official Video) removed."""
    t = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", str(title or ""))
    return norm(artist) + "|" + norm(t)


def genres_of(tags_json, genre_col=""):
    """Genre names from media_file.tags ({"genre": [{"value": ...}]}) plus the plain genre column."""
    out = []
    try:
        for g in (json.loads(tags_json or "{}") or {}).get("genre") or []:
            v = g.get("value") if isinstance(g, dict) else g
            if v:
                out.append(str(v))
    except (ValueError, TypeError, AttributeError):
        pass
    for v in re.split(r"[;,/]", genre_col or ""):
        if v.strip():
            out.append(v.strip())
    seen, res = set(), []
    for g in out:
        if norm(g) and norm(g) not in seen:
            seen.add(norm(g))
            res.append(g)
    return res


# -------------------------------------------------------------------------------------------------------------- scope
def load_scope(uid, scope, con=None):
    """-> list of song dicts {id, title, artist, album, genres, year, key} the listener can play, in the chosen scope.
    "server": every song in the libraries the listener can open (Navidrome user_library; their own library if that table
    says nothing). "mine": their starred songs and the songs in playlists they own, limited to those same libraries."""
    from sonomill.core import ndread
    from sonomill.core import users
    con = con or ndread.connect()
    nd = users.nd_user_id(uid, con)
    libs = []
    if nd:
        try:
            libs = [r[0] for r in con.execute("select library_id from user_library where user_id = ?", (nd,))]
        except Exception:
            libs = []
    libs = libs or [x for x in ndread.library_ids(uid, con) if x != -1]
    if not libs:
        return []
    marks = ",".join("?" * len(libs))
    rows = con.execute("select id, title, artist, album, tags, genre, year from media_file where library_id in (%s) "
                       "and coalesce(missing, 0) = 0" % marks, libs).fetchall()
    songs = [{"id": r[0], "title": r[1] or "", "artist": r[2] or "", "album": r[3] or "", "genres": genres_of(r[4], r[5]),
              "year": r[6] or 0, "key": song_key(r[2], r[1])} for r in rows]
    if scope != "mine":
        return songs
    if not nd:
        return []
    mine = {r[0] for r in con.execute("select item_id from annotation where user_id = ? and item_type = 'media_file' "
                                      "and starred = 1", (nd,))}
    mine |= {r[0] for r in con.execute("select t.media_file_id from playlist_tracks t join playlist p on p.id = t.playlist_id "
                                       "where p.owner_id = ? and p.name not like ?", (nd, PREFIX + "%"))}
    return [s for s in songs if s["id"] in mine]


def vocab(songs, limit=150):
    """The most common genre tags in scope, most common first."""
    count, label = {}, {}
    for s in songs:
        for g in s["genres"]:
            k = norm(g)
            count[k] = count.get(k, 0) + 1
            label.setdefault(k, g)
    return [label[k] for k, _ in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]


# -------------------------------------------------------------------------------------------------------- the recipe
INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "interpretation": {"type": "string"},
        "title": {"type": "string"},
        "genres": {"type": "array", "items": {"type": "string"}},
        "moods": {"type": "array", "items": {"type": "string"}},
        "energy_min": {"type": "number"},
        "energy_max": {"type": "number"},
        "seed_artists": {"type": "array", "items": {"type": "string"}},
        "sound_descriptions": {"type": "array", "items": {"type": "string"}},
        "avoid_genres": {"type": "array", "items": {"type": "string"}},
        "unknown_names": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["interpretation", "title", "genres", "moods", "energy_min", "energy_max", "sound_descriptions"],
}


def candidate_names(text):
    """Proper names worth a lookup: runs of Capitalised words and quoted phrases.
    The first word of the request counts only when it is part of a longer run. Lower-case requests yield nothing here;
    the model's unknown_names covers those."""
    out = [m.strip() for m in re.findall(r"[\"“']([^\"”']{3,60})[\"”']", text)]
    quoted = list(out)
    words = re.findall(r"[A-Za-z0-9][\w'’.-]*", text)
    run, runs = [], []
    small = {"of", "on", "the", "no", "in", "and", "de", "da", "to"}
    for i, w in enumerate(words):
        if w[0].isupper() or (run and w.lower() in small and i + 1 < len(words) and words[i + 1][:1].isupper()):
            run.append((i, w))
        else:
            if run:
                runs.append(run)
            run = []
    if run:
        runs.append(run)
    for r in runs:
        while r and r[-1][1].lower() in small:
            r.pop()
        if not r:
            continue
        if r[0][0] == 0 and len(r) == 1:
            continue                                   # "Music to ..." : a capital only because it starts the sentence
        if r[0][0] == 0 and r[0][1].lower() in _STOP:
            r = r[1:]
        phrase = " ".join(w for _, w in r)
        if len(phrase) >= 3 and phrase.lower() not in _STOP and not any(norm(phrase) in norm(q) for q in quoted):
            out.append(phrase)
    seen, res = set(), []
    for n in out:
        if norm(n) and norm(n) not in seen:
            seen.add(norm(n))
            res.append(n)
    return res[:3]


def _llm_headers(full_url):
    from sonomill.core import sonokeys          # 2 Dec 2026: the installer's hosted-AI key, sent only to the configured ai_url
    return dict(sonokeys.llm_headers(full_url), **{"Content-Type": "application/json"})


def _ua():
    from sonomill.core import sonokeys          # 2 Dec 2026: Wikipedia asks for a contact in the User-Agent; this install's own, never a built-in one
    return sonokeys.user_agent("playlist-box")


def wikipedia_context(names, timeout=8, fetch=None):
    """{name: one-paragraph summary} from English Wikipedia (opensearch, then the page summary). Only the names are sent.
    fetch(url) -> dict is injectable for tests. Missing pages and network errors are skipped."""
    fetch = fetch or (lambda u: json.load(urllib.request.urlopen(urllib.request.Request(
        u, headers={"User-Agent": _ua()}), timeout=timeout)))
    out = {}
    for n in names[:2]:
        try:
            hits = fetch("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
                {"action": "opensearch", "search": n, "limit": 1, "namespace": 0, "format": "json"}))
            title = hits[1][0] if hits and len(hits) > 1 and hits[1] else None
            if not title:
                continue
            page = fetch("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_")))
            ext = str(page.get("extract") or "").strip()
            if ext:
                out[n] = (title + ": " + ext)[:700]
        except Exception:
            continue
    return out


def _system_prompt(genres):
    return ("You turn a listener's playlist request into a search recipe for a music library. You never name songs.\n"
            "Reply with compact JSON only (no spaces or line breaks), matching the schema. Rules:\n"
            "- interpretation: one line on what the request is about and the feel that implies. Use the background to work "
            "out the theme without assuming a genre, e.g. 'a rainy late-night drive: calm, reflective, steady mid tempo, "
            "warm and spacious sound'.\n"
            "- title: a short playlist title, at most 5 words.\n"
            "- genres: up to 6, copied EXACTLY from this list of genres that exist in the library: %s\n"
            "- moods: up to 4 from: %s\n"
            "- energy_min, energy_max: 0 to 1 (0 = very calm, 1 = very intense).\n"
            "- seed_artists: up to 3 well-known artists that fit, or none.\n"
            "- sound_descriptions: 1 to 3 short ENGLISH phrases describing how the music SOUNDS (instruments, tempo, "
            "vocals, production) without naming a genre, e.g. 'soft piano and warm strings at a slow tempo' or "
            "'fast punchy drums with bright synths'.\n"
            "- avoid_genres: genres from the list that clearly do not fit, or none.\n"
            "- unknown_names: names or titles in the request you do not recognise for sure (shows, games, people).\n"
            % (json.dumps(genres[:GENRES_IN_PROMPT], ensure_ascii=False), ", ".join(MOODS)))


def _strip_think(s):
    return re.sub(r"<think>.*?</think>", "", s or "", flags=re.S).strip()


def _first_json(s):
    s = _strip_think(s)
    s = re.sub(r"^```(?:json)?|```$", "", s.strip(), flags=re.M).strip()
    try:
        return json.loads(s)
    except ValueError:
        m = re.search(r"\{.*\}", s, flags=re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                return None
    return None


def chat_json(url, model, system, user, schema=INTENT_SCHEMA, timeout=180, max_tokens=700, strict=False, headers=None,
              cloud=False):
    """One chat call to an OpenAI-compatible server with the reply forced to JSON (json_schema), thinking off.
    Returns the parsed object or None. What a server refuses is left out and asked again (sonomill/models/chatcall.py); a
    reply that isn't JSON gets one more try without response_format, thinking still off. cloud: a hosted service answers.
    strict (21 Dec 2026, roadmap 63 step 3): an HTTP error, a server that doesn't answer or a reply that isn't JSON is
    raised instead of returning None, so sonomill.models.services.Chain can stop a refused key and try the next service.
    headers: the service's own key (Chain gives it), added to the usual ones."""
    body = {"model": model, "temperature": 0.2, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "recipe", "strict": False, "schema": schema}},
            # thinking off: LM Studio honours reasoning_effort "none" (measured 30 Nov 2026: 679 thinking tokens and an
            # empty answer without it, 0 with it); llama.cpp/vLLM read chat_template_kwargs; Google refuses that one
            "reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}
    from sonomill.models import chatcall

    def post(b):
        req = urllib.request.Request(url.rstrip("/") + "/chat/completions", data=json.dumps(b).encode("utf-8"),
                                     headers=dict(_llm_headers(url.rstrip("/") + "/chat/completions"), **(headers or {})))
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    for attempt in (0, 1):
        if attempt:
            body.pop("response_format", None)
        try:
            j = chatcall.send(post, body, url, cloud)
            obj = _first_json(j["choices"][0]["message"].get("content") or "")
            if isinstance(obj, (dict, list)):
                return obj
            if strict:
                raise ValueError("the reply was not JSON")
        except Exception:
            if strict:
                raise
            return None
    return None


# ---- the AI order (21 Dec 2026, roadmap 63 step 3) --------------------------------------------------------------------
def _alert(text):
    try:
        from sonomill.ops import health_alerts
        health_alerts.send(health_alerts.targets(), "Sonomill: playlist box switched AI service", text, "warn")
    except Exception:                                # no alert targets, offline: the log line is enough
        pass


def ai_order(cfg, log=lambda s: None):
    """The services the playlist box tries, from Settings > AI models, or None for the box's own two models as before.
    Only when the box's order (its own, or the default) has a cloud service in it does the order take over; then "this PC"
    is the box's everyday model (model_url, model) and "the Worker" its bigger one (big_model_url, big_model), so the
    models picked for the box stay its own. A cloud service that refuses its key or is used up stops for today and the
    next one answers (services.Chain)."""
    try:
        from sonomill.models import services as S
        conf = S.load()
        if not any(k in S.CLOUD for k in S.order_for("playlistbox", conf)):
            return None
        ch = S.Chain("playlistbox", conf=conf, log=log, alert=_alert)
    except Exception:
        return None
    for e in ch.left:
        if e["kind"] == "local":
            e.update(base=cfg["model_url"].rstrip("/"), model=cfg["model"])
        elif e["kind"] == "worker":
            e.update(base=cfg["big_model_url"].rstrip("/"), model=cfg["big_model"])
    return ch if ch else None


def ask_in_order(ch, chat, system, user, schema, timeout, log=lambda s: None):
    """One question through the order. -> the parsed reply, or None when no service gave one (the box then repairs)."""
    from sonomill.models import services as S

    def one(svc):
        if chat is chat_json:
            obj = chat_json(svc["base"], svc["model"], system, user, schema, timeout, strict=True,
                            headers=svc.get("headers"), cloud=svc.get("cloud", False))
        else:                                        # tests and callers that bring their own chat function
            obj = chat(svc["base"], svc["model"], system, user, schema, timeout)
            if obj is None:
                raise ValueError("no answer")
        if svc["kind"] == "worker":
            _mark_worker(svc["base"], svc["model"])
        return obj
    try:
        return ch.call(one)
    except S.NoService:
        log("no AI service in the order answered")
        return None
    except urllib.error.HTTPError as e:
        log("the AI service %s (HTTP %d)" % ("is busy" if e.code >= 500 else "refused this request", e.code))
        return None


def _match_list(items, allowed, limit):
    """Keep items that match an allowed label (exact after norm, else one contains the other); return allowed labels."""
    amap = {norm(a): a for a in allowed}
    out = []
    for it in items if isinstance(items, list) else []:
        k = norm(it)
        if not k:
            continue
        hit = amap.get(k)
        if not hit:
            close = [a for nk, a in amap.items() if (k in nk or nk in k) and min(len(k), len(nk)) >= 3]
            hit = min(close, key=len) if close else None
        if hit and hit not in out:
            out.append(hit)
    return out[:limit]


def _num(v, d):
    try:
        return max(0.0, min(1.0, float(v)))
    except (TypeError, ValueError):
        return d


def repair_intent(obj, request, genres):
    """Make whatever the model sent safe to use: known genres/moods only, numbers clamped, at least one English sound
    description (the request itself when there is none), a title. A non-dict becomes the keyword recipe."""
    if not isinstance(obj, dict):
        return keyword_intent(request, genres)
    lo, hi = _num(obj.get("energy_min"), 0.0), _num(obj.get("energy_max"), 1.0)
    if lo > hi:
        lo, hi = hi, lo
    descs = [re.sub(r"\s+", " ", str(d)).strip()[:160] for d in (obj.get("sound_descriptions") or []) if str(d).strip()]
    seeds = [str(a).strip()[:60] for a in (obj.get("seed_artists") or []) if str(a).strip()][:3]
    title = re.sub(r"[\x00-\x1f\[\]<>\\/:*?\"|]+", " ", str(obj.get("title") or "")).strip()
    return {
        "interpretation": re.sub(r"\s+", " ", str(obj.get("interpretation") or "")).strip()[:300] or request[:300],
        "title": " ".join(title.split()[:6])[:48] or _title_from(request),
        "genres": _match_list(obj.get("genres"), genres, 6),
        "moods": _match_list(obj.get("moods"), MOODS, 4),
        "energy_min": lo, "energy_max": hi,
        "seed_artists": seeds,
        "sound_descriptions": (descs or [request[:160]])[:3],
        "avoid_genres": _match_list(obj.get("avoid_genres"), genres, 6),
        "unknown_names": [str(n).strip()[:60] for n in (obj.get("unknown_names") or []) if str(n).strip()][:3],
        "source": "model",
    }


def _title_from(request):
    words = [w for w in re.findall(r"[\w'’-]+", request) if w.lower() not in _STOP][:5]
    return (" ".join(words) or "My mix")[:48].title()


def keyword_intent(request, genres):
    """The recipe without a model: genres whose name appears in the request, moods likewise, the words as the sound."""
    n = " " + norm(request) + " "
    tight = n.replace(" ", "")
    g = [x for x in genres if norm(x) and norm(x) not in _STOP and (" " + norm(x) + " " in n or (len(norm(x)) > 3 and norm(x).replace(" ", "") in tight))][:6]
    m = [x for x in MOODS if " " + x + " " in n][:4]
    return {"interpretation": request[:300], "title": _title_from(request), "genres": g, "moods": m,
            "energy_min": 0.0, "energy_max": 1.0, "seed_artists": [], "sound_descriptions": [request[:160]],
            "avoid_genres": [], "unknown_names": [], "source": "keywords"}


def _mark_worker(url, model):
    """14 Dec 2026: the laptop's LM Studio loads the bigger model on demand; note it so worker_free.py unloads it when the
    laptop is paused, busy or unused. Only for the Worker computer's address. Never raises."""
    try:
        from sonomill.worker import switch as LS
        from sonomill.worker import free as worker_free
        if LS.configured() and LS.is_laptop(url):
            worker_free.mark("lms", name=model, url=url)
    except Exception:
        pass


def make_intent(request, genres, cfg, chat=chat_json, wiki=wikipedia_context, log=lambda s: None):
    """Request -> repaired recipe dict (+ "context": the background used). Two model calls at most: the second only when
    there are names to look up. Never raises."""
    names = candidate_names(request) if cfg["knowledge"] != "off" else []
    url, model = cfg["model_url"], cfg["model"]
    if names and cfg["knowledge"] == "big_model":
        url, model = cfg["big_model_url"], cfg["big_model"]
        log("names %s: asking the bigger model" % names)
    context = {}
    if names and cfg["knowledge"] == "wikipedia":
        context = wiki(names)
        log("wikipedia: %d of %d names found" % (len(context), len(names)))
    system = _system_prompt(genres)
    order = cfg.get("_order") if "_order" in cfg else ai_order(cfg, log)

    def ask(u, m, ctx):
        bg = ("Background (from Wikipedia):\n" + "\n".join("- " + v for v in ctx.values()) + "\n\n") if ctx else ""
        if order is not None:                         # Settings > AI models decides who answers (roadmap 63)
            return ask_in_order(order, chat, system, bg + "Request: " + request, INTENT_SCHEMA, cfg["model_timeout"], log)
        return chat(u, m, system, bg + "Request: " + request, INTENT_SCHEMA, cfg["model_timeout"])

    if order is not None:
        log("AI for the playlist box: %s first" % order.first())
        raw = ask(url, model, context)
    else:
        raw = ask(url, model, context)
        if (url, model) == (cfg["big_model_url"], cfg["big_model"]):
            _mark_worker(url, model)
        if raw is None and (url, model) != (cfg["model_url"], cfg["model"]):
            log("bigger model did not answer; using the everyday model")
            raw = ask(cfg["model_url"], cfg["model"], context)
    intent = repair_intent(raw, request, genres)
    extra = [n for n in intent.get("unknown_names", []) if norm(n) not in {norm(k) for k in context}]
    if raw is not None and extra and cfg["knowledge"] == "wikipedia" and not context:
        more = wiki(extra)
        if more:
            log("second pass with background for %s" % list(more))
            context.update(more)
            again = ask(url, model, context)
            if again is not None:
                intent = repair_intent(again, request, genres)
    if raw is None:
        log("model did not answer; using the keyword recipe")
    intent["context"] = context
    return intent


# ----------------------------------------------------------------------------------------------------------- finding
W_SOUND, W_TAG, W_SEED, W_ENERGY = 0.55, 0.30, 0.15, 0.35


def sound_hits(intent, client, pool, extra_queries=(), log=lambda s: None):
    """{AudioMuse item_id: (best similarity rank score 0..1, energy or None, row)} over every sound description.
    None when AudioMuse can't answer (callers then rely on tags and keywords)."""
    from sonomill.mixes.audiomuse import Unavailable, energy_of
    out, any_ok = {}, False
    queries = list(intent["sound_descriptions"]) + list(extra_queries)
    if intent.get("moods"):
        queries.append(", ".join(intent["moods"]) + " music")
    for q in queries:
        try:
            rows = client.search(q, pool)
        except Unavailable as e:
            log("sound search unavailable: %s" % e)
            return None
        except Exception as e:
            log("sound search failed for one query (%s)" % type(e).__name__)
            continue
        any_ok = True
        n = max(1, len(rows))
        for i, r in enumerate(rows):
            sc = 1.0 - i / n
            iid = str(r["item_id"])
            if iid not in out or out[iid][0] < sc:
                out[iid] = (sc, energy_of(r), r)
    return out if any_ok else None


def score_songs(songs, intent, hits, salt=""):
    """-> [(score, song, why)] for every song with any signal. hits may be None (no AudioMuse)."""
    by_id = {s["id"]: s for s in songs}
    by_key = {}
    for s in songs:
        by_key.setdefault(s["key"], s)
    sound = {}
    for iid, (sc, en, row) in (hits or {}).items():
        s = by_id.get(iid) or by_key.get(song_key(row.get("author"), row.get("title")))
        if s and (s["id"] not in sound or sound[s["id"]][0] < sc):
            sound[s["id"]] = (sc, en)
    want = {norm(g) for g in intent["genres"]}
    avoid = {norm(g) for g in intent.get("avoid_genres") or []}
    seeds = {norm(a) for a in intent.get("seed_artists") or []}
    lo, hi = intent["energy_min"], intent["energy_max"]
    w_sound = W_SOUND if hits else 0.0
    w_tag = W_TAG + (0.0 if hits else W_SOUND)
    out = []
    for s in songs:
        g = {norm(x) for x in s["genres"]}
        tag = (len(g & want) / min(len(want), 2)) if want else 0.0
        tag = min(1.0, tag)
        seed = 1.0 if seeds and any(a and a in norm(s["artist"]) for a in seeds) else 0.0
        snd, en = sound.get(s["id"], (0.0, None))
        if not (snd or tag or seed):
            continue
        sc = w_sound * snd + w_tag * tag + W_SEED * seed
        why = []
        if snd:
            why.append("sound")
        if tag:
            why.append("genre")
        if seed:
            why.append("artist")
        if en is not None and (lo > 0.0 or hi < 1.0):
            miss = max(0.0, lo - en, en - hi)
            sc -= W_ENERGY * min(1.0, miss * 3)
        if g & avoid:
            sc -= 0.5
        out.append((sc, s, why))
    # equal scores (common with tags only) in a stable order that differs per request, not alphabetical
    import hashlib
    out.sort(key=lambda t: (-round(t[0], 6), hashlib.sha1((salt + "|" + t[1]["id"]).encode()).hexdigest()))
    return out


def pick(scored, n, per_artist, taken=None):
    """Best first, at most per_artist songs per artist, the same song (artist + title) once."""
    taken = list(taken or [])
    keys = {s["key"] for s in taken}
    per = {}
    for s in taken:
        per[norm(s["artist"])] = per.get(norm(s["artist"]), 0) + 1
    for sc, s, _why in scored:
        if len(taken) >= n:
            break
        if sc <= 0 or s["key"] in keys or per.get(norm(s["artist"]), 0) >= per_artist:
            continue
        taken.append(s)
        keys.add(s["key"])
        per[norm(s["artist"])] = per.get(norm(s["artist"]), 0) + 1
    return taken


def keyword_scored(songs, text):
    """Songs whose title, artist, album or genres contain words of the request (the last resort before liked songs)."""
    words = [w for w in norm(text).split() if len(w) > 2 and w not in _STOP]
    out = []
    for s in songs:
        hay = " " + norm(" ".join([s["title"], s["artist"], s["album"]] + s["genres"])) + " "
        k = sum(1 for w in words if " " + w + " " in hay)
        if k:
            out.append((0.1 * k, s, ["words"]))
    out.sort(key=lambda t: -t[0])
    return out


def rerank(chosen, intent, request, cfg, chat=chat_json):
    """Step 4 (optional): the model orders the finalists by number. Unknown or repeated numbers are ignored and
    anything it leaves out keeps its place after, so it can reorder but never add a song."""
    lines = ["%d. %s - %s [%s]" % (i + 1, s["artist"], s["title"], ", ".join(s["genres"][:3])) for i, s in enumerate(chosen)]
    schema = {"type": "object", "properties": {"order": {"type": "array", "items": {"type": "integer"}}}, "required": ["order"]}
    sys_p = ("Order these songs from best to worst fit for the request. Reply with JSON {\"order\": [numbers]} using only "
             "the numbers shown.")
    user = "Request: %s\nMeaning: %s\n\n%s" % (request, intent["interpretation"], "\n".join(lines))
    order = cfg.get("_order") if "_order" in cfg else ai_order(cfg)
    if order is not None:
        raw = ask_in_order(order, chat, sys_p, user, schema, cfg["model_timeout"])
    else:
        raw = chat(cfg["model_url"], cfg["model"], sys_p, user, schema, cfg["model_timeout"])
    order = raw.get("order") if isinstance(raw, dict) else None
    if not isinstance(order, list):
        return chosen
    seen, out = set(), []
    for x in order:
        try:
            i = int(x) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(chosen) and i not in seen:
            seen.add(i)
            out.append(chosen[i])
    return out + [s for i, s in enumerate(chosen) if i not in seen]


def find_tracks(songs, intent, request, cfg, client=None, liked=None, chat=chat_json, log=lambda s: None):
    """-> (songs chosen, notes). Steps 3 to 5 of the design. Never empty while `songs` is not empty."""
    n, cap = cfg["length"], cfg["per_artist"]
    pool = n * cfg["pool_factor"]
    notes = []
    if client is None:
        from sonomill.mixes.audiomuse import Client
        client = Client(cfg["audiomuse_url"])
    hits = sound_hits(intent, client, pool, log=log)
    if hits is None:
        notes.append("Sound search is not available yet (AudioMuse not running or still scanning), so this list uses genre "
                     "tags and words only.")
    chosen = pick(score_songs(songs, intent, hits, request), n, cap)
    enough = min(n, max(5, n // 3))
    if len(chosen) < enough:
        relaxed = dict(intent, energy_min=0.0, energy_max=1.0)       # still never what they ruled out
        more = sound_hits(relaxed, client, pool, extra_queries=[request], log=log) if hits is not None else None
        chosen = pick(score_songs(songs, relaxed, more, request), n, cap, chosen)
        notes.append("Few close matches, so the energy range was relaxed and your own words were searched too.")
    if len(chosen) < enough:
        chosen = pick(keyword_scored(songs, request + " " + " ".join(intent["genres"])), n, cap, chosen)
    if not chosen and songs:
        base = [s for s in songs if liked and s["id"] in liked] or list(songs)
        rnd = random.Random(norm(request))
        rnd.shuffle(base)
        chosen = pick([(1.0, s, ["fallback"]) for s in base], n, cap)
        notes.append("Nothing matched, so these are songs from your scope at random. Try other words.")
    if cfg.get("rerank") and len(chosen) > 2:
        chosen = rerank(chosen[:50], intent, request, cfg, chat) + chosen[50:]
    return chosen, notes


# -------------------------------------------------------------------------------------------------------------- plan
def plan(request, uid=None, scope="server", n=None, cfg=None, con=None, client=None, chat=chat_json,
         wiki=wikipedia_context, log=lambda s: None):
    """The whole box, writing nothing: {request, uid, scope, intent, songs: [{id, artist, title, album}], notes, took}."""
    from sonomill.core import users
    t0 = time.time()
    cfg = dict(cfg or settings())
    if n:
        cfg["length"] = max(5, min(100, int(n)))
    uid = uid or users.current()
    request = re.sub(r"\s+", " ", str(request or "")).strip()[:400]
    if not request:
        raise ValueError("Describe the playlist you want first.")
    if scope not in ("mine", "server"):
        raise ValueError("scope must be 'mine' or 'server'")
    songs = load_scope(uid, scope, con)
    if not songs:
        return {"request": request, "uid": uid, "scope": scope, "intent": keyword_intent(request, []), "songs": [],
                "notes": ["No songs in this scope yet." + (" Like some songs or make a playlist first." if scope == "mine" else "")],
                "took": round(time.time() - t0, 1)}
    g = vocab(songs)
    if "_order" not in cfg:
        cfg["_order"] = ai_order(cfg, log)            # one walk of Settings > AI models for the whole request
    intent = make_intent(request, g, cfg, chat=chat, wiki=wiki, log=log)
    chosen, notes = find_tracks(songs, intent, request, cfg, client=client, chat=chat, log=log)
    return {"request": request, "uid": uid, "scope": scope, "intent": intent,
            "songs": [{"id": s["id"], "artist": s["artist"], "title": s["title"], "album": s["album"]} for s in chosen],
            "notes": notes, "took": round(time.time() - t0, 1)}


# ------------------------------------------------------------------------------------------------------------- write
def playlist_name(title):
    t = re.sub(r"[\x00-\x1f]+", " ", str(title or "")).strip()[:48] or "My mix"
    return PREFIX + t


def write_playlist(result, nd=None, api=None):
    """Create or replace "[Box] <title>" for result["uid"] with result's songs. Returns {"name", "id", "replaced", "count"}.
    nd: a recommend_apply.ND-like Subsonic client signed in as the service admin; api: nd_admin.NativeAPI (for owners)."""
    from sonomill.core import users
    from sonomill.accounts import navidrome as nd_admin
    uid, ids = result["uid"], [s["id"] for s in result["songs"]]
    if not ids:
        raise ValueError("no songs to save")
    name = playlist_name(result["intent"].get("title"))
    target_nd = users.nd_user_id(uid)
    target_name = users.nd_user_name(uid)
    if not target_nd or not target_name:
        raise RuntimeError("this listener has no Navidrome account yet")
    if nd is None:
        lg = nd_admin.admin_login()
        if not lg:
            raise RuntimeError("no Navidrome admin login (python -m sonomill.accounts.set_login --service)")
        from sonomill.discovery.recommend_apply import ND
        nd = ND(_sp.NAVIDROME_URL, *lg)
    mine = [p for p in nd.playlists() if p.get("name") == name and p.get("owner") == target_name]
    if mine:
        pid = mine[0]["id"]
        nd.call("createPlaylist", playlistId=pid, songId=ids)
        replaced = True
    else:
        r = nd.call("createPlaylist", name=name, songId=ids)
        pid = ((r or {}).get("playlist") or {}).get("id") or next(
            (p["id"] for p in nd.playlists() if p.get("name") == name and p.get("owner") == getattr(nd, "user", None)), None)
        replaced = False
        if not pid:
            raise RuntimeError("Navidrome did not return the new playlist")
        api = api or nd_admin.connect()
        if api.playlist(pid).get("ownerId") != target_nd:
            api.set_owner(pid, target_nd, public=False)
    got = nd.songs(pid)
    _history(uid, {"when": time.time(), "name": name, "id": pid, "request": result["request"], "scope": result["scope"],
                   "count": len(got), "replaced": replaced})
    return {"name": name, "id": pid, "replaced": replaced, "count": len(got)}


_hist_lock = threading.Lock()


def _history(uid, rec):
    from sonomill.core import users
    try:
        p = users.state_dir(uid) / "playlistbox" / "history.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with _hist_lock, open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def history(uid, limit=10):
    from sonomill.core import users
    p = users.state_dir(uid) / "playlistbox" / "history.jsonl"
    try:
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []
    return rows[-limit:][::-1]


# -------------------------------------------------------------------------------------------------------------- jobs
class JobBoard:
    """Background searches for the web pages (the owner dashboard and the listener page). A search takes 30-90 s on a CPU,
    so a page starts one, then polls. One running search per listener; finished ones are kept for an hour (max 20).
    Each job belongs to one uid: callers must pass the asking listener's uid to get() and save(), so nobody can read or
    save someone else's search."""
    MAX, TTL = 20, 3600

    def __init__(self, planner=None, writer=None):
        self.jobs, self.lock = {}, threading.Lock()
        self._plan, self._write = planner, writer

    def _prune(self):
        now = time.time()
        for k in [k for k, j in self.jobs.items() if j["state"] != "running" and now - j["started"] > self.TTL]:
            self.jobs.pop(k, None)
        while len(self.jobs) > self.MAX:
            self.jobs.pop(min(self.jobs, key=lambda k: self.jobs[k]["started"]), None)

    def start(self, request, uid, scope="server", n=None):
        """-> job id. ValueError with a sentence for bad input or a search already running for this listener."""
        req = re.sub(r"\s+", " ", str(request or "")).strip()
        if len(req) < 3:
            raise ValueError("Describe the playlist you want first.")
        if len(req) > 400:
            raise ValueError("Keep the description under 400 characters.")
        scope = scope if scope in ("mine", "server") else "server"
        try:
            n = max(5, min(100, int(n or settings()["length"])))
        except (TypeError, ValueError):
            raise ValueError("Length must be a number from 5 to 100.")
        import uuid
        with self.lock:
            self._prune()
            if any(j["state"] == "running" and j["uid"] == uid for j in self.jobs.values()):
                raise ValueError("A search for this listener is still running. Wait for it to finish.")
            jid = uuid.uuid4().hex[:16]
            self.jobs[jid] = {"id": jid, "state": "running", "uid": uid, "scope": scope, "request": req,
                              "started": time.time(), "log": ["started"]}
        threading.Thread(target=self._run, args=(jid, req, uid, scope, n), name="playlistbox-" + jid, daemon=True).start()
        return jid

    def _run(self, jid, req, uid, scope, n):
        def log(msg):
            with self.lock:
                j = self.jobs.get(jid)
                if j is not None:
                    j["log"] = (j["log"] + [str(msg)[:200]])[-12:]
        try:
            res = (self._plan or plan)(req, uid, scope, n, log=log)
            with self.lock:
                self.jobs[jid].update(state="done", result=res, ended=time.time())
        except Exception as e:
            # 7 Dec 2026 (SEC-06): the listener sees a plain sentence; the exception (it can name internal model hosts) is
            # kept on the job for the log only, never in public_job()
            friendly = str(e)[:200] if isinstance(e, ValueError) else "The search failed on the server. Try again in a minute."
            with self.lock:
                self.jobs[jid].update(state="failed", error=friendly, detail="%s: %s" % (type(e).__name__, str(e)[:200]),
                                      ended=time.time())

    def get(self, jid, uid=None):
        """The job as the page shows it, or None (unknown, expired, or another listener's when uid is given)."""
        with self.lock:
            j = self.jobs.get(str(jid or ""))
            if not j or (uid is not None and j["uid"] != uid):
                return None
            return public_job(j, admin=uid is None)

    def save(self, jid, uid=None, drop=()):
        """Write the job's playlist minus the dropped song ids. A second save of the same job returns the first answer."""
        with self.lock:
            j = self.jobs.get(str(jid or ""))
            if not j or (uid is not None and j["uid"] != uid) or j["state"] != "done":
                raise ValueError("Run the search first and wait for the songs.")
            if j.get("saved"):
                return j["saved"]
            if j.get("saving"):
                raise ValueError("Already saving.")
            j["saving"] = True
            res = dict(j["result"])
        try:
            drop = {str(x) for x in (drop or []) if isinstance(x, str)}
            res["songs"] = [x for x in res["songs"] if x["id"] not in drop]
            if not res["songs"]:
                raise ValueError("Every song is unticked; nothing to save.")
            out = (self._write or write_playlist)(res)
            with self.lock:
                j["saved"] = out
            return out
        finally:
            with self.lock:
                j.pop("saving", None)

    def recent(self, uid=None, limit=5):
        with self.lock:
            self._prune()
            js = [public_job(j, admin=uid is None) for j in self.jobs.values() if uid is None or j["uid"] == uid]
        return sorted(js, key=lambda j: -j["started"])[:limit]


def public_job(job, admin=False):
    """What a page may see of a job: no internal fields, the recipe without its background text. admin=True (the dashboard
    panel, which asks without a uid) also gets the technical reason of a failure (7 Dec 2026, SEC-06)."""
    out = {k: job[k] for k in ("id", "state", "uid", "scope", "request", "started", "log") if k in job}
    out["seconds"] = round((job.get("ended") or time.time()) - job["started"], 1)
    if job.get("error"):
        out["error"] = job.get("detail") if admin and job.get("detail") else job["error"]
    if job.get("result"):
        r = job["result"]
        it = r["intent"]
        out["result"] = {"intent": {k: it.get(k) for k in ("interpretation", "title", "genres", "moods", "energy_min",
                                                             "energy_max", "sound_descriptions", "seed_artists", "source")},
                         "background": sorted((it.get("context") or {}).keys()),
                         "songs": r["songs"], "notes": r["notes"], "took": r["took"],
                         "name": playlist_name(it.get("title"))}
    if job.get("saved"):
        out["saved"] = job["saved"]
    return out


# --------------------------------------------------------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Describe a playlist; Sonomill finds the songs.")
    ap.add_argument("request")
    ap.add_argument("--user", help="Sonomill uid (default: the current user)")
    ap.add_argument("--scope", choices=["server", "mine"], default="server")
    ap.add_argument("--n", type=int)
    ap.add_argument("--apply", action="store_true", help="write the playlist to Navidrome")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")          # a Windows console can't print every song title
        except (AttributeError, ValueError):
            pass
    res = plan(a.request, a.user, a.scope, a.n, log=lambda s: print("  ..", s, file=sys.stderr))
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        it = res["intent"]
        print("Request:  %s\nMeaning:  %s\nTitle:    %s\nGenres:   %s\nMoods:    %s\nEnergy:   %.1f-%.1f\nSound:    %s\nRecipe by: %s%s"
              % (res["request"], it["interpretation"], it["title"], ", ".join(it["genres"]) or "-", ", ".join(it["moods"]) or "-",
                 it["energy_min"], it["energy_max"], " | ".join(it["sound_descriptions"]), it.get("source"),
                 ("  (background: %s)" % ", ".join(it.get("context") or {})) if it.get("context") else ""))
        for i, s in enumerate(res["songs"], 1):
            print("%3d. %s - %s" % (i, s["artist"], s["title"]))
        for x in res["notes"]:
            print("note:", x)
        print("(%s s)" % res["took"])
    if a.apply:
        print(json.dumps(write_playlist(res)))
    elif not a.json:
        print("Dry run: nothing written. Add --apply to save it to Navidrome.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
