r"""sonomill/covers/settings.py, was cover_settings.py. Cover processing settings (2 Dec 2026): how Sonomill turns a thumbnail into a square cover, chosen by an admin.

Lives in the "cover_processing" block of dashboard\config.json (the existing "covers" key is the covers *folder*).
The Admin tab shows it under Settings > Covers (dashboard/panels/cover_settings.py, static/app/js/pages/settings.js).

Every cover goes through four stages:
  1. Official art (optional). A strict MusicBrainz match with Cover Art Archive front art replaces the thumbnail and
     nothing else runs on it. "official_uploads" only does this for official uploads (" - Topic", VEVO, the artist's
     own channel), never for edits such as nightcore, slowed or AMVs; "all_matches" does it for every strict match.
  2. Clean-up (always on, CPU): trim bars, reject YouTube's grey placeholder, find a picture sitting on a blurred copy.
  3. Shape: square | wide | wide_title | inset_rect | text_card. The 12 types of the thumbnail taxonomy report fold
     into these five (cover_router.classify).
  4. A method per shape, from a preset (light, balanced, best) or chosen one by one (custom).

AI outpaint is never required: with ai_where "off" every AI method falls back to a CPU method (FALLBACK), so a
CPU-only install works with any preset and downloads no model.
"""
import json, os, re, time
from pathlib import Path
import sonomill.covers  # noqa: E402  (puts the app folder on the import path)
from sonomill.core.config_lock import lock_config  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

CONFIG = Path(os.environ.get("SONO_CONFIG") or sonomill.covers.app_folder() / "dashboard" / "config.json")
BLOCK = "cover_processing"

SHAPES = ("square", "wide", "wide_title", "inset_rect", "text_card")
SHAPE_LABEL = {
    "square": "Already square, or square art on a frame",
    "wide": "Wide picture: a subject, group or scene",
    "wide_title": "Wide picture with a big title",
    "inset_rect": "Non-square picture on a blurred frame",
    "text_card": "Text-only lyric card",
}

# methods each admin-choosable shape accepts ("square" is always cropped to the square: nothing else makes sense)
METHODS = {
    "wide": ("centre_crop", "smart_crop", "smart_crop_or_ai", "blur_fill", "mirror_fill", "ai_outpaint"),
    "wide_title": ("auto", "centre_crop", "smart_crop", "blur_fill", "mirror_fill", "ai_outpaint"),
    "inset_rect": ("smart_crop", "panel_blur", "panel_mirror", "smart_outpaint"),
    "text_card": ("blur_fill", "mirror_fill", "ai_outpaint"),
}
METHOD_LABEL = {
    "crop_square": "Crop to the square",
    "centre_crop": "Centre crop",
    "smart_crop": "Smart crop (faces and subject)",
    "smart_crop_or_ai": "Smart crop, AI outpaint if a face would be cut",
    "blur_fill": "Blur fill (keep the whole picture)",
    "mirror_fill": "Mirror fill (keep the whole picture)",
    "ai_outpaint": "AI outpaint top and bottom",
    "auto": "Crop if the title fits, otherwise fill",
    "panel_blur": "Crop the panel, then blur fill",
    "panel_mirror": "Crop the panel, then mirror fill",
    "smart_outpaint": "Crop the panel, then AI outpaint all sides",
}
AI_METHODS = {"ai_outpaint", "smart_outpaint", "smart_crop_or_ai"}
FALLBACK = {"ai_outpaint": "fill", "smart_outpaint": "panel_fill", "smart_crop_or_ai": "smart_crop"}   # when AI is off

PRESETS = {
    # CPU only, never AI; two tiny detectors (faces, text; <3 MB) download once; ~0.1 s a cover
    "light": {"wide": "smart_crop", "wide_title": "auto", "inset_rect": "panel_blur", "text_card": "blur_fill"},
    # like light, but "auto" fills illustrated title cards with AI when AI is on (live action keeps the CPU fill)
    "balanced": {"wide": "smart_crop", "wide_title": "auto", "inset_rect": "panel_blur", "text_card": "mirror_fill"},
    # AI wherever a crop would lose something. Text cards keep the blur fill: in tests (2 Dec) AI drew flat bands with
    # visible seams around plain lettering, so AI on text cards is a Custom choice only.
    "best": {"wide": "smart_crop_or_ai", "wide_title": "ai_outpaint", "inset_rect": "smart_outpaint", "text_card": "blur_fill"},
}
PRESET_LABEL = {"light": "Light", "balanced": "Balanced", "best": "Best", "custom": "Custom"}

