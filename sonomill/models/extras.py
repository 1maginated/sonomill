r"""models.py (30 Nov 2026, packaging): heavy extras download their models only when you switch them on.

Switches live in config.json "extras" (or SONO_EXTRAS_<NAME>=1), all off on a new install:

    "extras": {"tagger": false, "chat": false}

    python -m sonomill.models.extras list     every extra, whether it is on, and the model it needs
    python -m sonomill.models.extras sync     download the models of the extras that are on (the scheduler runs this a minute after start)

With the light model preset (model_presets.py --apply light) both extras use one 2 B model instead.

With ai_backend "ollama" the model is pulled through Ollama's own API (POST /api/pull), so nothing is downloaded by hand.
With LM Studio (or the laptop, or any other server) Sonomill cannot download for you: sync prints which model to load there.
Models are never deleted here; switching an extra off just stops using it (remove it with `ollama rm <model>`).
Standard library only.
"""
import argparse, json, os, sys, urllib.request
from pathlib import Path

import sonomill.models  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths

# name -> what it is for, and the model each backend needs. Kept small on purpose: CPU-first defaults that fit 8 GB of RAM.
EXTRAS = {
    "tagger": {"what": "genre and artist tagging with a small local model (genre-tagger.py)",
               "ollama": "qwen3:4b", "lmstudio": "qwen/qwen3.5-4b"},
    "chat": {"what": "the dashboard Ask box and the brain's playlist names",
             "ollama": "qwen3:8b", "lmstudio": "qwen/qwen3.5-9b"},
}


def model_for(name, backend, preset=None):
    """The model an extra needs on this backend. 14 Dec 2026 (roadmap item 38): the light preset (model_presets.py) swaps
    both extras for one 2 B model."""
    if preset is None:
        try:
            from sonomill.models import presets as model_presets
            preset = model_presets.current()
        except Exception:
            preset = "standard"
    key = "ollama" if backend == "ollama" else "lmstudio"
    if preset == "light":
        from sonomill.models import presets as model_presets
        return model_presets.LIGHT_MODEL[key]
    return EXTRAS[name][key]


def enabled(name):
    from sonomill.ops import scheduler
    return scheduler.extra_on(name)


def ollama_root():
    base = sonopaths.llm_base("ollama")
    return base[:-3] if base and base.endswith("/v1") else base


def have_ollama(model, root=None, timeout=10):
    try:
        with urllib.request.urlopen((root or ollama_root()) + "/api/tags", timeout=timeout) as r:
            names = {m.get("name") for m in json.loads(r.read().decode("utf-8")).get("models", [])}
        return model in names or (model + ":latest") in names
    except Exception:
        return False


def pull_ollama(model, root=None, timeout=7000, out=print):
    body = json.dumps({"model": model, "stream": True}).encode("utf-8")
    rq = urllib.request.Request((root or ollama_root()) + "/api/pull", data=body, headers={"Content-Type": "application/json"})
    last = ""
    with urllib.request.urlopen(rq, timeout=timeout) as r:
        for line in r:
            try:
                st = json.loads(line.decode("utf-8")).get("status", "")
            except ValueError:
                continue
            if st != last:
                out("  %s: %s" % (model, st))
                last = st
    return last == "success"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "sync"])
    a = ap.parse_args(argv)
    backend = sonopaths.AI_BACKEND
    if a.cmd == "list":
        print("ai_backend: %s (%s)" % (backend, sonopaths.LLM_BASE or "off"))
        for n, e in EXTRAS.items():
            print("  %-8s %-4s %-12s %s" % (n, "on" if enabled(n) else "off", model_for(n, backend),
                                            e["what"]))
        return 0
    on = [n for n in EXTRAS if enabled(n)]
    if not on:
        print("no extras switched on; nothing to download")
        return 0
    if backend == "off":
        print("ai_backend is off; extras %s need a model backend" % ", ".join(on))
        return 0
    bad = 0
    for n in on:
        if backend == "ollama":
            m = model_for(n, "ollama")
            if have_ollama(m):
                print("%s: %s already there" % (n, m))
                continue
            print("%s: downloading %s through Ollama" % (n, m))
            try:
                if not pull_ollama(m):
                    bad += 1
            except Exception as e:
                print("%s: download failed: %s" % (n, e))
                bad += 1
        else:
            print("%s: load %s in %s yourself (%s); Sonomill only downloads models through Ollama"
                  % (n, model_for(n, backend), backend, sonopaths.LLM_BASE))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
