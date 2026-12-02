r"""Phase 2 web-lookup TEST (design B in the report). Read-only for music files and verdicts; writes only inside C:\navidrome\artist-web-test\.
For each hard labelled row (tiers likely1, weak, conflict, unknown in the two labelled sheets):
  1 description excerpt (genre-meta.jsonl)  2 MusicBrainz exact-title matches  3 iTunes + Deezer catalog matches (DuckDuckGo HTML only with --ddg; it answers 202 bot-challenge)  4 one judge call in LM Studio
The judge must answer from the evidence text only; any name that does not appear in that text (the model's own guess line excluded) is rejected.
usage: python artist-web-test.py --model mistralai/mistral-nemo-instruct-2407 [--first N] [--no-web] [--no-think] [--redo] [--prompt-only] [--report-only]
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import sys, os, re, json, time, argparse, unicodedata, urllib.request, urllib.parse, urllib.error, html, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

ROOT = str(_sp.NAV)
OUT = os.path.join(ROOT, "artist-web-test")
BASE = _sp.LLM_BASE or "http://localhost:1234/v1"   # 30 Nov 2026 (packaging): config "ai_backend" / "ai_url"
SHEETS = [os.path.join(ROOT, "artist-evidence-sample UPDATED.tsv"), os.path.join(ROOT, "artist-evidence-sample2 UPDATED.tsv")]
HARD = {"likely1", "weak", "conflict", "unknown"}
import sonokeys                                    # 2 Dec 2026: contact and Tavily key from Settings > Services and keys
UA_MB = sonokeys.user_agent("artist-evidence")
UA_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"
WEB_TIERS = ("verified", "likely2", "likely1")


def norm(s):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s or "").lower())


def load_sheet(path):
    raw = open(path, encoding="utf-8-sig").read().split("\n")
    hdr = raw[0].rstrip("\r").split("\t"); n = len(hdr); rows, cur = [], None
    for ln in raw[1:]:
        ln = ln.rstrip("\r")
        if not ln.strip() and cur is None: continue
        p = ln.split("\t")
        if len(p) >= n or cur is None: cur = p; rows.append(cur)
        else: cur[-1] += " " + ln.strip()
    out = []
    for r in rows:
        r = r + [""] * (n - len(r)); d = dict(zip(hdr, r))
        ans = d[hdr[-1]].strip().strip('"').strip()
        if re.match(r"^y\b", ans, re.I): truth = (d.get("proposed_artist", "") + " " + d.get("featured", "")).strip()
        elif ans.lower() == "n" or not ans: truth = None
        else: truth = ans
        out.append({"tier": d["tier"], "id": d["id"], "title": d["youtube_title"], "uploader": d["uploader"], "truth": truth})
    return out


def verdict(proposed, truth):
    if truth is None: return None
    pn = norm(proposed)
    if not pn or pn not in norm(truth): return False
    for m in re.finditer(r"remix", truth, re.I):
        if pn in norm(truth[max(0, m.start() - 14): m.end() + 14]): return False
    return True


NOISE = re.compile(r"\b(slowed|sped\s*up|speed\s*up|reverb|nightcore|ultra|tiktok|official|audio|video|music|lyrics?|visuali[sz]er|hd|hq|4k|remix|edit|amv|bass boosted|extended|version|prod\.?)\b", re.I)


def pieces(title):
    t = unicodedata.normalize("NFKC", title or "")
    t = re.sub(r"[\[\(\{【].*?[\]\)\}】]", " ", t)
    t = re.sub(r"#\w+", " ", t)
    out = []
    for p in re.split(r"\s[-–—|~·]\s|\s[x×]\s|\s/\s", t):
        p = re.sub(r"\s+", " ", NOISE.sub(" ", p)).strip(" -|~·+:\"'")
        if len(p) >= 2: out.append(p)
    return out


def desc_excerpt(meta, limit=600):
    d = (meta or {}).get("description", "") or ""
    d = re.sub(r"https?://\S+", " ", d)
    d = re.sub(r"[ \t]+", " ", d)
    d = re.sub(r"\n{2,}", "\n", d).strip()
    return d[:limit]


CACHE_PATH = os.path.join(OUT, "web-cache.json")
CACHE = {"mb": {}, "web": {}}
ERR = {"mb": 0, "web": 0}
_last = {"mb": 0.0, "web": 0.0, "itunes": 0.0, "deezer": 0.0}


def save_cache():
    """Atomic (19 Oct): a crash or power cut mid-write used to leave a half file and the next run lost every cached search (= wasted Tavily credits). Keeps one .bak of the last good file."""
    try:
        import durable
        try:
            if os.path.exists(CACHE_PATH) and os.path.getsize(CACHE_PATH) > 2: shutil.copy2(CACHE_PATH, CACHE_PATH + ".bak")
        except OSError: pass
        durable.atomic_write_text(CACHE_PATH, json.dumps(CACHE, ensure_ascii=False))
    except Exception as e:
        print("   cache save failed (will retry on the next search):", str(e)[:100])


def load_cache_file():
    """Reads the cache; if the main file is damaged, falls back to the .bak. Never raises."""
    for p in (CACHE_PATH, CACHE_PATH + ".bak"):
        try:
            with open(p, encoding="utf-8") as f: return json.load(f)
        except Exception: continue
    return {}


def throttle(kind, gap):
    d = time.time() - _last[kind]
    if d < gap: time.sleep(gap - d)
    _last[kind] = time.time()


def mb_search(q):
    if q in CACHE["mb"]: return CACHE["mb"][q]
    try:
        url = "https://musicbrainz.org/ws/2/recording?fmt=json&limit=6&query=" + urllib.parse.quote(q)
        req = urllib.request.Request(url, headers={"User-Agent": UA_MB, "Accept": "application/json"})
        for attempt in range(3):
            throttle("mb", 1.2 + 3.0 * attempt)
            try:
                j = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "replace")); break
            except urllib.error.HTTPError as he:
                if he.code not in (502, 503) or attempt == 2: raise
        res = []
        for r in j.get("recordings", []):
            names = []
            for ac in r.get("artist-credit", []):
                if isinstance(ac, dict):
                    nm = ac.get("name") or (ac.get("artist") or {}).get("name")
                    if nm: names.append(nm)
            res.append({"title": r.get("title", ""), "artists": names, "score": r.get("score")})
    except Exception as e:
        ERR["mb"] += 1; print("   mb error:", str(e)[:100]); return []
    CACHE["mb"][q] = res; save_cache(); return res


def _strip(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip()


def web_search(q):
    if q in CACHE["web"]: return CACHE["web"][q]
    throttle("web", 5.5)
    try:
        data = urllib.parse.urlencode({"q": q}).encode()
        req = urllib.request.Request("https://html.duckduckgo.com/html/", data=data, headers={
            "User-Agent": UA_WEB, "Content-Type": "application/x-www-form-urlencoded", "Accept-Language": "en-US,en;q=0.8"})
        page = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "replace")
        items = re.findall(r'class="result__a"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', page, re.S)
        res = [{"title": _strip(t), "snippet": _strip(s)} for t, s in items[:6]]
        if not res:
            ERR["web"] += 1; print("   web: no results (blocked or empty)"); return []
    except Exception as e:
        ERR["web"] += 1; print("   web error:", str(e)[:100]); return []
    CACHE["web"][q] = res; save_cache(); return res





def tavily_search(q):
    """Tavily search API (free plan: 1,000 credits a month, no card). Key: sonokeys "tavily_api_key" (or tavily-key.txt); results are cached."""
    key = "tavily|" + q
    if key in CACHE.setdefault("tav", {}): return CACHE["tav"][key]
    try:
        k = sonokeys.get("tavily_api_key")
        if not k: raise RuntimeError("no Tavily key (Settings > Services and keys, or SONO_TAVILY_API_KEY)")
        throttle("web", 1.0)
        body = json.dumps({"query": q, "max_results": 5, "search_depth": "basic", "include_answer": False}).encode()
        req = urllib.request.Request("https://api.tavily.com/search", data=body, headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + k, "User-Agent": UA_MB})
        j = json.loads(urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace"))
        res = []
        for r in j.get("results", [])[:5]:
            dom = urllib.parse.urlparse(r.get("url", "")).netloc.lower().replace("www.", "")
            res.append({"title": _strip(r.get("title", "")), "snippet": _strip(r.get("content", ""))[:300], "domain": dom})
        if not res:
            ERR["web"] += 1; print("   tavily: no results"); return []
    except Exception as e:
        ERR["web"] += 1; print("   tavily error:", str(e)[:100]); return []
    CACHE["tav"][key] = res; save_cache(); return res


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA_MB, "Accept": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "replace"))


def catalog_search(src, term):
    """iTunes Search API (about 20 calls a minute allowed) and Deezer's public search: official keyless endpoints, cached."""
    key = src + "|" + term
    if key in CACHE.setdefault("cat", {}): return CACHE["cat"][key]
    try:
        if src == "itunes":
            throttle("itunes", 3.5)
            j = _get_json("https://itunes.apple.com/search?entity=song&limit=10&term=" + urllib.parse.quote(term))
            res = [{"src": "itunes", "title": r.get("trackName", ""), "artist": r.get("artistName", "")} for r in j.get("results", [])]
        else:
            throttle("deezer", 0.5)
            j = _get_json("https://api.deezer.com/search?limit=10&q=" + urllib.parse.quote(term))
            res = [{"src": "deezer", "title": r.get("title", ""), "artist": (r.get("artist") or {}).get("name", "")} for r in j.get("data", [])]
    except Exception as e:
        ERR["cat"] = ERR.get("cat", 0) + 1; print("   catalog error:", src, str(e)[:100]); return []
    CACHE["cat"][key] = res; save_cache(); return res


