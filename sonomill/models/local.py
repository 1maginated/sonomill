r"""localmodels.py: the one place that names the local language models Sonomill's pipelines ask for, and a check that
they are really there.

Why (1 Dec 2026, on the original server): models were deleted from LM Studio without a list of who used them. Three ids in
live code no longer existed, and LM Studio answered every call with "400 No models loaded" (one job had failed 1,783 times
before anyone noticed). Also, `lms` matches a model key loosely, so a server id could quietly resolve to a copy on a linked
laptop. Use exact ids, and run the check below after adding or deleting a model.

  python -m sonomill.models.local            exact-id check of every role below and every model id quoted in the live pipeline files
  python -m sonomill.models.local --json     the same as JSON (rows: id, file, where, device, ok)
Read-only: it runs `lms ls --json` (or, without `lms`, asks the configured AI server for its model list) and reads source
files. It loads nothing. Exit code 0 = all found, 1 = something is missing, 2 = no model list could be read.

Roles, in order of precedence: an env var SONO_MODEL_<ROLE> (e.g. SONO_MODEL_TAGGER), then the "local_models" block of
dashboard\config.json (keys big, small, tagger, artist, laptop_big), then the defaults below. The defaults are the small CPU
models INSTALL.md lists for a fresh install; a bigger machine names its own models in config.json. An empty role is not used
and not checked.
"""
import json, os, re, shutil, subprocess, sys, urllib.request
from pathlib import Path

import sonomill.models  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp

DEFAULTS = {
    "BIG": "",                    # a large model (covers, curator, the Ask box); none by default
    "SMALL": "qwen/qwen3.5-4b",   # quick text and vision: playlist box, cover descriptions
    "TAGGER": "",                 # genre-tagger.py --model auto; empty = SMALL (the 4B, as INSTALL.md says)
    "ARTIST": "",                 # artist lookup; empty = whatever artist-tagger.py picks
    "LAPTOP_BIG": "",             # a model on a second machine (laptop_ip), checked only when one is linked
}
_CFG_KEYS = {"big": "BIG", "small": "SMALL", "tagger": "TAGGER", "artist": "ARTIST", "laptop_big": "LAPTOP_BIG"}


