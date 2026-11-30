r"""Stage 2b: offline re-tiering of the saved web-test results (no LM Studio, no search credits, no music files touched).
Re-applies stricter tier rules to results-*.jsonl and scores them with accent folding and artist-aliases.tsv.
Rules (switched on one at a time so each one's effect is visible):
  fold  scoring ignores accents and uses artist-aliases.tsv (Fousheé = Foushee, Катя Лель = Katya Lel)
  r1    verified / likely2 need at least one non-search source (description, MusicBrainz, iTunes or Deezer); search results alone cap at likely1
  r2    judge's evidence phrase not found in the evidence text caps at likely1
  r3    judge disagrees with today's proposal and today's proposal has non-search support caps at likely1
Only verified and likely2 are auto-eligible; likely1 goes to the review sheet as a proposal; nothing is written to a music file.
usage: python artist-tier-v2.py   (run in C:\navidrome)  -> prints tables; writes artist-web-test\retier-v2.md and proposals-v2-*.tsv
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import sys, os, re, json, unicodedata, importlib.util
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

ROOT = str(_sp.NAV)
OUT = os.path.join(ROOT, "artist-web-test")
spec = importlib.util.spec_from_file_location("awt", os.path.join(ROOT, "artist-web-test.py"))
awt = importlib.util.module_from_spec(spec); spec.loader.exec_module(awt)

FILES = [("Qwen3.6-35B-A3B + Tavily", "results-qwen3-6-35b-a3b-tavily.jsonl"),
         ("Qwen3.8-27B + Tavily", "results-qwen-qwen3-8-27b-tavily.jsonl"),
         ("Qwen3.6-35B-A3B, no search", "results-qwen3-6-35b-a3b.jsonl")]
CONFIGS = [("0 recorded tiers, old scoring", dict(fold=False, v2=False, r1=False, r2=False, r3=False)),
           ("1 + accent/alias scoring", dict(fold=True, v2=False, r1=False, r2=False, r3=False)),
           ("2 + r1 search alone caps at likely1", dict(fold=True, v2=True, r1=True, r2=False, r3=False)),
           ("3 + r2 missing evidence phrase caps", dict(fold=True, v2=True, r1=True, r2=True, r3=False)),
           ("4 + r3 keep today's supported answer (tested, not adopted)", dict(fold=True, v2=True, r1=True, r2=True, r3=True))]
FINAL = CONFIGS[3][1]   # r1 + r2 adopted; r3 (config 4) removed no wrong answer in the test and only moved right answers out of auto, so it stays off


def fold(s):
    s = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "", s)


def load_aliases():
    al = {}
    p = os.path.join(ROOT, "artist-aliases.tsv")
    if os.path.exists(p):
        for ln in open(p, encoding="utf-8-sig").read().splitlines()[1:]:
            c = ln.split("\t")
            if len(c) >= 3 and c[0] == "alias":
                for a, b in ((c[1], c[2]), (c[2], c[1])):
                    al.setdefault(fold(a), set()).add(fold(b))
    return al


AL = load_aliases()


def names_of(name):
    return {fold(name)} | AL.get(fold(name), set())


def verdict2(proposed, truth):
    if truth is None: return None
    tn = fold(truth)
    for pn in names_of(proposed):
        if not pn or pn not in tn: continue
        if any(pn in fold(truth[max(0, m.start() - 14): m.end() + 14]) for m in re.finditer(r"remix", truth, re.I)): continue
        return True
    return False


def right(name, r, cfg):
    if not name: return False
    return bool(verdict2(name, r["truth"]) if cfg["fold"] else awt.verdict(name, r["truth"]))


def support(r, name):
    ev = r["ev"]; ns = names_of(name)
    has = lambda text: any(n and n in fold(text) for n in ns)
    strong = set()
    if has(ev.get("desc", "")): strong.add("desc")
    if any(has(" ".join(h["artists"])) for h in ev.get("mb", [])): strong.add("mb")
    for h in ev.get("cat", []):
        if has(h["artist"]): strong.add(h["src"])
    search = {w.get("domain") or w["title"] for w in ev.get("web", []) if has(w["title"] + " " + w["snippet"])}
    return strong, search


def same(a, b):
    fa, fb = fold(a), fold(b)
    return bool(fa and fb) and (fa == fb or fa in fb or fb in fa or bool(names_of(a) & names_of(b)))


def tier_of(r, cfg):
    g = r["g"]
    if not cfg["v2"]: return g["web_tier"] if g["accepted"] else "none"
    if not g["accepted"]: return "none"
    strong, search = support(r, g["primary"])
    ns, nw = len(strong), len(search)
    need_strong = cfg["r1"]
    if "mb" in strong and ns + nw >= 2: t = "verified"
    elif ns + nw >= 2 and (ns >= 1 or not need_strong): t = "likely2"
    elif ns + nw >= 1: t = "likely1"
    else: t = "none"
    if cfg["r2"] and g.get("evidence_ok") is False and t in ("verified", "likely2"): t = "likely1"
    if cfg["r3"] and t in ("verified", "likely2") and r.get("today") and not same(r["today"], g["primary"]):
        if support(r, r["today"])[0]: t = "likely1"
    return t


def metrics(rows, cfg):
    sc = [r for r in rows if r["truth"] is not None]; n = len(sc)
    tiers = [(r, tier_of(r, cfg)) for r in sc]
    auto = [(r, t) for r, t in tiers if t in ("verified", "likely2")]
    prop = [(r, t) for r, t in tiers if t == "likely1"]
    a_right = sum(right(r["g"]["primary"], r, cfg) for r, t in auto)
    p_right = sum(right(r["g"]["primary"], r, cfg) for r, t in prop)
    comb = sum(right(r["g"]["primary"] if t in awt.WEB_TIERS else r["today"], r, cfg) for r, t in tiers)
    lost = sum(1 for r, t in auto if right(r["today"], r, cfg) and not right(r["g"]["primary"], r, cfg))
    return dict(n=n, auto_n=len(auto), auto_right=a_right, auto_wrong=len(auto) - a_right, prop_n=len(prop), prop_right=p_right,
                comb=comb, lost=lost, today=sum(right(r["today"], r, cfg) for r in sc))


def load_rows(fn):
    p = os.path.join(OUT, fn)
    rows = {}
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            try: j = json.loads(line); rows[j["id"]] = j
            except ValueError: pass
    return list(rows.values())


def halves():
    h = {}
    for tag, p in (("A", awt.SHEETS[0]), ("B", awt.SHEETS[1])):
        for r in awt.load_sheet(p):
            if r["tier"] in awt.HARD: h[r["id"]] = tag
    return h


def proposals(rows, model, path):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\t".join(["id", "action", "tier_v2", "title", "uploader", "today", "judge", "version", "sources", "evidence phrase", "your label (test only)", "judge right"]) + "\n")
        for r in rows:
            t = tier_of(r, FINAL); g = r["g"]
            if not g["accepted"]: act = "skip"
            else: act = "auto-candidate" if t in ("verified", "likely2") else ("review" if t == "likely1" else "skip")
            try: pj = json.loads(r.get("raw") or "{}")
            except ValueError: pj = {}
            strong, search = support(r, g["primary"]) if g["accepted"] else (set(), set())
            src = ",".join(sorted(strong)) + (" +%d web" % len(search) if search else "")
            jr = "" if r["truth"] is None or not g["accepted"] else ("yes" if right(g["primary"], r, FINAL) else "no")
            row = [r["id"], act, t, r["title"], r["uploader"], r.get("today", ""), g["primary"] or "", str(pj.get("version", "")), src, str(pj.get("evidence", "")), r["truth"] or "", jr]
            f.write("\t".join(x.replace("\t", " ").replace("\n", " ") for x in row) + "\n")


def main():
    hv = halves()
    L = ["# Stage 2b: offline re-tiering of the saved web-test results", "",
         "No model call and no search credit: the saved evidence and judge answers are re-tiered with the rules below. Rows scored: those with a usable label (79). 'Auto' = verified or likely2, 'proposal' = likely1 (review sheet).", "",
         "**Caution:** the rules were chosen after looking at these same rows, so the numbers are optimistic. The A/B split at the end (A = first labelled sample, B = held-out sample) is the only check on that, and it is small.", ""]
    for label, fn in FILES:
        rows = load_rows(fn)
        if not rows: continue
        L += ["## " + label, "", "| Rules | auto n | auto right | auto wrong (of all rows) | proposals right | today's right answers overridden | combined right |", "|---|---|---|---|---|---|---|"]
        for cname, cfg in CONFIGS:
            m = metrics(rows, cfg)
            L.append("| %s | %d | %d | %d (%.1f%%) | %d of %d | %d | %d of %d (%d%%) |" % (cname, m["auto_n"], m["auto_right"], m["auto_wrong"], 100.0 * m["auto_wrong"] / max(m["n"], 1),
                     m["prop_right"], m["prop_n"], m["lost"], m["comb"], m["n"], 100 * m["comb"] // max(m["n"], 1)))
        L += ["", "Final rules (r1 + r2) split by sample:", "", "| Sample | rows | auto n | auto right | auto wrong | proposals right | combined right |", "|---|---|---|---|---|---|---|"]
        for tag in ("A", "B", "A+B"):
            sub = [r for r in rows if tag == "A+B" or hv.get(r["id"]) == tag]
            m = metrics(sub, FINAL)
            L.append("| %s | %d | %d | %d | %d (%.1f%%) | %d of %d | %d of %d (%d%%) |" % (tag, m["n"], m["auto_n"], m["auto_right"], m["auto_wrong"], 100.0 * m["auto_wrong"] / max(m["n"], 1),
                     m["prop_right"], m["prop_n"], m["comb"], m["n"], 100 * m["comb"] // max(m["n"], 1)))
        L.append("")
        if "tavily" in fn:
            pp = os.path.join(OUT, "proposals-v2-%s.tsv" % awt.slug(label)); proposals(rows, label, pp); L += ["Review sheet written: " + pp, ""]
        wrong = [(r, tier_of(r, FINAL)) for r in rows if r["truth"] is not None and tier_of(r, FINAL) in ("verified", "likely2") and not right(r["g"]["primary"], r, FINAL)]
        if wrong:
            L += ["Still wrong at verified or likely2 under the final rules:", ""]
            for r, t in wrong: L.append("- %s (%s) %s: judge %s, your label %s; today %s" % (r["id"], t, r["title"][:40].replace("|", "/"), r["g"]["primary"], (r["truth"] or "")[:40], r.get("today") or "-"))
            L.append("")
    open(os.path.join(OUT, "retier-v2.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