def catalog_hits(ps):
    """catalog songs whose title equals a title piece; those whose artist also matches another piece come first."""
    hits, seen = [], set()
    def add(rs):
        for r in rs:
            nt, na = norm(r["title"]), norm(r["artist"])
            if any(nt == norm(p) for p in ps) and (r["src"], nt, na) not in seen:
                seen.add((r["src"], nt, na)); hits.append(r)
    q = lambda s: s.replace('"', " ")
    for p in ps[:2]:
        add(catalog_search("itunes", p)); add(catalog_search("deezer", 'track:"%s"' % q(p)))
    if len(ps) >= 2:
        add(catalog_search("itunes", ps[0] + " " + ps[1]))
        add(catalog_search("deezer", 'artist:"%s" track:"%s"' % (q(ps[1]), q(ps[0]))))
        add(catalog_search("deezer", 'artist:"%s" track:"%s"' % (q(ps[0]), q(ps[1]))))
    hits.sort(key=lambda r: 0 if any(norm(p) and norm(p) in norm(r["artist"]) for p in ps) else 1)
    return hits[:8]


SYSTEM = (
    "You identify the ORIGINAL ARTIST(S) of a song from evidence text. Use ONLY names that appear in the evidence below; "
    "never use your own memory of songs. If the evidence does not clearly name the artist(s), answer verdict unknown.\n"
    "Rules: the artist is the performer of the original song. For a mashup or edit that combines several songs, list the original "
    "artist of every song. The uploader (channel) is usually NOT the artist: it is an editor, a label or a re-uploader, unless the "
    "evidence shows the channel is the artist's own. A remixer or editor goes in remixer, not in artists. For a cover (the evidence says cover by, cover made by or similar), the artist is the person who made the cover, as named in the evidence, and the original composers go in remixer. If a name in the title or uploader is confirmed as an artist by the catalog or MusicBrainz results, or by the description, answer found with that name. "
    "Titles can be 'Artist - Song' or 'Song - Artist': decide from the evidence, not from the position. The line marked "
    "UNVERIFIED GUESS comes from a model's memory and is often wrong; do not use it unless other evidence supports the same name. "
    "In evidence, copy one short phrase from the evidence text that names the artist. Reply with JSON only."
)
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["verdict", "artists", "remixer", "version", "evidence"],
          "properties": {"verdict": {"type": "string", "enum": ["found", "unknown"]},
                         "artists": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
                         "remixer": {"type": "string"},
                         "version": {"type": "string", "enum": ["original", "slowed_or_sped_up", "remix", "cover", "edit_or_mashup", "unknown"]},
                         "evidence": {"type": "string"}}}


