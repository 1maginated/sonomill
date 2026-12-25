#!/usr/bin/env python3
r"""
Offline model comparison for genre-tagger.py. Nothing here touches your MP3s or the real verdicts.

It takes a FIXED sample of songs, builds the exact same prompt genre-tagger.py uses, sends it to each model
on your AI server (LM Studio, Ollama or any OpenAI-style server: config.json ai_backend / ai_url) and records genres /
gym rating / artist+title / seconds per song. Results are appended to <nav>/model-compare/results.jsonl, so a run can be
stopped and resumed and models can be tested on different days. Needs genre-tagger.py's own files (genre-results.jsonl,
genre-meta.jsonl, genre-audio.jsonl), so run the genre tagger first.

  python -m sonomill.models.compare --models meta-llama-3.1-8b-instruct --n 50   # first run creates the sample
  python -m sonomill.models.compare --models qwen/qwen3.8-27b --extra "{\"chat_template_kwargs\": {\"enable_thinking\": false}}"
  python -m sonomill.models.compare --report                                       # rebuild report.md + sidebyside.tsv

--first K runs only the first K sample songs (quick smoke test). --no-think asks reasoning models not to think.
On Windows, run-model-compare.ps1 (where present) pauses the scheduled pipeline around a run.
"""
import argparse, csv, importlib.util, json, os, random, statistics, sys, time
from pathlib import Path

import sonomill.models  # noqa: F401,E402  (puts the app folder on the import path)
HERE = sonomill.models.app_folder()
import sonopaths as _sp


def read_key(env=None):
    """Optional Bearer key for an OpenAI-compatible proxy, read from the file the LLM_KEY_FILE env var names (LM Studio needs
    none; a hosted key set in Admin > Settings > Services and keys is already sent by genre-tagger.py's own http_json)."""
    kf = (os.environ if env is None else env).get("LLM_KEY_FILE")
    if kf and os.path.exists(kf):
        with open(kf, encoding="utf-8") as f:
            return f.read().strip()
    return ""


def default_url():
    return _sp.LLM_BASE or "http://localhost:1234/v1"


KEYV = read_key()
DEFAULT_MUSIC = str(_sp.LIB)
OUT_DEFAULT = _sp.NAV / "model-compare"
OUT = OUT_DEFAULT
RES = OUT / "results.jsonl"
SAMPLE = OUT / "sample.json"
STORED = "stored(prod)"          # the verdict already saved by genre-tagger.py (older prompt, 8B)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def load_tagger():
    # a copy of its own, from the package: a pipx or Docker home folder has no sonomill/ of its own
    spec = importlib.util.spec_from_file_location("gt", importlib.util.find_spec("sonomill.tags.genre_tagger").origin)
    gt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gt)
    return gt


def read_results():
    rows = []
    if RES.exists():
        for line in RES.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return rows