DEFAULTS = {
    "enabled": True,
    "preset": "light",               # light | balanced | best | custom (custom uses "shapes")
    "shapes": dict(PRESETS["light"]),
    "official_art": "off",           # off | official_uploads | all_matches
    "fill": "blur",                  # the CPU fill "auto" and the AI fallbacks use: blur | mirror
    "ai_where": "off",               # off | local (this computer's GPU) | remote (ComfyUI on another computer) | cloud
    # 24 Dec 2026 (roadmap 77): more places that paint at the same time (sonomill/covers/lanes.py), each with its own hours
    # when it has any ("" or missing = the quiet hours below), and a busy check for this computer. The other computer keeps
    # its Worker rules.
    "ai_also": [],                   # any of local | remote | cloud, besides ai_where
    "ai_hours": {},                  # {"remote": "02:00-05:00"}; only counts when more than one place paints
    "ai_local_busy": False,          # don't start a cover on this computer while it is busy
    # 18 Dec 2026 (roadmap 58): a hosted image service with the owner's own key (sonomill/covers/cloud.py). "cloud" uses only
    # it; ai_cloud_fallback lets local/remote use it on a night ComfyUI doesn't answer. Off unless the owner picks it.
    "ai_cloud_fallback": False,
    "ai_cloud_per_day": 70,          # covers sent to the cloud per UTC day (Cloudflare's free allowance resets at 00:00 UTC)
    "ai_model": "flux2_klein_4b",    # flux2_klein_4b (~8.4 GB VRAM) | sdxl_controlnet (8 GB cards)
    "ai_live_action": False,         # also outpaint real people (AI may draw odd faces at the edges)
    "ai_quiet_hours_only": True,
    "ai_quiet_hours": "01:00-07:00",  # when the AI job may run (cover_ai.py), this computer's local time
    "ai_per_night": 50,
    # AI covers wait on Library > Cover review until an admin approves them. False: they go into the songs by themselves,
    # except one that shows a line, and the page lists them with an Undo (24 Dec 2026, roadmap 89)
    "hold_ai_for_review": True,
    "ai_unheld_since": 0,            # when it was switched off; written by save(). Covers painted before then still wait
    # 13 Dec 2026 (roadmap item 19, bug 7): how the kept picture meets the painted part. repaint = the model's picture as it
    # is (no seam; the kept part may be a little softer); keep_original = paste the original back (sharpest kept part, but a
    # visible edge where it meets the painted part); blend = a wider, colour-matched transition between the two
    "ai_edge": "repaint",
}
CHOICES = {
    "preset": tuple(PRESET_LABEL),
    "official_art": ("off", "official_uploads", "all_matches"),
    "fill": ("blur", "mirror"),
    "ai_where": ("off", "local", "remote", "cloud"),
    "ai_model": ("flux2_klein_4b", "sdxl_controlnet"),
    "ai_edge": ("repaint", "keep_original", "blend"),
}
EDITABLE = tuple(k for k in DEFAULTS if k != "ai_unheld_since")
PLACES = ("local", "remote", "cloud")
_HOURS = re.compile(r"^\s*([01]\d|2[0-3]):[0-5]\d\s*-\s*([01]\d|2[0-3]):[0-5]\d\s*$")

_cache = {"t": 0.0, "mt": None, "v": None}


def _raw():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def _bool(v, d):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return True if s in ("1", "true", "on", "yes") else False if s in ("0", "false", "off", "no") else d


def clean(blk):
    """Any dict -> a complete, valid settings dict (unknown keys dropped, bad values replaced by the default)."""
    blk = blk if isinstance(blk, dict) else {}
    out = {}
    for k, d in DEFAULTS.items():
        v = blk.get(k, d)
        if k == "shapes":
            src = v if isinstance(v, dict) else {}
            v = {s: (src.get(s) if src.get(s) in METHODS[s] else PRESETS["light"][s]) for s in METHODS}
        elif k == "ai_also":
            v = [p for p in PLACES if p in v] if isinstance(v, (list, tuple)) else []
        elif k == "ai_hours":
            v = {p: v[p].strip() for p in PLACES if isinstance(v.get(p), str) and _HOURS.match(v[p])} if isinstance(v, dict) else {}
        elif k == "ai_quiet_hours":
            v = v if isinstance(v, str) and _HOURS.match(v) else d
        elif k in CHOICES:
            v = v if v in CHOICES[k] else d
        elif isinstance(d, bool):
            v = _bool(v, d)
        elif isinstance(d, int):
            try:
                v = max(0, min(10 ** 12 if k == "ai_unheld_since" else 10000, int(float(v))))
            except (TypeError, ValueError):
                v = d
        out[k] = v
    return out