def gather(row, rec, meta, use_web, use_ddg=False):
    """steps 1-3: returns the evidence dict (cached lookups, so a rerun is fast)."""
    ps = pieces(row["title"])
    cands = []
    for c in (rec or {}).get("candidates", []):
        if c.get("src") in ("lyrics", "title", "title-other", "yt") and c.get("name"):
            cands.append(c["name"])
    qwen = next((c["name"] for c in (rec or {}).get("candidates", []) if c.get("src") == "qwen"), "")
    ev = {"pieces": ps, "desc": desc_excerpt(meta), "qwen": qwen, "mb": [], "cat": [], "web": [], "mb_queries": [], "web_query": ""}
    if not use_web or not ps: return ev
    qs = ['recording:"%s"' % p.replace('"', " ").replace("\\", " ") for p in ps[:2] if len(p) >= 3]
    for cn in [c for c in dict.fromkeys(cands) if norm(c) not in (norm(row["uploader"]), norm(row["title"]))][:2]:
        for p in ps[:1]:
            qs.append('recording:"%s" AND artist:"%s"' % (p.replace('"', " ").replace("\\", " "), cn.replace('"', " ").replace("\\", " ")))
    seen, hits = set(), []
    for q in qs[:4]:
        ev["mb_queries"].append(q)
        for h in mb_search(q):
            key = (norm(h["title"]), tuple(norm(a) for a in h["artists"]))
            if key in seen: continue
            seen.add(key)
            if any(norm(h["title"]) == norm(p) for p in ps): hits.append(h)
    ev["mb"] = hits[:6]
    ev["cat"] = catalog_hits(ps)
    if use_ddg:
        ev["web_query"] = '"%s" song artist' % " ".join(ps[:2])
        ev["web"] = (tavily_search(ev["web_query"]) if use_ddg == "tavily" else web_search(ev["web_query"]))[:5]
    return ev