def pick_sample(gt, files, prod, n, seed):
    """A third borderline-gym songs, a third songs the model did not recognise, the rest random."""
    rng = random.Random(seed)
    cands = sorted(v for v, r in prod.items() if v in files and not r.get("seed") and r.get("llm"))
    border = [v for v in cands if 0.55 <= prod[v].get("score", 0) < 0.70]
    unrec = [v for v in cands if not prod[v]["llm"].get("recognised")
             or gt.PLACEHOLDER_NAME.match(prod[v]["llm"].get("artist", ""))]
    chosen, strata = [], {}

    def take(pool, k, label):
        pool = [v for v in pool if v not in strata]
        rng.shuffle(pool)
        for v in pool[:k]:
            chosen.append(v)
            strata[v] = label

    take(border, n // 3, "borderline")
    take(unrec, n // 3, "unrecognised")
    take(cands, n - len(chosen), "random")
    rng.shuffle(chosen)
    return {"seed": seed, "n": len(chosen), "ids": chosen, "strata": strata}


def prepare(gt, vid, path, meta_c, audio_c):
    """Same inputs genre-tagger.py feeds the model."""
    tags = gt.read_tags(path)
    meta = meta_c.get(vid, {})
    feat = audio_c.get(vid) if audio_c.get(vid, {}).get("ok") else None
    text = " ".join(str(x) for x in [meta.get("title") or tags["title"], meta.get("channel"),
                                      " ".join(meta.get("tags") or []), meta.get("description")] if x)
    rgenres, kw = gt.rule_hits(text)
    hints = rgenres + (["gym keyword"] if kw else [])
    return tags, meta, gt.build_prompt(tags, meta, gt.lyrics_snippet(path), feat, hints)


def run_model(gt, model, ids, prompts, args, extra):
    done = {r["id"] for r in read_results() if r["model"] == model}
    todo = [v for v in (ids[:args.first] if args.first else ids) if v not in done]
    print("%s: %d to do (%d already done)" % (model, len(todo), len(done)), flush=True)
    orig, cap, fails = gt.http_json, {}, 0

    def patched(u, body=None, headers=None, timeout=1800):
        if body is not None and extra:
            body = {**body, **extra}
        if KEYV:
            headers = {**(headers or {}), "Authorization": "Bearer " + KEYV}
        resp = orig(u, body, headers, timeout)
        try:
            m = resp["choices"][0]["message"]
            cap["content"] = (m.get("content") or "")[:300]
            cap["reasoning_chars"] = len(m.get("reasoning_content") or "")
            cap["usage"] = resp.get("usage") or {}
        except Exception:
            pass
        return resp

    gt.http_json = patched
    try:
        for i, vid in enumerate(todo):
            cap.clear()
            out, err, t0 = None, None, time.perf_counter()
            try:
                out = gt.llm_classify(args.url, model, prompts[vid])
            except Exception as e:
                err = str(e)[:200]
            secs = round(time.perf_counter() - t0, 1)
            use = cap.get("usage", {})
            row = {"model": model, "id": vid, "llm": out, "secs": secs, "warmup": i == 0 and not done,
                   "tokens_in": use.get("prompt_tokens"), "tokens_out": use.get("completion_tokens")}
            if out is None:
                row.update(error=err, raw=cap.get("content"), reasoning_chars=cap.get("reasoning_chars"))
                fails += 1
            else:
                fails = 0
            OUT.mkdir(exist_ok=True)
            with open(RES, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print("  [%s] %d/%d %6.1fs %s" % (model, i + 1, len(todo), secs,
                  ("%s | gym %s | conf %s" % (",".join(out["genres"]) or "-", out["gym"], out["confidence"]))
                  if out else "NO USABLE ANSWER " + (err or (cap.get("content") or "")[:80])), flush=True)
            if fails >= 3 and i < 5:
                print("  First 3 answers unusable - stopping. See 'raw'/'error' in results.jsonl "
                      "(empty raw + reasoning_chars > 0 means the model 'thinks' instead of answering; "
                      "try --extra with enable_thinking false).")
                break
    finally:
        gt.http_json = orig


def verdicts(gt, prod, ids):
    """model -> {id: llm dict or None}, plus per-row timing info."""
    by, info = {STORED: {v: (prod.get(v) or {}).get("llm") for v in ids}}, {}
    for r in read_results():
        if r["id"] in ids:
            by.setdefault(r["model"], {})[r["id"]] = r["llm"]
            info.setdefault(r["model"], []).append(r)
    return by, info


def report(gt, files, prod, ids, strata):
    by, info = verdicts(gt, prod, ids)
    names = list(by)
    lines = ["# Model comparison (%d-song sample)" % len(ids), "",
             "| model | answered | avg s/song | median s | output tok / total s | recognised | avg conf | avg gym |",
             "|---|---|---|---|---|---|---|---|"]
    for m in names:
        got = [(v, x) for v, x in by[m].items() if x]
        rows = [r for r in info.get(m, []) if not r["warmup"] and r["llm"]]
        secs = [r["secs"] for r in rows]
        tps = [r["tokens_out"] / r["secs"] for r in rows if r.get("tokens_out") and r["secs"] > 0]
        f = lambda x, d=1: ("%.*f" % (d, x)) if x is not None else "-"
        lines.append("| %s | %d/%d | %s | %s | %s | %s | %s | %s |" % (
            m, len(got), len(ids),
            f(statistics.mean(secs)) if secs else "-", f(statistics.median(secs)) if secs else "-",
            f(statistics.mean(tps)) if tps else "-",
            "%d%%" % round(100 * sum(x["recognised"] for _, x in got) / len(got)) if got else "-",
            f(statistics.mean(x["confidence"] for _, x in got), 0) if got else "-",
            f(statistics.mean(x["gym"] for _, x in got), 0) if got else "-"))
    lines += ["", "Agreement between models (only songs both answered). 'model gym>=70' is the raw model rating, "
              "not the final blended score.", "",
              "| A | B | songs | same first genre | any genre shared | avg gym diff | gym>=70 agree |",
              "|---|---|---|---|---|---|---|"]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = [v for v in ids if by[a].get(v) and by[b].get(v)]
            if not both:
                continue
            x, y = (lambda v: by[a][v]), (lambda v: by[b][v])
            first = sum(1 for v in both if x(v)["genres"][:1] == y(v)["genres"][:1])
            anyg = sum(1 for v in both if {g.lower() for g in x(v)["genres"]} & {g.lower() for g in y(v)["genres"]})
            gd = statistics.mean(abs(x(v)["gym"] - y(v)["gym"]) for v in both)
            ga = sum(1 for v in both if (x(v)["gym"] >= 70) == (y(v)["gym"] >= 70))
            lines.append("| %s | %s | %d | %d%% | %d%% | %.0f | %d%% |" % (
                a, b, len(both), 100 * first // len(both), 100 * anyg // len(both), gd, 100 * ga // len(both)))
    lines += ["", "Open `sidebyside.tsv` and judge the rows where models disagree - you know these songs, "
              "no metric beats that."]
    text = "\n".join(lines)
    (OUT / "report.md").write_text(text, encoding="utf-8")
    with open(OUT / "sidebyside.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "stratum", "title", "channel"] + names + ["your verdict"])
        for v in ids:
            tags = gt.read_tags(files[v]) if v in files else {"title": "", "artist": ""}
            cells = []
            for m in names:
                x = by[m].get(v)
                cells.append("%s | gym %s | conf %s | %s" % (", ".join(x["genres"]) or "-", x["gym"], x["confidence"],
                             (x["artist"] + " - " + x["title"]) if x["recognised"] else "not recognised") if x else "-")
            w.writerow([v, strata.get(v, ""), tags["title"], tags["artist"]] + cells + [""])
    print(text)
    print("\nWrote %s and %s" % (OUT / "report.md", OUT / "sidebyside.tsv"))


def main():
    ap = argparse.ArgumentParser(description="Compare LM Studio models on the genre-tagger prompt")
    ap.add_argument("--models", default="", help="comma list of LM Studio model ids, run one after another")
    ap.add_argument("--n", type=int, default=50, help="sample size (only used when the sample is first created)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--first", type=int, default=0, help="only the first K sample songs (smoke test)")
    ap.add_argument("--url", default=default_url(), help="OpenAI-style /v1 base URL (default: config.json ai_backend)")
    ap.add_argument("--extra", default="", help="JSON merged into every request body")
    ap.add_argument("--no-think", action="store_true",
                    help="ask reasoning models (Qwen3.x) not to think: sends chat_template_kwargs enable_thinking=false")
    ap.add_argument("--music-dir", default=DEFAULT_MUSIC)
    ap.add_argument("--state-dir", default=str(HERE), help="where genre-tagger.py keeps its .jsonl files (its --state-dir)")
    ap.add_argument("--report", action="store_true", help="only rebuild the report from saved results")
    args = ap.parse_args()
    extra = json.loads(args.extra) if args.extra else None
    if args.no_think:
        # LM Studio ignores chat_template_kwargs for Qwen3.x; reasoning_effort "none" is what actually turns thinking off
        extra = {**(extra or {}), "reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}

    gt = load_tagger()
    OUT.mkdir(parents=True, exist_ok=True)
    files = {gt.video_id(p): p for p in Path(args.music_dir).rglob("*") if p.suffix.lower() in gt.AUDIO_EXTS}
    state = Path(args.state_dir)
    prod = gt.load_jsonl(state / "genre-results.jsonl")
    if SAMPLE.exists():
        sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
        print("Using existing sample of %d songs (delete %s to draw a new one)." % (len(sample["ids"]), SAMPLE.name))
    else:
        sample = pick_sample(gt, files, prod, args.n, args.seed)
        SAMPLE.write_text(json.dumps(sample, indent=1), encoding="utf-8")
        print("Drew a new sample of %d songs." % len(sample["ids"]))
    ids = [v for v in sample["ids"] if v in files]

    if not args.report:
        models = [m.strip() for m in args.models.split(",") if m.strip()]
        if not models:
            ap.error("give --models (or --report)")
        meta_c, audio_c = gt.load_jsonl(state / "genre-meta.jsonl"), gt.load_jsonl(state / "genre-audio.jsonl")
        prompts = {v: prepare(gt, v, files[v], meta_c, audio_c)[2] for v in ids}
        for m in models:
            run_model(gt, m, ids, prompts, args, extra)
    report(gt, files, prod, ids, sample.get("strata", {}))


if __name__ == "__main__":
    main()