def load(refresh=False):
    """The settings, re-read when config.json changes (or at most every 10 s)."""
    try:
        mt = CONFIG.stat().st_mtime
    except OSError:
        mt = None
    now = time.time()
    if refresh or _cache["v"] is None or mt != _cache["mt"] or now - _cache["t"] > 10:
        _cache.update(t=now, mt=mt, v=clean(_raw().get(BLOCK)))
    v = _cache["v"]
    return dict(v, shapes=dict(v["shapes"]), ai_also=list(v["ai_also"]), ai_hours=dict(v["ai_hours"]))


def comfyui_url(raw=None):
    """Address of the ComfyUI server used when ai_where is "remote": config.json "comfyui_url", else the laptop's ComfyUI."""
    raw = _raw() if raw is None else raw
    u = str(raw.get("comfyui_url") or os.environ.get("SONO_COMFYUI_URL") or "").strip()
    if u:
        return u
    ip = str(raw.get("laptop_ip") or "").strip()
    return ("http://%s:8188" % ip) if ip else ""


def shape_methods(cfg):
    """shape -> chosen method (before any AI fallback)."""
    m = dict(cfg["shapes"]) if cfg["preset"] == "custom" else dict(PRESETS[cfg["preset"]])
    m["square"] = "crop_square"
    return m


def ai_on(cfg):
    """AI outpaint runs only when a place to run it is set, and never on the Light preset (CPU only)."""
    return cfg["enabled"] and cfg["ai_where"] != "off" and cfg["preset"] != "light"


def places(cfg):
    """Every place that paints AI covers, the main one first. [] when AI is set to off."""
    if cfg["ai_where"] == "off":
        return []
    return [cfg["ai_where"]] + [p for p in cfg.get("ai_also") or [] if p != cfg["ai_where"]]


def hours(cfg, place):
    """When this place may paint: its own hours when several places paint and it has some, else the quiet hours. "" = any time."""
    own = (cfg.get("ai_hours") or {}).get(place) if len(places(cfg)) > 1 else ""
    return own or (cfg["ai_quiet_hours"] if cfg["ai_quiet_hours_only"] else "")


def for_place(cfg, place):
    """The settings as one of several places sees them. The cloud never stands in for one of them (lanes.run_all decides that)."""
    h = hours(cfg, place)
    return dict(cfg, ai_where=place, ai_cloud_fallback=False, ai_quiet_hours_only=bool(h), ai_quiet_hours=h or cfg["ai_quiet_hours"])


def resolve(method, cfg, content="unknown"):
    """A chosen method -> the one that really runs, given AI availability and content ("art" | "live" | "unknown")."""
    fill = cfg["fill"] + "_fill"
    if content == "unknown":
        content = "art"        # nothing tells art from live action yet. An admin sees every AI cover, before or after it is used
    ai_ok = ai_on(cfg) and (content == "art" or cfg["ai_live_action"])
    if method in AI_METHODS and not ai_ok:
        fb = FALLBACK[method]
        return fill if fb == "fill" else ("panel_" + cfg["fill"]) if fb == "panel_fill" else fb
    return method