def build_prompt(row, ev):
    L = ["TITLE: " + row["title"], "UPLOADER: " + row["uploader"], "TITLE PIECES: " + " | ".join(ev["pieces"])]
    L.append("DESCRIPTION (excerpt): " + (ev["desc"] or "(none)"))
    if ev["mb"]:
        L.append("MUSICBRAINZ RECORDINGS WITH THE SAME TITLE:")
        L += ['- "%s" by %s' % (h["title"], ", ".join(h["artists"])) for h in ev["mb"]]
    else:
        L.append("MUSICBRAINZ RECORDINGS WITH THE SAME TITLE: (none)")
    if ev["cat"]:
        L.append("STREAMING CATALOG RESULTS (iTunes, Deezer) WITH THE SAME TITLE:")
        L += ['- "%s" by %s [%s]' % (h["title"], h["artist"], h["src"]) for h in ev["cat"]]
    else:
        L.append("STREAMING CATALOG RESULTS (iTunes, Deezer) WITH THE SAME TITLE: (none)")
    if ev["web"]:
        L.append("WEB SEARCH RESULTS:")
        L += ["%d. [%s] %s - %s" % (i + 1, w.get("domain", ""), w["title"], w["snippet"][:240]) for i, w in enumerate(ev["web"])]
    else:
        pass
    L.append("UNVERIFIED GUESS (model memory): " + (ev["qwen"] or "(none)"))
    return "\n".join(L)


def evidence_text(row, ev):
    """everything the judge may take a name from (the guess line is excluded on purpose)."""
    parts = [row["title"], row["uploader"], ev["desc"]]
    parts += [h["title"] + " " + " ".join(h["artists"]) for h in ev["mb"]]
    parts += [h["title"] + " " + h["artist"] for h in ev["cat"]]
    parts += [w["title"] + " " + w["snippet"] for w in ev["web"]]
    return " ".join(parts)


