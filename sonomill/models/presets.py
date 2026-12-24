r"""model_presets.py (14 Dec 2026, roadmap item 38): a "light" model preset for lower-spec PCs, and a suggestion from the
machine's memory, processor and graphics card.

Two presets:
  standard  the repo defaults: the 4 B model for tagging and the playlist box, the Ask box on ai_model, cover AI as set on
            the Covers page.
  light     one 2 B model (Qwen3.5 2B, about 2 GB) for tagging, the playlist box and the Ask box, no large model, cover AI
            off. It runs on a 4-core CPU with 8 GB of RAM. Smaller models give weaker playlist answers and rougher tags.

The suggestion uses the numbers in INSTALL.md#hardware: the small AI models on CPU want 4 cores and 16 GB of RAM, so less
than that suggests light; an NVIDIA card with 8 GB or more of its own memory suggests standard either way.

  python -m sonomill.models.presets                     this machine, the preset in use and the suggested one
  python -m sonomill.models.presets --apply light       switch to the light preset (or --apply standard to go back)
  python -m sonomill.models.presets --json              the same as JSON

Applying light writes the model names into config.json (local_models small/tagger/big, playlist_box model, assistant model,
cover_processing ai_where) and keeps what was there before under "model_preset_prev", so --apply standard puts it all back.
The model itself still has to be in LM Studio (load qwen/qwen3.5-2b there); with Ollama, `python -m sonomill.models.extras sync` downloads
it for the extras that are on. Each job picks up the change at its next run; the dashboard within a minute.
Standard library only (nvidia-smi is used when it is there).
"""
import argparse, contextlib, json, os, subprocess, sys
from pathlib import Path

import sonomill.models  # noqa: F401,E402  (puts the app folder on the import path)
from sonomill.core.durable import replace_retry  # noqa: E402
HERE = sonomill.models.app_folder()

CONFIG = Path(os.environ.get("SONO_CONFIG") or HERE / "dashboard" / "config.json")
KEY = "model_preset"
PREV_KEY = "model_preset_prev"
NAMES = ("standard", "light")

# The light model by backend. Checked 14 Dec 2026: Qwen/Qwen3.5-2B and lmstudio-community/Qwen3.5-2B-GGUF on Hugging Face,
# qwen3.5:2b in the Ollama library.
LIGHT_MODEL = {"lmstudio": "qwen/qwen3.5-2b", "ollama": "qwen3.5:2b"}
STANDARD_MODEL = {"lmstudio": "qwen/qwen3.5-4b", "ollama": "qwen3:4b"}

# (block, key) -> value under the light preset; "{m}" is the light model for the backend.
LIGHT_SETTINGS = [
    (("local_models", "small"), "{m}"),
    (("local_models", "tagger"), "{m}"),
    (("local_models", "big"), ""),
    (("playlist_box", "model"), "{m}"),
    (("assistant", "model"), "{m}"),
    (("cover_processing", "ai_where"), "off"),
]

ABOUT = {
    "standard": {"label": "Standard",
                 "what": "The 4 B model for tagging and the playlist box. Cover AI follows the Covers page.",
                 "needs": "4 cores and 16 GB of RAM, or a graphics card with 8 GB",
                 "note": ""},
    "light": {"label": "Light",
              "what": "One 2 B model for tagging, the playlist box and the Ask box. No large model, and cover AI is off.",
              "needs": "4 cores and 8 GB of RAM",
              "note": "Smaller models give weaker playlist answers and rougher genre tags."},
}

MIN_RAM_GB = 15        # INSTALL.md says 16 GB; a 16 GB PC reports a little under that as usable memory
MIN_CORES = 4
GPU_VRAM_GB = 8


# ---- hardware ----------------------------------------------------------------------------------------------------------
def _ram_bytes():
    try:
        from sonomill.ops import sysstat
        m = sysstat.mem()
        return m[0] if m else None
    except Exception:
        return None


def _vram_gb(timeout=8):
    """Memory of the largest NVIDIA card in GB, or None (no card, no driver, or nvidia-smi not found)."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    mib = []
    for line in (r.stdout or "").splitlines():
        try:
            mib.append(float(line.strip()))
        except ValueError:
            pass
    return round(max(mib) / 1024, 1) if mib else None


def detect():
    """{"ram_gb", "cores", "vram_gb"}; None for anything that can't be read."""
    ram = _ram_bytes()
    return {"ram_gb": round(ram / 1024 ** 3, 1) if ram else None, "cores": os.cpu_count() or None, "vram_gb": _vram_gb()}