def decide(shape, cfg=None, content="unknown", title_fits=None, face_cut=None, official_art=False, official_upload=False):
    """What happens to one thumbnail. -> {"method", "ai", "why"}.
    title_fits: True/False/None for wide_title (None = unknown, treated as not fitting). face_cut: smart crop would cut a face.
    official_art: a strict match with front art exists; official_upload: the upload looks official (is_official_upload)."""
    cfg = cfg or load()
    if not cfg["enabled"]:
        return {"method": "none", "ai": False, "why": "cover processing is off"}
    if official_art and (cfg["official_art"] == "all_matches" or (cfg["official_art"] == "official_uploads" and official_upload)):
        return {"method": "official_art", "ai": False, "why": "official album art from Cover Art Archive"}
    shape = shape if shape in SHAPES else "wide"
    chosen = shape_methods(cfg)[shape]
    why = SHAPE_LABEL[shape].lower()
    if chosen == "auto":
        if title_fits:
            chosen, why = "smart_crop", why + "; the title fits inside the square"
        else:
            chosen, why = "ai_outpaint", why + "; a crop would cut the title"
    if chosen == "smart_crop_or_ai":
        if resolve(chosen, cfg, content) != chosen:              # no AI for this picture: a plain smart crop
            return {"method": "smart_crop", "ai": False, "why": why + "; AI is off for this picture, so a smart crop"}
        chosen = "ai_outpaint" if face_cut else "smart_crop"
        if face_cut:
            why += "; a smart crop would cut a face"
    run = resolve(chosen, cfg, content)
    if run != chosen:
        why += "; AI is off for this picture, so %s" % METHOD_LABEL[run].lower()
    return {"method": run, "ai": run in AI_METHODS, "why": why}


_EDIT_WORDS = re.compile(r"\b(nightcore|slowed|sped[ -]?up|reverb|8d|bass ?boost(ed)?|amv|edit|remix|cover|daycore|lyrics?|mashup|loop|1 ?hour)\b", re.I)


def is_official_upload(channel, artist="", title=""):
    """True when the upload looks like the artist's own release: a YouTube auto-generated " - Topic" channel, a VEVO channel,
    or a channel named after the artist; and the title names no edit (nightcore, slowed, AMV, lyrics video ...)."""
    ch = (channel or "").strip()
    if not ch or _EDIT_WORDS.search(title or ""):
        return False
    low = ch.lower()
    if low.endswith(" - topic") or "vevo" in low.replace(" ", ""):
        return True
    norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("official", ""))
    return bool(artist) and norm(ch) == norm(artist)


def summary(cfg=None):
    """Plain words for the dashboard: one line per shape with what will really run, and what AI is needed."""
    cfg = cfg or load()
    rows = []
    for s in SHAPES:
        chosen = shape_methods(cfg)[s]
        art = resolve(chosen if chosen != "auto" else "ai_outpaint", cfg, "art")
        live = resolve(chosen if chosen != "auto" else "ai_outpaint", cfg, "live")
        rows.append({"shape": s, "label": SHAPE_LABEL[s], "chosen": chosen, "chosen_label": METHOD_LABEL[chosen],
                     "runs_art": art, "runs_live": live, "falls_back": chosen in AI_METHODS and art != chosen})
    needs_ai = cfg["preset"] != "light" and any(m in AI_METHODS or m == "auto" for m in shape_methods(cfg).values())
    return {"rows": rows, "needs_ai": needs_ai, "ai_on": ai_on(cfg)}


def save(changes):
    """Merge admin changes into config.json (timestamped backup, atomic replace). Choosing a preset also sets "shapes" to it,
    so switching to custom starts from the preset that was showing. -> (new settings, changed keys)."""
    with lock_config(CONFIG):
        raw = _raw()
        cur = clean(raw.get(BLOCK))
        new = dict(cur, shapes=dict(cur["shapes"]))
        for k, v in (changes or {}).items():
            if k == "shapes" and isinstance(v, dict):
                new["shapes"].update({s: m for s, m in v.items() if s in METHODS})
            elif k in EDITABLE:
                new[k] = v
        if new.get("preset") in PRESETS and new["preset"] != cur["preset"]:
            new["shapes"] = dict(PRESETS[new["preset"]])
        new = clean(new)
        if not new["hold_ai_for_review"] and (cur["hold_ai_for_review"] or not cur["ai_unheld_since"]):
            new["ai_unheld_since"] = int(time.time())
        diff = sorted(k for k in EDITABLE if new[k] != cur[k])
        if new == cur:
            return new, []
        raw[BLOCK] = new
        if CONFIG.exists():
            CONFIG.with_name(CONFIG.name + ".bak-covers-" + time.strftime("%Y%m%d-%H%M%S")).write_bytes(CONFIG.read_bytes())
        tmp = CONFIG.with_name(CONFIG.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, CONFIG)
        _cache["v"] = None
    return new, diff