def http_json(url, body, timeout=600):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=dict(sonokeys.llm_headers(url), **{"Content-Type": "application/json"}))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


LMS_MODELS_URL = "http://localhost:1234/api/v0/models"
JUDGE_RETRY_WAITS = (15, 45, 90, 180, 300)       # seconds between attempts: covers LM Studio reloading the model (settings change, idle unload, crash + relaunch)


def judge(model, prompt, no_think):
    """judge_once with retries: a model that unloads or reloads mid-run (connection refused / reset / 5xx / empty reply) is waited out instead of counted as a failure."""
    last = None
    for i in range(len(JUDGE_RETRY_WAITS) + 1):
        try:
            out = judge_once(model, prompt, no_think)
            if out["raw"].strip() or out["finish"] == "length": return out
            last = RuntimeError("empty reply (model was probably reloading)")
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404) and i >= 1: raise              # a real request problem, not a reload
            last = e
        except Exception as e:                                                # URLError, timeout, connection reset, bad JSON from a half-loaded server
            last = e
        if i == len(JUDGE_RETRY_WAITS): break
        w = JUDGE_RETRY_WAITS[i]
        print("   judge call failed (%s); waiting %ds and retrying (%d/%d)" % (str(last)[:90], w, i + 1, len(JUDGE_RETRY_WAITS)), flush=True)
        time.sleep(w)
        try:
            import durable
            durable.wait_until(lambda: durable.url_up(LMS_MODELS_URL), 240, every_s=10)      # LM Studio's server itself may be restarting
        except Exception: pass
    raise last


def judge_once(model, prompt, no_think):
    body = {"model": model, "temperature": 0, "max_tokens": 700,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "artist_judge", "strict": True, "schema": SCHEMA}}}
    if no_think: body["reasoning_effort"] = "none"
    t0 = time.time()
    try:
        resp = http_json(BASE + "/chat/completions", body)
    except urllib.error.HTTPError as e:
        if e.code != 400: raise
        body.pop("response_format"); resp = http_json(BASE + "/chat/completions", body)
    secs = time.time() - t0
    ch = resp["choices"][0]; text = ch["message"].get("content") or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    u = resp.get("usage", {})
    out = {"raw": text, "finish": ch.get("finish_reason"), "secs": round(secs, 1), "ptok": u.get("prompt_tokens"), "ctok": u.get("completion_tokens"), "parsed": None}
    if out["finish"] == "length": return out          # cut off: treated as a failed attempt, never parsed
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try: out["parsed"] = json.loads(m.group(0))
        except ValueError: pass
    return out


def guard_and_tier(row, ev, parsed):
    """reject names that are not in the evidence text; tier the rest by how many independent sources carry the primary name."""
    res = {"accepted": False, "primary": "", "artists": [], "web_tier": "none", "reason": "", "evidence_ok": None}
    if not parsed: res["reason"] = "no valid JSON"; return res
    if parsed.get("verdict") != "found" or not parsed.get("artists"): res["reason"] = "judge: unknown"; return res
    allowed = norm(evidence_text(row, ev))
    arts = [a.strip() for a in parsed["artists"] if isinstance(a, str) and a.strip()]
    bad = [a for a in arts if not norm(a) or norm(a) not in allowed]
    if bad: res["reason"] = "name not in evidence: " + "; ".join(bad); return res
    res["evidence_ok"] = bool(norm(parsed.get("evidence", ""))) and norm(parsed.get("evidence", "")) in allowed
    pn = norm(arts[0])
    mb_agree = any(pn in norm(" ".join(h["artists"])) for h in ev["mb"])
    s = (1 if pn in norm(ev["desc"]) else 0) + (1 if mb_agree else 0)
    s += len({h["src"] for h in ev["cat"] if pn in norm(h["artist"])})
    s += len({w.get("domain") or w["title"] for w in ev["web"] if pn in norm(w["title"] + " " + w["snippet"])})
    tier = "verified" if (mb_agree and s >= 2) else ("likely2" if s >= 2 else ("likely1" if s == 1 else "none"))
    res.update(accepted=True, primary=arts[0], artists=arts, web_tier=tier, reason="ok" if tier != "none" else "name only in title/uploader")
    return res