def suggest(hw):
    """-> (preset name, one plain sentence why)."""
    ram, cores, vram = hw.get("ram_gb"), hw.get("cores"), hw.get("vram_gb")
    if vram and vram >= GPU_VRAM_GB:
        return "standard", "This computer has a graphics card with %g GB, enough for the standard models." % vram
    if ram is None and cores is None:
        return "standard", "Sonomill couldn't read this computer's memory, so it keeps the standard models."
    small = []
    if ram is not None and ram < MIN_RAM_GB:
        small.append("%g GB of RAM" % ram)
    if cores is not None and cores < MIN_CORES:
        small.append("%d processor cores" % cores)
    if small:
        return "light", ("This computer has %s, so the light models will run more smoothly. Smaller models give weaker "
                         "playlist answers." % " and ".join(small))
    return "standard", "This computer has enough memory and cores for the standard models."


# ---- config ------------------------------------------------------------------------------------------------------------
def _read():
    try:
        d = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(raw):
    tmp = CONFIG.with_name(CONFIG.name + ".tmp")
    tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    replace_retry(tmp, CONFIG)


def _lock():
    try:
        from sonomill.core.config_lock import lock_config
        return lock_config(CONFIG)
    except Exception:
        return contextlib.nullcontext()


def backend(raw=None):
    b = str((raw if raw is not None else _read()).get("ai_backend") or "lmstudio").strip().lower()
    return "ollama" if b == "ollama" else "lmstudio"


def current(raw=None):
    v = (raw if raw is not None else _read()).get(KEY)
    return v if v in NAMES else "standard"


def _path(block, key):
    return "%s.%s" % (block, key)


def apply(name, backend=None):
    """Switch to a preset. -> the preset now in force. ValueError for an unknown name."""
    if name not in NAMES:
        raise ValueError("unknown preset %r (use %s)" % (name, " or ".join(NAMES)))
    with _lock():
        raw = _read()
        if name == "light":
            m = LIGHT_MODEL[backend or globals()["backend"](raw)]
            prev = raw.get(PREV_KEY) if current(raw) == "light" and isinstance(raw.get(PREV_KEY), dict) else {}
            for (block, key), val in LIGHT_SETTINGS:
                blk = raw.get(block) if isinstance(raw.get(block), dict) else {}
                p = _path(block, key)
                if p not in prev:
                    prev[p] = [block in raw and key in blk, blk.get(key)]
                blk = dict(blk)
                blk[key] = val.format(m=m)
                raw[block] = blk
            raw[PREV_KEY] = prev
        else:
            prev = raw.pop(PREV_KEY, None)
            for p, (had, val) in (prev or {}).items():
                block, key = p.split(".", 1)
                blk = dict(raw.get(block)) if isinstance(raw.get(block), dict) else {}
                if had:
                    blk[key] = val
                else:
                    blk.pop(key, None)
                if blk:
                    raw[block] = blk
                else:
                    raw.pop(block, None)
        raw[KEY] = name
        _write(raw)
    return name


def status(backend=None, hw=None):
    raw = _read()
    b = backend or globals()["backend"](raw)
    hw = detect() if hw is None else hw
    sug, why = suggest(hw)
    presets = []
    for n in NAMES:
        a = dict(ABOUT[n], id=n, model=(LIGHT_MODEL if n == "light" else STANDARD_MODEL)[b])
        presets.append(a)
    return {"current": current(raw), "suggested": sug, "why": why, "hardware": hw, "backend": b, "presets": presets}


def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", choices=NAMES)
    ap.add_argument("--backend", choices=("lmstudio", "ollama"), help="model names for this backend (default: ai_backend)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.apply:
        apply(a.apply, backend=a.backend)
        out("Model preset is now %s." % a.apply)
        if a.apply == "light":
            m = LIGHT_MODEL[a.backend or backend()]
            out("Load %s in your AI app (with Ollama: python -m sonomill.models.extras sync for the extras that are on)." % m)
        return 0
    s = status(backend=a.backend)
    if a.json:
        out(json.dumps(s, indent=2))
        return 0
    hw = s["hardware"]
    out("This computer: %s RAM, %s cores, %s" % ("%g GB" % hw["ram_gb"] if hw["ram_gb"] else "unknown",
                                                hw["cores"] or "unknown",
                                                "graphics card %g GB" % hw["vram_gb"] if hw["vram_gb"] else "no NVIDIA card found"))
    out("Model preset in use: %s" % s["current"])
    out("Suggested: %s. %s" % (s["suggested"], s["why"]))
    if s["suggested"] != s["current"]:
        out("Switch with: python -m sonomill.models.presets --apply %s" % s["suggested"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