def _config():
    try:
        with open(_sp.CONFIG_FILE, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def roles(cfg=None):
    """{ROLE: exact model id or ""}: defaults, then config.json "local_models", then SONO_MODEL_<ROLE>."""
    cfg = _config() if cfg is None else cfg
    r = dict(DEFAULTS)
    blk = cfg.get("local_models") if isinstance(cfg, dict) else None
    if isinstance(blk, dict):
        for k, role in _CFG_KEYS.items():
            v = blk.get(k)
            if isinstance(v, str) and v.strip():
                r[role] = v.strip()
    for role in r:
        v = os.environ.get("SONO_MODEL_" + role)
        if v and v.strip():
            r[role] = v.strip()
    if not r["TAGGER"]:
        r["TAGGER"] = r["SMALL"]
    return r


ROLES = roles()
BIG, SMALL, TAGGER, ARTIST, LAPTOP_BIG = (ROLES[k] for k in ("BIG", "SMALL", "TAGGER", "ARTIST", "LAPTOP_BIG"))
DENSE27 = ARTIST   # the original server's name for the artist-lookup model; kept so its scripts keep working

# Live files whose quoted model ids are checked (missing ones are skipped). One-off test and benchmark scripts are left out
# on purpose: their ids are answer keys in finished result files.
LIVE_FILES = ["covers-new.py", "covers_vlm.py", "covers_vision.py", "servercomfy.py", "sonomill/discovery/curator.py", "sonomill/mixes/playlistbox.py",
              "run-artist-web.ps1", "dashboard/agent-presets.json"]
_ID = re.compile(r"""["']((?:[a-z0-9_.-]+/)?(?:qwen|gemma|ornith|llama|mistral|meta-llama|nemotron|gpt-oss|inkling|glm|phi|granite|minicpm)[a-z0-9_.@/-]*)["']""", re.I)
# Lines naming these go to an external provider (FreeLLMAPI or Gemini), not to the local AI server.
_EXTERNAL_KEYS = ("freellm", "gemini", "nemotron", "gpt-oss")
_EXT_SPAN = re.compile(r"""\(\s*["']freellm["']\s*,\s*["'][^"']*["']\s*\)|["']kind["']\s*:\s*["']freellm["']\s*,\s*["']model["']\s*:\s*["'][^"']*["']""")


def _lms_exe():
    return shutil.which("lms") or str(Path.home() / ".lmstudio" / "bin" / ("lms.exe" if os.name == "nt" else "lms"))


def parse_lms(text):
    """`lms ls --json` output -> {id: {"local", "laptop"}} (a model with a deviceIdentifier lives on a linked machine)."""
    out = {}
    for m in json.loads(text or "[]"):
        out.setdefault(m["modelKey"], set()).add("laptop" if m.get("deviceIdentifier") else "local")
    return out


def _http_get(url, timeout=15):
    h = {}
    try:
        from sonomill.core import sonokeys
        h.update(sonokeys.llm_headers(url))
    except Exception:
        pass
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def available(timeout=60, lms_exe=None, http_get=None):
    """{id: set of places} for every model the AI server offers, or None when no list could be read.
    `lms ls --json` says which machine holds each model ("local" or "laptop"); without `lms` (Ollama, a remote server,
    Docker) the OpenAI-style /v1/models list is used and every id counts as "any"."""
    exe = lms_exe or _lms_exe()
    if os.path.isfile(exe):
        try:
            r = subprocess.run([exe, "ls", "--json"], capture_output=True, text=True, timeout=timeout,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode == 0:
                return parse_lms(r.stdout)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            pass
    base = _sp.LLM_BASE
    if not base:
        return None
    try:
        data = (http_get or _http_get)(base.rstrip("/") + "/models").get("data", [])
        return {m["id"]: {"any"} for m in data if m.get("id")}
    except Exception:
        return None


def _external_line(line):
    low = line.lower()
    return any(k in low for k in _EXTERNAL_KEYS) and "local" not in low and "lmstudio" not in low


def scan(root=None):
    """[{id, file, where}] for every model id quoted in the live files under root (default: this folder)."""
    root = Path(root or sonomill.models.app_folder())
    rows = []
    for rel in LIVE_FILES:
        p = root / rel
        if not p.exists():
            continue
        if rel.endswith(".json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                continue
            for t in d.get("tasks", []):
                if t.get("backend") in ("lmstudio", "laptop"):
                    rows += [{"id": m, "file": rel, "where": "preset " + t["id"]} for m in t.get("models", [])]
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.lstrip().startswith("#") or _external_line(line):
                continue
            code = _EXT_SPAN.sub("", line.split(" #", 1)[0])
            for m in _ID.finditer(code):
                rows.append({"id": m.group(1), "file": rel, "where": "line %d" % n})
    return rows


def check(have=None, roles=None, root=None):
    """Every role and scanned id, with device ("local", "laptop", "any", "missing") and ok (True, False, or None when it is a
    laptop row and no laptop is linked)."""
    have = available() if have is None else have
    roles = ROLES if roles is None else roles
    rows = [{"id": v, "file": "sonomill/models/local.py", "where": "role " + k} for k, v in roles.items() if v] + scan(root)
    laptop_linked = any("laptop" in d for d in have.values())
    lap_id = roles.get("LAPTOP_BIG") or ""
    for r in rows:
        devs = have.get(r["id"], set())
        r["device"] = "+".join(sorted(devs)) or "missing"
        need_laptop = r["where"] in ("role LAPTOP_BIG", "preset laptop") or "laptop" in r["id"] or (lap_id and r["id"] == lap_id)
        if "any" in devs:
            r["ok"] = True
        elif need_laptop and not laptop_linked:
            r["ok"] = None
        else:
            r["ok"] = ("laptop" if need_laptop else "local") in devs
    return rows


def exit_code(rows):
    return 1 if any(r["ok"] is False for r in rows) else 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    have = available()
    if have is None:
        print("Could not read a model list: `lms` is not installed and the AI server (%s) did not answer." % _sp.LLM_BASE)
        return 2
    rows = check(have)
    if "--json" in argv:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            mark = "skip" if r["ok"] is None else ("ok" if r["ok"] else "MISS")
            print("%-4s %-34s %-8s %s (%s)" % (mark, r["id"], r["device"], r["file"], r["where"]))
        print("\n%d ids checked, %d missing" % (len(rows), sum(1 for r in rows if r["ok"] is False)))
    return exit_code(rows)


if __name__ == "__main__":
    sys.exit(main())