def slug(m): return re.sub(r"[^a-z0-9]+", "-", m.lower()).strip("-")


def report(results, model, path):
    sc = [r for r in results if r["truth"] is not None]
    n = len(sc)
    def ok(name, r): return bool(name) and bool(verdict(name, r["truth"]))
    today = sum(ok(r["today"], r) for r in sc)
    judge_only = sum(ok(r["g"]["primary"], r) for r in sc if r["g"]["accepted"])
    ans = [r for r in sc if r["g"]["web_tier"] in WEB_TIERS]
    ans_right = sum(ok(r["g"]["primary"], r) for r in ans)
    comb = sum(ok(r["g"]["primary"] if r["g"]["web_tier"] in WEB_TIERS else r["today"], r) for r in sc)
    hi = [r for r in sc if r["g"]["web_tier"] in ("verified", "likely2")]
    hi_wrong = sum(not ok(r["g"]["primary"], r) for r in hi)
    secs = [r["secs"] for r in results if r.get("secs")]
    pt = [r["ptok"] for r in results if r.get("ptok")]; ct = [r["ctok"] for r in results if r.get("ctok")]
    L = ["# Artist web-lookup test: %s" % model, "",
         "Rows scored: %d of %d hard labelled rows (rows with no usable label are left out). Scoring is artist-score.py's rule, with a Unicode-aware name match." % (n, len(results)), "",
         "| Measure | Result |", "|---|---|",
         "| Today's proposals right (baseline) | %d of %d (%d%%) |" % (today, n, 100 * today // max(n, 1)),
         "| **Combined: judge's answer when web evidence backs it, else today's proposal** | **%d of %d (%d%%)**, pass mark 75%% |" % (comb, n, 100 * comb // max(n, 1)),
         "| Judge answers backed by web/description/MusicBrainz evidence | %d of %d rows; %d right, %d wrong |" % (len(ans), n, ans_right, len(ans) - ans_right),
         "| Answered verified or likely2 but wrong | %d of %d rows (%.1f%%), pass mark 5%% |" % (hi_wrong, n, 100.0 * hi_wrong / max(n, 1)),
         "| Judge accepted but only name-in-title (no outside evidence) | %d rows |" % sum(1 for r in sc if r["g"]["accepted"] and r["g"]["web_tier"] == "none"),
         "| Judge said unknown / rejected / no JSON | %d rows |" % sum(1 for r in sc if not r["g"]["accepted"]),
         "| Judge-only right (any accepted answer) | %d of %d |" % (judge_only, n)]
    if secs: L.append("| Time per song | avg %.0f s, max %.0f s, total %.1f min |" % (sum(secs) / len(secs), max(secs), sum(secs) / 60))
    if pt: L.append("| Tokens per call | prompt avg %d, completion avg %d |" % (sum(pt) / len(pt), sum(ct) / max(len(ct), 1)))
    L += ["", "## Tier table (judge answers)", "", "| Web tier | n | right | wrong |", "|---|---|---|---|"]
    for t in ("verified", "likely2", "likely1", "none"):
        rs = [r for r in sc if r["g"]["accepted"] and r["g"]["web_tier"] == t]
        if rs: L.append("| %s | %d | %d | %d |" % (t, len(rs), sum(ok(r["g"]["primary"], r) for r in rs), sum(not ok(r["g"]["primary"], r) for r in rs)))
    L += ["", "## Every row", "", "| sheet tier | id | title | your answer | today | judge | web tier | secs | note |", "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        if r["truth"] is None:
            L.append("| %s | %s | %s | (no usable label) | | | | | |" % (r["tier"], r["id"], r["title"][:40])); continue
        jp = r["g"]["primary"] or "-"
        mark = lambda name: ("✓ " if ok(name, r) else "✗ ") + (name or "-")
        note = r["g"]["reason"] + ("" if r["g"].get("evidence_ok") in (None, True) else "; evidence phrase not found")
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (r["tier"], r["id"], r["title"][:40].replace("|", "/"), r["truth"][:40].replace("|", "/"),
                 mark(r["today"]), (mark(jp) if r["g"]["accepted"] else "- (" + r["g"]["reason"][:30] + ")"), r["g"]["web_tier"], r.get("secs", ""), note[:70].replace("|", "/")))
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L[:20]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="mistralai/mistral-nemo-instruct-2407")
    ap.add_argument("--first", type=int, default=0)
    ap.add_argument("--no-web", action="store_true")
    ap.add_argument("--ddg", action="store_true", help="also try DuckDuckGo HTML (currently answers 202 bot-challenge)")
    ap.add_argument("--tavily", action="store_true", help="web evidence from the Tavily search API (key: Settings > Services and keys)")
    ap.add_argument("--no-think", action="store_true")
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--prompt-only", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if os.path.exists(CACHE_PATH):
        try: CACHE.update(json.load(open(CACHE_PATH, encoding="utf-8")))
        except Exception: pass
    rows = [r for p in SHEETS for r in load_sheet(p) if r["tier"] in HARD]
    if a.first: rows = rows[:a.first]
    recs = {}
    for line in open(os.path.join(ROOT, "artist-evidence.jsonl"), encoding="utf-8"):
        j = json.loads(line)
        if j["id"] in {r["id"] for r in rows}: recs[j["id"]] = j
    metas = {}
    ids = {r["id"] for r in rows}
    for line in open(os.path.join(ROOT, "genre-meta.jsonl"), encoding="utf-8"):
        try: j = json.loads(line)
        except ValueError: continue
        if j.get("id") in ids: metas[j["id"]] = j
    print("%d hard rows (%d with no usable label); model %s" % (len(rows), sum(1 for r in rows if r["truth"] is None), a.model))
    sfx = "-tavily" if a.tavily else ""
    rpath = os.path.join(OUT, "results-%s%s.jsonl" % (slug(a.model), sfx))
    done = {}
    if os.path.exists(rpath) and not a.redo:
        for line in open(rpath, encoding="utf-8"):
            try: j = json.loads(line); done[j["id"]] = j
            except ValueError: pass
    results = []
    for i, row in enumerate(rows, 1):
        if row["id"] in done and not a.report_only:
            results.append(done[row["id"]]); continue
        if a.report_only:
            if row["id"] in done: results.append(done[row["id"]])
            continue
        rec = recs.get(row["id"]); today = (rec or {}).get("primary", "")
        ev = gather(row, rec, metas.get(row["id"]), not a.no_web, "tavily" if a.tavily else a.ddg)
        prompt = build_prompt(row, ev)
        if a.prompt_only:
            print("=" * 70, "\n[%d] %s\n%s" % (i, row["id"], prompt)); continue
        try: out = judge(a.model, prompt, a.no_think)
        except Exception as e:
            print("[%d/%d] %s judge error: %s" % (i, len(rows), row["id"], str(e)[:150])); continue
        g = guard_and_tier(row, ev, out["parsed"])
        res = {"id": row["id"], "tier": row["tier"], "title": row["title"], "uploader": row["uploader"], "truth": row["truth"], "today": today,
               "ev": ev, "raw": out["raw"], "finish": out["finish"], "secs": out["secs"], "ptok": out["ptok"], "ctok": out["ctok"], "g": g}
        open(rpath, "a", encoding="utf-8").write(json.dumps(res, ensure_ascii=False) + "\n")
        results.append(res)
        print("[%d/%d] %s %5.0fs  judge=%-28s tier=%-8s truth=%s" % (i, len(rows), row["id"], out["secs"], (g["primary"] or "-")[:28], g["web_tier"], (row["truth"] or "-")[:40]), flush=True)
    if results and not a.prompt_only:
        report(results, a.model, os.path.join(OUT, "report-%s%s.md" % (slug(a.model), sfx)))
        print("errors: musicbrainz %d, catalog %d, web %d" % (ERR["mb"], ERR.get("cat", 0), ERR["web"]))


if __name__ == "__main__":
    main()
