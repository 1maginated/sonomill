r"""sonomill/covers/ai.py, was cover_ai.py (2 Dec 2026): works through the AI outpaint queue that cover_router writes (<covers>\ai-queue.jsonl).

For each song that needs AI (cover_settings.decide() said "ai_outpaint" or "smart_outpaint"), it builds a square canvas from
the kept original thumbnail: the picture (or the cropped panel) in the middle, the empty part pre-filled with a blur fill
and marked in a mask. ComfyUI paints the masked part. The result goes to <covers>\ai-out\<id>.png, and then:
  * hold_ai_for_review on (default): it waits there. `cover_ai.py approve <id|all>` (or the dashboard) writes it into the
    MP3, after saving the old cover in <covers>\backup.
  * hold_ai_for_review off: it is written into the MP3 at once, with the same backup, unless it shows a line. Library > Cover
    review lists it, with an Undo (changes.py).

Admin settings (cover_settings.py): ai_where off | local (ComfyUI on this computer, http://127.0.0.1:8188) | remote
(config.json "comfyui_url", else the laptop's ComfyUI) | cloud (a hosted service with the owner's key, sonomill/covers/cloud.py;
ai_cloud_fallback also uses it on a night ComfyUI doesn't answer); ai_also, more places at the same time (lanes.py); ai_per_night; ai_cloud_per_day; ai_quiet_hours_only with
ai_quiet_hours "01:00-07:00".
With AI off, or on the Light preset, `run` does nothing.

The ComfyUI graph is a workflow file in ComfyUI's API format. The shipped one (cover_ai_workflow.json) uses only core
nodes (an SDXL-style inpainting checkpoint). An admin can point config.json "comfyui_workflow" at their own file, for
example a FLUX.2 klein graph; these placeholders are filled in: "%IMAGE%", "%MASK%", "%PROMPT%", "%NEGATIVE%", "%SEED%",
"%CHECKPOINT%" (config.json "comfyui_checkpoint"). The first SaveImage output is taken as the result.
Below, cover_ai.py is the old name: run `sonomill script cover_ai.py status`, or `python -m sonomill.covers.ai status` in the app folder.

    python cover_ai.py status
    python cover_ai.py run [--limit N] [--dry-run]      # the nightly job
    python cover_ai.py approve <id>|all
    python cover_ai.py adopt                           # covers another painter left in <covers>\out -> Cover review
    python cover_ai.py trial --out DIR [--count 20]    # paint covers into DIR only, with before and after pictures

23 Dec 2026 (seams): each cover is looked at after it is painted (sonomill/covers/seams.py). See STARTS and paint().
"""
import argparse, io, json, os, random, sys, time, urllib.parse, urllib.request, uuid
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageStat

import sonomill.covers  # noqa: E402  (puts the app folder on the import path)
HERE = sonomill.covers.app_folder()   # the app folder (was this file's folder before the move)
from sonomill.covers import changes  # noqa: E402
from sonomill.covers import common  # noqa: E402
from sonomill.covers import panel  # noqa: E402
from sonomill.covers import router as R  # noqa: E402
from sonomill.covers import seams as Z  # noqa: E402
from sonomill.covers import settings as S  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

WORKFLOW = HERE / "cover_ai_workflow.json"
SIDE = 1024                      # canvas the model paints (FLUX.2 klein and SDXL both like 1024)
FEATHER = 24                     # px the mask reaches into the picture, so the seam is repainted softly
PROMPT = "album cover art, seamless continuation of the picture, same style, same lighting, no text, no border"
NEGATIVE = "text, letters, watermark, logo, frame, border, blurry, extra faces, deformed"
# per shape: panels must grow their own scene outward (not a paper margin); text cards only need more plain background
PROMPTS = {
    "inset_rect": "album cover art, the scene extended outward on every side, full bleed, edge to edge, same style, "
                  "same colours, same lighting, no white margin, no paper, no frame, no border, no text",
    "text_card": "plain background continued smoothly, same colour and texture, no new text, no letters, no border",
}
GUTTER_MAX = 0.12                # trim at most this share of a panel's width/height per side as a blank gutter
MARK = 24                        # grey levels from the margin's own tone that make a pixel a mark on it, not dirt


# ---------------------------------------------------------------------------------------------------------- the queue
def covers_dir(covers=None):
    if covers is not None:
        return Path(covers)
    import sonopaths
    return Path(sonopaths.COVERS)


def _state_path(covers):
    return covers / "ai-state.json"


def load_state(covers):
    try:
        return json.loads(_state_path(covers).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(covers, st):
    p = _state_path(covers)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    replace_retry(tmp, p)


_STATE_LOCK = __import__("threading").Lock()


def update_state(covers, changes):
    """Merge {id: entry} into ai-state.json, re-reading the file first, so a decision made on the review page while the night job
    runs is never overwritten by the job's older copy (9 Dec 2026, cover review v2). An entry of None removes the id. -> new state."""
    with _STATE_LOCK:
        st = load_state(covers)
        for vid, v in changes.items():
            if v is None:
                st.pop(vid, None)
            else:
                st[vid] = v
        save_state(covers, st)
        return st


def queue_rows(covers):
    """id -> the newest ai-queue.jsonl row for every id ever queued (shape, method, why), whatever its state."""
    rows = {}
    try:
        with open(covers / "ai-queue.jsonl", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("id"):
                    rows.pop(r["id"], None)
                    rows[r["id"]] = r
    except OSError:
        pass
    return rows


FINISHED = ("done", "review", "applied", "failed", "rejected", "replaced")     # replaced: a Redo put a crop over the AI cover


def queue(covers):
    """id -> the newest queue row, oldest first, without songs already done or waiting for review.
    19 Dec 2026 (bug): a song queued again after it was finished, which is what Settings > Covers > Redo does, counts
    as waiting. Before, its old "done" or "applied" state kept it out, so a redo painted nothing for songs that had
    an AI cover already."""
    rows = queue_rows(covers)
    st = load_state(covers)
    out = []
    for vid, r in rows.items():
        s = st.get(vid) or {}
        if s.get("status") in FINISHED and not _newer(r.get("t"), s.get("t")):
            continue
        out.append(r)
    return out


def to_paint(covers, lib=None, log=None):
    """queue() without the songs that aren't in the library any more. They stay queued and are painted when the song is back."""
    from sonomill.covers import ai_review
    rows = queue(covers)
    away = ai_review.gone_covers(covers, lib) if rows else ()
    left = [r for r in rows if r["id"] not in away]
    if log and len(left) < len(rows):
        log("%d waiting songs aren't in the library any more: no covers are painted for them" % (len(rows) - len(left)))
    return left


def _newer(a, b):
    try:
        return float(a) > float(b)
    except (TypeError, ValueError):
        return False


# 20 Dec 2026 (roadmap 62, bug): covers the Worker laptop painted never reached Library > Cover review. The server's older
# cover runner (covers-run.py, not part of Sonomill) writes its finished covers to <covers>\out\<id>.png, while the review
# page and `approve` read only <covers>\ai-out. On 20 Dec the owner's server had 2,022 covers in out\, newest 19 Dec, and
# 602 in ai-out\, newest 14 Dec. adopt_outside() brings such a cover in as "review": it is copied to ai-out\ (the file in
# out\ stays) and waits for a decision like any other. Only songs still waiting in the queue are taken, and only a picture
# made after the song was queued, so a Redo (which queues a song again) still gets a new picture.
# 24 Dec 2026 (roadmap 89): with New AI covers on "Use automatically" (hold_ai_for_review off), one made since goes into its song when it
# shows no line. Older ones, and those with a line, wait as before.
OUTSIDE = ("out",)
OUTSIDE_SLACK = 12        # px: another painter rounds the picture's place a little differently


def adopt_outside(covers=None, log=None, lib=None, most=0):
    """Bring finished covers another painter left in OUTSIDE into the review flow, or straight into their songs. most: write at
    most this many into songs and leave the rest for the next call (the page asks, and shouldn't wait for hundreds).
    -> the ids taken, oldest queue first."""
    import shutil
    covers = covers_dir(covers)
    taken, cfg, songs, used = {}, S.load(), None, 0
    if not cfg["hold_ai_for_review"] and not cfg["ai_unheld_since"]:
        S.save({})                                              # switched off before the time was noted: it counts from now
        cfg = S.load(True)
    for row in to_paint(covers, lib):
        vid = str(row.get("id") or "")
        if not R._SAFE_ID.match(vid) or (covers / "ai-out" / (vid + ".png")).exists():
            continue
        for sub in OUTSIDE:
            p = covers / sub / (vid + ".png")
            try:
                if not p.is_file() or (row.get("t") and p.stat().st_mtime < float(row["t"])):
                    continue
                with Image.open(p) as im:
                    im.verify()                            # a half-written or broken file stays where it is
            except (OSError, ValueError, SyntaxError):
                continue
            by_itself = not cfg["hold_ai_for_review"] and p.stat().st_mtime >= cfg["ai_unheld_since"]
            if by_itself and most and used >= most:
                break
            (covers / "ai-out").mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, covers / "ai-out" / (vid + ".png"))
            taken[vid] = {"status": "review", "t": int(time.time()), "method": row.get("method"), "painted": sub}
            if by_itself:
                used += 1
                seam = look_file(vid, row, covers, taken[vid])
                if seam:
                    taken[vid]["seam"] = seam
                if seam and not Z.issues(seam):
                    if songs is None:
                        from sonomill.covers import ai_review
                        songs = ai_review.mp3_index(lib)
                    try:
                        taken[vid]["status"] = "applied" if vid in songs and apply_one(vid, covers, lib, songs[vid]) else "done"
                    except Exception as e:                      # a file that can't be written: this one waits for a look
                        (log or print)("cover %s: left for review (%s)" % (vid, type(e).__name__))
                update_state(covers, {vid: taken[vid]})         # one by one: a stop halfway must not write a cover twice
            break
    if taken:
        update_state(covers, {v: s for v, s in taken.items() if s["status"] == "review"})
        applied = sum(s["status"] == "applied" for s in taken.values())
        waits = sum(s["status"] == "review" for s in taken.values())
        if log and applied:
            log("%d covers painted outside this job went into their songs" % applied)
        if log and waits:
            log("%d covers painted outside this job are ready for review" % waits)
    return list(taken)


def status(covers=None):
    covers = covers_dir(covers)
    st = load_state(covers)
    counts = {}
    for v in st.values():
        counts[v.get("status", "?")] = counts.get(v.get("status", "?"), 0) + 1
    return {"waiting": len(to_paint(covers)), **counts}


# --------------------------------------------------------------------------------------------------- quiet hours
def _parse_window(s):
    try:
        a, b = [datetime.strptime(x.strip(), "%H:%M").time() for x in str(s).split("-")]
        return a, b
    except ValueError:
        return None


def in_window(window, now=None):
    w = _parse_window(window)
    if w is None:
        return True
    t = (now or datetime.now()).time()
    a, b = w
    return a <= t < b if a <= b else (t >= a or t < b)


# --------------------------------------------------------------------------------------------------- the canvas
def _margin(g, tol):
    """(how many of the first rows of g are a blank margin with the real picture right behind it, how many to cut), or (0, 0).
    A row with marks in it, like the first row of a line of lettering, isn't blank. And behind a margin the picture starts
    along most of the edge. Lettering or a figure standing on plain white or black doesn't: that white is the art's own."""
    h, w = g.shape
    mid = np.median(g, axis=1)
    off = np.abs(g - mid[:, None])
    mean = g.mean(1)
    marks = (off > MARK).sum(1)
    blank = (g.std(1) < tol) & ((mean > 215) | (mean < 35)) & (marks <= max(2, w // 250))
    blank &= np.abs(mid - mid[0]) < 2 * MARK                    # the panel's own black border isn't more of a white margin
    n = h if blank.all() else int(np.argmin(blank))
    if not n or n > h // 2:
        return 0, 0
    deep = max(6, h * 3 // 100)                                 # a scan can lie a little askew
    behind = np.abs(g[n:n + deep] - np.median(mid[:n]))
    ends = np.flatnonzero(np.diff(np.concatenate(([0], (behind > 16).any(0).astype(np.int8), [0]))))
    picture = np.zeros(w, bool)
    for lo, hi in zip(ends[::2], ends[1::2]):                   # only long stretches: a line of letters is many short ones
        picture[lo:hi] = hi - lo >= w * 0.12
    after = slice(n + 2, n + h // 4)                            # and a line of heavy lettering is soon over
    if picture.mean() < 0.5 or (blank[after] & (marks[after] == 0)).any():
        return 0, 0
    # 2 px further in: anti-aliased panel lines would otherwise leave a thin light seam. Not when something else starts
    # there too, like a caption under the panel.
    return n, n if (behind[:2, ~picture] > MARK).any() else n + 2


def trim_gutter(pic, tol=10):
    """Cut blank margins (white paper, black bars) off a panel's edges, so the model grows the picture and not its margin.
    Trims at most GUTTER_MAX a side, and never a side whose margin has lettering in it."""
    a = np.asarray(pic.convert("L"), dtype=np.float32)
    h, w = a.shape
    lim_x, lim_y = int(w * GUTTER_MAX), int(h * GUTTER_MAX)
    top, bottom = _margin(a, tol), _margin(a[::-1], tol)
    across = a[min(top[0], lim_y):h - min(bottom[0], lim_y)].T
    left, right = _margin(across, tol), _margin(across[::-1], tol)
    if not (left[0] or top[0] or right[0] or bottom[0]):
        return pic
    boxes = panel.words(pic)

    def cut(margin, limit, words):
        """px off one side. words: how far from that side each one starts, and how high it is."""
        n, to = margin
        if any(at < n - max(4, high // 4) for at, high in words):               # a word in the margin
            return 0
        return min(n if any(at < to for at, _ in words) else to, limit + 2)
    l = cut(left, lim_x, [(x, bh) for x, y, bw, bh in boxes])
    t = cut(top, lim_y, [(y, bh) for x, y, bw, bh in boxes])
    r = cut(right, lim_x, [(w - x - bw, bh) for x, y, bw, bh in boxes])
    b = cut(bottom, lim_y, [(h - y - bh, bh) for x, y, bw, bh in boxes])
    return pic.crop((l, t, w - r, h - b))


def edge_prefill(pic, side, x, y):
    """The square canvas with the picture at (x, y) and the empty area pre-filled by stretching the picture's own edge
    colours outward and blurring them. The model then starts from the panel's colours instead of a blurred copy of the
    whole picture (which is mostly the light margin on manga and comic panels)."""
    pw, ph = pic.size
    a = np.asarray(pic)
    a = np.pad(a, ((y, side - ph - y), (x, side - pw - x), (0, 0)), mode="edge")
    base = Image.fromarray(a).filter(ImageFilter.GaussianBlur(max(6, side // 40)))
    base.paste(pic, (x, y))
    return base


# 23 Dec 2026, why so many covers had a line across them. An editing model (Qwen-Image, FLUX.2 klein) is shown the whole
# start picture and keeps what it isn't told to change. It was shown the picture lying on a blurred copy of itself, so it
# kept that: the blur stayed, or came back as a sharper enlarged copy, with a hard line where the real picture begins.
# So the start picture is what has to change, not only the seed. The kinds:
#   grey    the empty part is one flat grey and the prompt says to replace it, which is how outpainting is usually set up
#           for these models. Grey that is left behind is easy to measure.
#   plain   the start used before (a blurred copy, or a panel's stretched edge colours). Only for graphs that blank the
#           masked part themselves, like the shipped one: their model never sees the backdrop.
# 24 Dec 2026: a second start, the picture mirrored outward, was tried on 20 real covers and dropped. The model often left
# the reflection in (an upside-down title, a second mouth), and that has no line to measure. A second try is grey again,
# with another seed.
STARTS = ("grey", "grey")
BLANKING = ("VAEEncodeForInpaint", "InpaintModelConditioning")       # nodes that empty the masked part before painting
GREY_PROMPT = "Replace the solid grey areas with a seamless continuation of the picture. "


def soft_mirror(pic, side, x, y):
    """The square canvas with the picture at (x, y) and the rest filled by mirroring it outward, softer with distance. Never
    a cover: it is what a join without a line looks like, for seams.measure(own=...), and what a paste-back blends with."""
    pw, ph = pic.size
    a = np.pad(np.asarray(pic), ((y, side - ph - y), (x, side - pw - x), (0, 0)), mode="symmetric")
    base = out = Image.fromarray(a)
    i = np.arange(side)
    down, across = np.maximum(y - i, i - (y + ph - 1)).clip(0), np.maximum(x - i, i - (x + pw - 1)).clip(0)
    d = np.maximum(down[:, None], across[None, :]) / side
    for radius, near, far in ((side / 256, 0.010, 0.025), (side / 96, 0.025, 0.06), (side / 40, 0.06, 0.14)):
        m = Image.fromarray((np.clip((d - near) / (far - near), 0, 1) * 255).astype(np.uint8))
        out = Image.composite(base.filter(ImageFilter.GaussianBlur(radius)), out, m)
    out.paste(pic, (x, y))
    return out


def grey_start(pic, side, x, y):
    """The canvas for the "grey" start."""
    base = Image.new("RGB", (side, side), (Z.GREY,) * 3)
    base.paste(pic, (x, y))
    return base


def place(img, method, info, side=SIDE, panels=True, bars=common.RULE):
    """The picture or panel scaled to fit the square, and its corner there. -> (picture, x, y)
    A sharp panel on a blurred copy of itself is cut out first (panel.py), whatever the method: with some of the uploader's
    blur still beside it, the model would carry on the blur. A panel that is almost square is cropped to the square.
    The router's own inset box goes by sharpness alone and can be half of a dark scene, so its edges have to show too.
    A black bar with a channel's logo in it goes too (common.trim_logo_bars).
    panels=False: where covers painted before 24 Dec 2026 have their picture; bars: the rule their bars were cut by (common.RULE)."""
    im = R._rgb(img)
    content = common.trim_logo_bars(im, info["content"], bars) if bars else info["content"]
    whole = im.crop(content)
    found = panel.find(whole) if panels else None
    if found:
        pic = whole.crop(found)
        w, h = pic.size
        if R.SQUARE_LO <= w / h <= R.SQUARE_HI:
            m = min(w, h)
            pic = pic.crop(((w - m) // 2, (h - m) // 2, (w - m) // 2 + m, (h - m) // 2 + m))
    else:
        inset = info.get("inset") if method == "smart_outpaint" else None
        l, t = content[:2]
        if inset and content != info["content"]:            # the inset was looked for with the bar still there
            inset = (max(inset[0], l), max(inset[1], t), min(inset[2], content[2]), min(inset[3], content[3]))
        if inset and panels and not panel.holds(whole, (inset[0] - l, inset[1] - t, inset[2] - l, inset[3] - t)):
            inset = None
        pic = im.crop(inset) if inset else whole
    if method == "smart_outpaint":
        pic = trim_gutter(pic)
    w, h = pic.size
    k = side / max(w, h)
    pw, ph = max(1, round(w * k)), max(1, round(h * k))
    return pic.resize((pw, ph), Image.LANCZOS), (side - pw) // 2, (side - ph) // 2


def near_letters(pic, x, y):
    """The canvas boxes of the lettering near the picture's painted edges. [] without the text detector (text.py)."""
    reach, (pw, ph), out = 2 * FEATHER, pic.size, []
    for l, t, w, h in panel.words(pic):
        near = (x > 0 and (l < reach or l + w > pw - reach)) or (y > 0 and (t < reach or t + h > ph - reach))
        if near and h <= 0.4 * ph:                              # a "word" taller than that is art the detector took for one
            out.append((x + max(0, l - 6), y + max(0, t - 6), x + min(pw, l + w + 6), y + min(ph, t + h + 6)))
    return out


def _letter_mask(size, boxes):
    keep = Image.new("L", size, 0)
    for box in boxes:
        keep.paste(255, box)
    return keep


def keep_letters(mask, pic, x, y):
    """The mask without the lettering near the picture's edge. The mask reaches about 40 px into the picture, and a model
    asked to repaint half a word gives back other letters."""
    keep, (pw, ph) = _letter_mask(mask.size, near_letters(pic, x, y)), pic.size
    if not keep.getbbox():
        return mask
    k = np.maximum(np.asarray(keep), np.asarray(keep.filter(ImageFilter.GaussianBlur(3)))).astype(np.uint16)
    out = np.asarray(mask).copy()
    inside = slice(y, y + ph), slice(x, x + pw)                 # what lies outside the picture still has to be painted
    out[inside] = out[inside] * (255 - k[inside]) // 255
    return Image.fromarray(out)


def put_letters(out, pic, x, y):
    """The painted cover with the lettering near the join as it is in the picture. Leaving it out of the mask isn't enough:
    the model works in blocks of 8 px and more, so what it paints beside a letter runs into it (ragged letters on 3 of 20
    covers, 24 Dec 2026)."""
    a, (pw, ph) = np.asarray(out.convert("RGB")).copy(), pic.size
    inside, own = a[y:y + ph, x:x + pw], np.asarray(pic.convert("RGB"), np.float32)      # inside is a view: this changes a
    for l, t, r, b in near_letters(pic, x, y):
        l, t, r, b = l - x, t - y, r - x, b - y
        # soft where the box ends inside the picture, full where it ends at the picture's own edge
        soft = Image.new("L", (pw + 40, ph + 40), 0)
        soft.paste(255, (l + 23 if l else 0, t + 23 if t else 0, r + 17 if r < pw else pw + 40, b + 17 if b < ph else ph + 40))
        soft = soft.filter(ImageFilter.GaussianBlur(1.5)).crop((l + 20, t + 20, r + 20, b + 20))
        k = np.asarray(soft, np.float32)[..., None] / 255
        now, was = inside[t:b, l:r].astype(np.float32), own[t:b, l:r]
        tone = np.median(now - was, axis=(0, 1)).clip(-12, 12)                  # the model may shift the tone a little
        inside[t:b, l:r] = (now + ((was + tone).clip(0, 255) - now) * k).round().astype(np.uint8)
    return Image.fromarray(a)


def canvas(img, method, info, side=SIDE, panels=True, bars=common.RULE):
    """(canvas RGB, mask L) for one picture: the picture or panel scaled to fit, centred, the rest pre-filled with a blur
    fill and white in the mask (white = paint here)."""
    pic, x, y = place(img, method, info, side, panels, bars)
    pw, ph = pic.size
    if method == "smart_outpaint":      # panels: start from the panel's own edge colours, not its paper margin
        base = edge_prefill(pic, side, x, y)
    else:                               # whole pictures: a blurred copy gives the model a real scene to grow
        base = R._fill(pic, (0, 0, pw, ph), "blur").resize((side, side), Image.LANCZOS)
        base.paste(pic, (x, y))
    mask = Image.new("L", (side, side), 255)
    keep = Image.new("L", (max(1, pw - 2 * FEATHER), max(1, ph - 2 * FEATHER)), 0)
    mask.paste(keep, (x + FEATHER if pw > 2 * FEATHER else x, y + FEATHER if ph > 2 * FEATHER else y))
    mask = mask.filter(ImageFilter.GaussianBlur(FEATHER / 2))
    if panels:
        mask = keep_letters(mask, pic, x, y)
    if pw >= side - 2 and ph >= side - 2:                       # nothing to paint (already square)
        mask = Image.new("L", (side, side), 0)
    return base, mask


# --------------------------------------------------------------------------------------------------- ComfyUI
class Comfy:
    """The few ComfyUI HTTP calls we need: upload an image, queue a prompt, wait for it, fetch the output."""

    def __init__(self, url, timeout=30):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.client = uuid.uuid4().hex

    def _req(self, path, data=None, headers=None, timeout=None):
        req = urllib.request.Request(self.url + path, data=data, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
            return r.read()

    def alive(self):
        try:
            self._req("/system_stats", timeout=5)
            return True
        except Exception:
            return False

    def on_cpu(self):
        """Does this ComfyUI paint on the processor (no graphics card, or started with --cpu)? It works, only much slower."""
        try:
            kinds = [d.get("type") for d in json.loads(self._req("/system_stats", timeout=5)).get("devices") or []]
        except Exception:
            return False
        return bool(kinds) and all(k == "cpu" for k in kinds)

    def _drop(self, pid):
        """Take our own unfinished job out of ComfyUI, so it doesn't hold up the next one. Never anybody else's."""
        for path, body in (("/queue", {"delete": [pid]}), ("/interrupt", {"prompt_id": pid})):
            try:
                if path == "/interrupt":                # an older ComfyUI ignores prompt_id and would stop whatever runs
                    running = json.loads(self._req("/queue")).get("queue_running") or []
                    if not any(len(r) > 1 and r[1] == pid for r in running):
                        continue
                self._req(path, json.dumps(body).encode(), {"Content-Type": "application/json"})
            except Exception:
                pass

    def upload(self, img, name):
        buf = io.BytesIO()
        img.save(buf, "PNG")
        b = "----sonomill" + uuid.uuid4().hex
        body = (("--%s\r\nContent-Disposition: form-data; name=\"image\"; filename=\"%s\"\r\nContent-Type: image/png\r\n\r\n" % (b, name)).encode()
                + buf.getvalue() + ("\r\n--%s\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--%s--\r\n" % (b, b)).encode())
        out = json.loads(self._req("/upload/image", body, {"Content-Type": "multipart/form-data; boundary=" + b}))
        return out.get("name") or name

    def run(self, graph, wait_s=None):
        if wait_s is None:
            wait_s = CPU_WAIT_S if self.on_cpu() else PAINT_WAIT_S
        pid = json.loads(self._req("/prompt", json.dumps({"prompt": graph, "client_id": self.client}).encode(),
                                   {"Content-Type": "application/json"}))["prompt_id"]
        t0 = time.time()
        while time.time() - t0 < wait_s:
            h = json.loads(self._req("/history/" + pid)).get(pid)
            if h and h.get("outputs"):
                for node in h["outputs"].values():
                    for im in node.get("images") or []:
                        q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""),
                                                    "type": im.get("type", "output")})
                        return Image.open(io.BytesIO(self._req("/view?" + q, timeout=60))).convert("RGB")
            if h and (h.get("status") or {}).get("status_str") == "error":
                raise RuntimeError("ComfyUI reported an error")
            time.sleep(2)
        self._drop(pid)
        raise TimeoutError("ComfyUI did not finish in %d minutes" % (wait_s // 60))


def _raw_config():
    return S._raw()


def workflow_graph(image_name, mask_name, seed, raw=None, prompt=None, shape=None):
    """The ComfyUI graph for one cover. config "comfyui_workflow_by_shape" ({shape: path}) picks a graph per shape (in
    tests FLUX.2 klein grew manga panels best and Qwen-Image grew wide title art best; Qwen-Image 2.1 is research-only, so never a default); else "comfyui_workflow"; else
    the bundled SDXL graph."""
    raw = _raw_config() if raw is None else raw
    by_shape = raw.get("comfyui_workflow_by_shape") or {}
    path = Path((by_shape.get(shape) if shape and isinstance(by_shape, dict) else None) or raw.get("comfyui_workflow")
                or WORKFLOW)
    if not path.is_absolute() and not path.exists():        # started from another folder, like a trial in a copy of the app
        import sonopaths
        path = next((d / path for d in (HERE, sonopaths.NAV) if (d / path).exists()), path)
    text = path.read_text(encoding="utf-8-sig")     # Notepad and PowerShell 5 save JSON with a BOM
    fill = {"%IMAGE%": image_name, "%MASK%": mask_name, "%PROMPT%": prompt or PROMPT, "%NEGATIVE%": NEGATIVE,
            "%CHECKPOINT%": str(raw.get("comfyui_checkpoint") or "sd_xl_base_1.0_inpainting_0.1.safetensors")}
    g = json.loads(text)

    def sub(v):
        if isinstance(v, str):
            if v == "%SEED%":
                return seed
            return fill.get(v, v)
        if isinstance(v, dict):
            return {k: sub(x) for k, x in v.items() if not k.startswith("_")}
        if isinstance(v, list):
            return [sub(x) for x in v]
        return v
    return {k: sub(v) for k, v in g.items() if not k.startswith("_")}


def comfy_url(cfg, raw=None):
    if cfg["ai_where"] == "local":
        return "http://127.0.0.1:8188"
    return S.comfyui_url(raw)


# --------------------------------------------------------------------------------------------------- one song
def _source(vid, row, covers, rule=common.RULE):
    """(shape, info, the original picture) for one queued song."""
    src = R.original_path(vid, covers)
    if src is None:
        raise FileNotFoundError("no original kept")
    im = R._rgb(src)
    shape, info = R.classify(im, has_title=row.get("shape") == "wide_title", text_only=row.get("shape") == "text_card",
                             rule=rule)
    return shape, info, im


def _old_place(vid, row, covers, state):
    """(canvas picture, x, y, mask) for a cover painted earlier. Its state has "box" when it was painted with panels cut out, and
    "bars" says by which rule its bars were cut (common.RULE; True is rule 1)."""
    method, state = (row or {}).get("method") or "ai_outpaint", state or {}
    how_cut = {"panels": bool(state.get("box")), "bars": int(state.get("bars") or 0)}
    _, info, im = _source(vid, row or {}, covers, how_cut["bars"])
    return place(im, method, info, **how_cut) + (canvas(im, method, info, **how_cut)[1],)


def look(vid, row, covers, img, state=None, slack=0):
    """seams.measure() for a cover painted earlier, with its mask and the box of its picture: (measurement, mask, box).
    (None, None, None) without the original."""
    try:
        pic, x, y, mask = _old_place(vid, row, covers, state)
    except FileNotFoundError:
        return None, None, None
    box = (x, y, x + pic.size[0], y + pic.size[1])
    return Z.measure(img, box, slack=slack, own=soft_mirror(pic, SIDE, x, y)), mask, box


def look_file(vid, row, covers, state=None):
    """look() for the cover in ai-out: the measurement, or None when it can't be made (no original, a broken file)."""
    try:
        with Image.open(covers / "ai-out" / (vid + ".png")) as im:
            return look(vid, row, covers, im.convert("RGB"), state, OUTSIDE_SLACK if (state or {}).get("painted") else 0)[0]
    except (OSError, ValueError, SyntaxError):
        return None


def _save_out(vid, out, covers):
    d = covers / "ai-out"
    d.mkdir(parents=True, exist_ok=True)
    p = d / (vid + ".png")
    out.save(p)
    return p


class Paused(Exception):
    """The computer that paints is wanted for something else: stop here and leave the song in the queue."""


def _best(tries, box):
    """The painted cover to keep: the one with the least of a line. tries: [(start, picture, measurement)],
    box: where the kept picture sits
    -> (picture, what to note). A cover that still shows one is kept too, and flagged: it waits for a look."""
    start, out, m = min(tries, key=lambda t: t[2]["score"])
    return out, {"start": start, "tries": len(tries), "seam": m, "box": list(box), "bars": common.RULE}


def paint_cloud(vid, row, cfg, service, covers, note=None):
    """Like paint(), through a hosted service (sonomill.covers.cloud), with one try because each one counts towards the day's
    number. The service only sees a 496 px copy of the canvas, so its middle is softer than the original: "repaint" becomes
    "blend" here, and the original stays in the middle."""
    shape, info, im = _source(vid, row, covers)
    method = row.get("method") or "ai_outpaint"
    pic, x, y = place(im, method, info)
    base, mask = canvas(im, method, info)
    out = service.paint(base, seed=random.randint(1, 2 ** 31))
    if out.size != base.size:
        out = out.resize(base.size, Image.LANCZOS)
    edge = cfg.get("ai_edge")
    out = finish(out, base, mask, "blend" if edge not in ("keep_original", "blend") else edge)
    box = (x, y, x + pic.size[0], y + pic.size[1])
    out = put_letters(Z.mend(out, box), pic, x, y)
    out, got = _best([("plain", out, Z.measure(out, box, own=soft_mirror(pic, SIDE, x, y)))], box)
    if note is not None:
        note.update(got)
    return _save_out(vid, out, covers)


def _starts(graph, cpu=False):
    """The start pictures to try with this ComfyUI graph. One try on a processor, where a cover takes about an hour."""
    kinds = {n.get("class_type") for n in graph.values() if isinstance(n, dict)}
    starts = ("plain", "plain") if kinds & set(BLANKING) else STARTS
    return starts[:1] if cpu else starts


def paint_tries(vid, row, cfg, comfy, covers, before=None, every=False):
    """Paint one cover, look at the join, and paint it again when there is a line.
    before(): called ahead of every further try; it may raise Paused. every: make every try, whatever the first one gives.
    -> (tries, box), as _best takes them"""
    shape, info, im = _source(vid, row, covers)
    method = row.get("method") or "ai_outpaint"
    pic, x, y = place(im, method, info)
    base, mask = canvas(im, method, info)
    box = (x, y, x + pic.size[0], y + pic.size[1])
    if not np.asarray(mask).any():              # it fills the square: nothing to paint, so the picture stays as sharp as it is
        return [("none", base, Z.measure(base, box))], box
    mask_name = comfy.upload(mask, "sonomill_%s_mask.png" % vid)
    prompt = PROMPTS.get(shape) or PROMPT
    probe = workflow_graph("", "", 0, prompt=prompt, shape=shape)
    slow, own = getattr(comfy, "on_cpu", None), soft_mirror(pic, SIDE, x, y)
    tries = []
    starts = _starts(probe, bool(slow and slow()))
    if not Z._edges(box):                       # only a sliver to paint, nothing to look at
        starts = ("plain",)
    for start in starts:
        if tries and before:
            before()
        first = base if start == "plain" else grey_start(pic, SIDE, x, y)
        name = comfy.upload(first, "sonomill_%s.png" % vid)
        out = comfy.run(workflow_graph(name, mask_name, random.randint(1, 2 ** 31), shape=shape,
                                       prompt=(GREY_PROMPT if start == "grey" else "") + prompt))
        if out.size != (SIDE, SIDE):
            out = out.resize((SIDE, SIDE), Image.LANCZOS)
        under = base if start == "plain" else own                               # what a paste-back may blend with: never the grey
        blank = Z.measure(out, box, start)["blank"]
        out = put_letters(Z.mend(finish(out, under, mask, cfg.get("ai_edge")), box), pic, x, y)
        m = Z.measure(out, box, start, own=own)
        if blank > m["blank"]:                                                  # a blend can hide grey that was left behind
            m["blank"], m["score"] = blank, max(m["score"], 1.0 if blank > 0.15 else 0.0)
        tries.append((start, out, m))
        if m["score"] < Z.SEAM and not every:
            break
    return tries, box


def paint(vid, row, cfg, comfy, covers, note=None, before=None):
    """-> output path. Raises on any failure (the caller records it and moves on). note: a dict that gets how it went
    ("start", "tries", "seam")."""
    out, got = _best(*paint_tries(vid, row, cfg, comfy, covers, before))
    if note is not None:
        note.update(got)
    return _save_out(vid, out, covers)


BLEND_PX = 64                    # "blend": how far the transition reaches into the kept picture
BLEND_SHIFT_MAX = 24             # "blend": the most the kept picture's colour is shifted near the edge, per channel


def finish(out, base, mask, edge="repaint"):
    """How the kept picture meets the painted part (cover setting "ai_edge", roadmap item 19, bug 7).
    repaint        the model's picture as it is. The workflow already repaints only the white of the mask, so there is no
                   seam; the kept part has been through the model once and may be a little softer.
    keep_original  the original pasted back through the 24 px feather (the behaviour before 13 Dec): sharpest kept part,
                   but the upscaled original meets the sharper painted part in a visible edge.
    blend          the original kept in the middle, with a transition about 64 px wide, and the original's colour nudged
                   towards the painted part near the edge only (at most 24 levels per channel).
    Anything else counts as repaint."""
    if edge == "keep_original":
        return Image.composite(out, base, mask)
    if edge != "blend":
        return out
    # the transition: blur the mask so white reaches further in, then steepen it so the middle stays the original
    wide = mask.filter(ImageFilter.GaussianBlur(BLEND_PX / 2)).point(lambda v: min(255, v * 2))
    band = mask.point(lambda v: 255 if 24 < v < 232 else 0)       # where the two meet
    if band.getbbox():
        so, sb = ImageStat.Stat(out, band).mean, ImageStat.Stat(base, band).mean
        shift = [max(-BLEND_SHIFT_MAX, min(BLEND_SHIFT_MAX, round(a - b))) for a, b in zip(so, sb)]
        moved = Image.merge("RGB", [ch.point(lambda v, d=d: max(0, min(255, v + d))) for ch, d in zip(base.split(), shift)])
        near = wide.filter(ImageFilter.GaussianBlur(BLEND_PX / 2))    # the colour shift fades out towards the middle
        base = Image.composite(moved, base, near)
    return Image.composite(out, base, wide)


def _find_mp3(vid, lib=None):
    if lib is None:
        import sonopaths
        lib = sonopaths.LIB
    for dp, _, fs in os.walk(str(lib)):
        if vid + ".mp3" in fs:
            return Path(dp) / (vid + ".mp3")
    return None


def apply_one(vid, covers, lib=None, mp3=None):
    """Write <covers>\\ai-out\\<id>.png into the song's MP3 (old cover saved first, and noted). -> True when written.
    mp3: the song's path when the caller already knows it (the review page passes it, so a batch does not walk the library each time)."""
    p = covers / "ai-out" / (vid + ".png")
    mp3 = mp3 or _find_mp3(vid, lib)
    if not p.exists() or mp3 is None:
        return False
    buf = io.BytesIO()
    with Image.open(p) as im:
        im.convert("RGB").resize((1000, 1000), Image.LANCZOS).save(buf, "JPEG", quality=92)
    changes.write(vid, mp3, buf.getvalue(), "ai", (load_state(covers).get(vid) or {}).get("method"), covers)
    return True


# --------------------------------------------------------------------------------------------------- commands
def _cloud(cloud):
    from sonomill.covers import cloud as C
    return cloud if cloud is not None else C.Cloudflare()


def run(covers=None, limit=0, dry=False, log=print, now=None, comfy=None, lib=None, cloud=None, place=None, night=None):
    """The nightly job. place, night: set by lanes.run_all, which calls this once for every place that paints together."""
    from sonomill.covers import lanes
    cfg = S.load(True)
    if place:
        cfg = S.for_place(cfg, place)
    covers = covers_dir(covers)
    if not dry and not place:
        try:
            adopt_outside(covers, log, lib)             # 62: before anything is painted, so none is painted twice
        except Exception as e:
            log("covers painted elsewhere were not checked: %s" % e)
    if not S.ai_on(cfg):
        log("AI outpaint is off (preset %s, where %s): nothing to do" % (cfg["preset"], cfg["ai_where"]))
        return {"done": 0, "skipped": "ai off"}
    together = not place and len(lanes.places(cfg)) > 1
    todo = to_paint(covers, lib, log if not place else None)
    if together and not dry and todo:
        return lanes.run_all(covers, cfg, min(limit or 10 ** 9, cfg["ai_per_night"] or 10 ** 9), log, now, comfy, lib, cloud)
    if not together and cfg["ai_quiet_hours_only"] and not in_window(cfg.get("ai_quiet_hours", "01:00-07:00"), now):
        log("outside the quiet hours %s: nothing started" % cfg.get("ai_quiet_hours"))
        return {"done": 0, "skipped": "not quiet hours"}
    waits = len(todo)
    cap = min(x for x in (limit or 10 ** 9, cfg["ai_per_night"] or 10 ** 9))
    todo = todo[:cap]
    if dry or not todo:
        log("%d covers waiting for AI; this run would paint %d" % (waits, len(todo)))
        return {"done": 0, "would": len(todo)}
    from sonomill.covers import cloud as C
    service, url, worker, down = None, "", False, False
    if cfg["ai_where"] != "cloud":
        url = comfy_url(cfg)
        comfy = comfy or Comfy(url)
        worker = cfg["ai_where"] == "remote" and _on_worker(url)
        if worker:
            held = _worker_held(url)
            if held:
                log("the Worker is not free, so no cover was started: %s" % held)
                return {"done": 0, "skipped": "worker busy"}
        down = not comfy.alive()
        if down:
            if not cfg["ai_cloud_fallback"]:
                log("ComfyUI does not answer at %s" % url)
                return {"done": 0, "skipped": "comfyui down"}
            log("ComfyUI does not answer at %s: using the cloud service instead" % url)
            worker = False
    if cfg["ai_where"] == "cloud" or down:
        try:
            service = _cloud(cloud)
        except C.CloudStop as e:
            C.note_stop(covers, e, now.timestamp() if now else None)
            log("cloud covers: %s" % e)
            return {"done": 0, "skipped": "cloud: %s" % e}
        left = C.left_today(covers, cfg["ai_cloud_per_day"])
        if not left:
            log("cloud covers: today's %d are used (resets at 00:00 UTC)" % cfg["ai_cloud_per_day"])
            return {"done": 0, "skipped": "cloud day limit"}
        todo = todo[:left]
    st = load_state(covers)
    done = failed = 0
    # every song is claimed first, so nothing else paints it meanwhile, here or in another run (lanes.py)
    night = night or lanes.Night(covers, len(todo), lib)
    todo = night.songs(
        "cloud" if service is not None else cfg["ai_where"], len(todo), None if service is not None else comfy.alive,
        (lambda: lanes.busy_here(comfy)) if cfg["ai_where"] == "local" and cfg["ai_local_busy"] and service is None else None, log)
    try:
        for row in todo:
            if cfg["ai_quiet_hours_only"] and not in_window(cfg.get("ai_quiet_hours", "01:00-07:00"), now):
                log("quiet hours are over: stopping")
                break
            if worker:
                why = _worker_guard(log)
                if why:
                    log("stopping, the Worker is not free: %s" % why)
                    break
            vid = row["id"]
            note = {}
            try:
                if service is not None:
                    paint_cloud(vid, row, cfg, service, covers, note)
                    C.count_one(covers)
                else:
                    if cfg["ai_where"] == "remote":
                        _mark(url, hold=PAINT_WAIT_S)
                    paint(vid, row, cfg, comfy, covers, note, lambda: _again(cfg, url, worker, log))
                stat = "review"
                # a cover that still shows a line waits for a look, also when covers normally go straight into the songs
                if not cfg["hold_ai_for_review"] and note["seam"]["score"] < Z.SEAM:
                    try:
                        stat = "applied" if apply_one(vid, covers, lib) else "done"
                    except Exception as e:                       # the song's file is in use: no reason to paint it again
                        log("cover %s: painted, but not put into the song (%s): it waits for review" % (vid, type(e).__name__))
                st[vid] = dict({"status": stat, "t": int(time.time()), "method": row.get("method")}, **note)
                update_state(covers, {vid: st[vid]})
                done += 1
                log("cover %s: %s (%s)" % (vid, stat, how(note)))
            except Paused as e:
                log("stopping, the Worker is not free: %s" % e)
                break
            except C.CloudStop as e:
                C.note_stop(covers, e)
                log("cloud covers stopped for tonight: %s" % e)
                break
            except Exception as e:
                n = (st.get(vid) or {}).get("fails", 0) + 1
                st[vid] = {"status": "failed" if n >= 3 else "retry", "fails": n, "t": int(time.time()), "error": str(e)[:200]}
                update_state(covers, {vid: st[vid]})
                failed += 1
                log("cover %s: failed (%s)" % (vid, e))
    finally:
        todo.close()
        if not place:
            night.end()
        if cfg["ai_where"] == "remote" and service is None:
            _unload(url, log)
    return {"done": done, "failed": failed}


# 14 Dec 2026 (owner: ComfyUI models stayed loaded on the laptop and slowed it down). A remote ComfyUI is another computer
# someone uses: the run respects the Worker rules there (laptop_llm.py, docs/WORKER.md), pauses or stops like any Worker job,
# and unloads its models when it pauses, stops or ends (worker_free.py). A local ComfyUI (ai_where "local") is unchanged.
PAINT_WAIT_S = 900
CPU_WAIT_S = 3 * 3600        # 23 Dec 2026: 15 minutes was too short for a processor, so every cover failed three times and was given up


def _on_worker(url):
    try:
        from sonomill.worker import switch as LS
        return LS.configured() and LS.is_laptop(url)
    except Exception:
        return False


def _worker_held(url):
    """Reason the Worker may not take a cover now, or None. A ComfyUI that still holds our model is held to the "running" rules."""
    try:
        from sonomill.worker import llm as LL
        from sonomill.worker import free as WF
        phase = "running" if WF.urls_marked("comfy", url) else "idle"
        ok, bad = LL.check(phase, fresh=True)
        return None if ok else "; ".join(bad)
    except Exception as e:
        return "the Worker check failed (%s)" % type(e).__name__


def _worker_guard(log):
    try:
        from sonomill.worker import llm as LL
        return LL.guard(note=log)
    except Exception as e:
        return "the Worker check failed (%s)" % type(e).__name__


def _mark(url, hold=0):
    try:
        from sonomill.worker import free as WF
        WF.mark("comfy", url=url, hold=hold)
    except Exception:
        pass


def _again(cfg, url, worker, log):
    """Ahead of a second try at a cover: the same Worker rules as before a new cover."""
    why = _worker_guard(log) if worker else None
    if why:
        raise Paused(why)
    if cfg["ai_where"] == "remote":
        _mark(url, hold=PAINT_WAIT_S)


def how(note):
    """One cover's result in a few words, for the log and a trial's results."""
    m = note.get("seam") or {}
    left = "a line at the %s edge" % (m.get("where") or "?") if m.get("score", 0) >= Z.SEAM else "no line"
    tries = "%d %s" % (note.get("tries", 1), "try" if note.get("tries", 1) == 1 else "tries")
    return "%s, %s, start %s" % (left, tries, note.get("start"))


def _unload(url, log):
    try:
        from sonomill.worker import free as WF
        WF.free(["the cover run ended"], kinds=("comfy",), urls=[url], log=log)
    except Exception:
        pass


# --------------------------------------------------------------------------------------------------- a trial
def trial_pick(covers, count=20, seed=20261223):
    """Songs for a trial, out of the covers this job painted that wait for review: about 7 in 10 with the plainest line or
    left-over blur, the rest with none, so a change for the worse shows too. Every kind of cover gets its share."""
    rows, st, by = queue_rows(covers), load_state(covers), {}
    for vid, s in st.items():
        p = covers / "ai-out" / (vid + ".png")
        row = rows.get(vid)
        if s.get("status") != "review" or s.get("painted") or not row or not p.exists():
            continue
        try:
            with Image.open(p) as im:
                m = look(vid, row, covers, im, s)[0]
            if m and m["where"]:                            # None: nothing was painted beside the picture
                by.setdefault(row.get("shape") or "other", []).append((m, vid))
        except (OSError, ValueError):
            continue
    rnd, bad, good = random.Random(seed), [], []
    for shape in sorted(by, key=lambda k: -len(by[k])):
        seen = by[shape]
        rnd.shuffle(seen)
        bad.append([v for m, v in seen if m["score"] >= Z.BAD])
        good.append([v for m, v in seen if m["score"] < Z.SEAM])

    def deal(lists, n):
        out = []
        while len(out) < n and any(lists):
            for l in lists:
                if l and len(out) < n:
                    out.append(l.pop())
        return out
    first = deal(bad, round(count * 0.7))
    return first + deal(good, count - len(first))


def trial(out_dir, ids=None, count=20, covers=None, comfy=None, log=print, every=False):
    """Paint covers into out_dir and nowhere else: the queue, ai-state.json, <covers>\\ai-out and the songs stay as they are.
    Writes before\\<id>.png (a copy of the cover there now), after\\<id>.png, tries\\<id>-<n>-<start>.png, sheet-<n>.jpg
    (before left, after right) and results.json. The Worker rules hold; the quiet hours don't, because someone asked for
    it now. Run it again with the same folder to go on after a stop. -> summary"""
    import shutil
    covers, out_dir, cfg = covers_dir(covers), Path(out_dir), S.load(True)
    if out_dir.resolve() == covers.resolve() or covers.resolve() in out_dir.resolve().parents:
        raise SystemExit("--out must be outside the covers folder")
    if cfg["ai_where"] not in ("local", "remote"):
        raise SystemExit("a trial needs ComfyUI: Settings > Covers > Where it runs is %s" % cfg["ai_where"])
    for d in ("before", "after", "tries"):
        (out_dir / d).mkdir(parents=True, exist_ok=True)
    results = out_dir / "results.json"
    try:
        res = json.loads(results.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        res = {"ids": list(ids or trial_pick(covers, count)), "covers": {}}
        results.write_text(json.dumps(res, indent=1), encoding="utf-8")
    rows, states, url = queue_rows(covers), load_state(covers), comfy_url(cfg)
    comfy, worker = comfy or Comfy(url), cfg["ai_where"] == "remote" and _on_worker(url)
    why = _worker_held(url) if worker else None
    if not why and not comfy.alive():
        why = "ComfyUI does not answer at %s" % url
    try:
        for vid in res["ids"]:
            if why or vid in res["covers"]:
                continue
            row, old, t0 = rows.get(vid) or {}, covers / "ai-out" / (vid + ".png"), time.time()
            got = {"shape": row.get("shape")}
            try:
                why = _worker_guard(log) if worker else None
                if why:
                    continue
                if old.exists():
                    shutil.copy2(old, out_dir / "before" / (vid + ".png"))
                    with Image.open(old) as im:
                        got["before"] = look(vid, row, covers, im, states.get(vid))[0]
                if cfg["ai_where"] == "remote":
                    _mark(url, hold=PAINT_WAIT_S)
                tries, box = paint_tries(vid, row, cfg, comfy, covers, lambda: _again(cfg, url, worker, log), every)
                for n, (start, im, _m) in enumerate(tries, 1):
                    im.save(out_dir / "tries" / ("%s-%d-%s.png" % (vid, n, start)))
                im, note = _best(tries, box)
                im.save(out_dir / "after" / (vid + ".png"))
                got.update(note, each=[{"start": s, "seam": m} for s, _im, m in tries], seconds=round(time.time() - t0))
                log("%s: %s" % (vid, how(note)))
            except Paused as e:
                why = str(e)
                continue
            except Exception as e:
                got["error"] = str(e)[:200]
                log("%s: failed (%s)" % (vid, e))
            res["covers"][vid] = got
            results.write_text(json.dumps(res, indent=1), encoding="utf-8")
    finally:
        if cfg["ai_where"] == "remote":
            _unload(url, log)
    c = [v for v in res["covers"].values() if not v.get("error")]
    res["summary"] = {"asked": len(res["ids"]), "painted": len(c), "failed": len(res["covers"]) - len(c),
                      "line_before": sum((v.get("before") or {}).get("score", 0) >= Z.SEAM for v in c),
                      "line_after": sum(v["seam"]["score"] >= Z.SEAM for v in c),
                      "ai_first_try": sum(v["tries"] == 1 and v["seam"]["score"] < Z.SEAM for v in c),
                      "ai_second_try": sum(v["tries"] > 1 and v["seam"]["score"] < Z.SEAM for v in c),
                      "nothing_to_paint": sum(v["start"] == "none" for v in c), "stopped": why}
    results.write_text(json.dumps(res, indent=1), encoding="utf-8")
    _sheets(out_dir, res)
    log(json.dumps(res["summary"]))
    return res["summary"]


def _sheets(out_dir, res, per=4, px=480):
    """before | after for every painted cover, `per` to a picture, small enough to look at one by one."""
    from PIL import ImageDraw
    done = [v for v in res["ids"] if (out_dir / "after" / (v + ".png")).exists()]
    for n in range(0, len(done), per):
        sheet = Image.new("RGB", (px * 4 + 30, (px + 24) * ((min(per, len(done) - n) + 1) // 2)), "white")
        for i, vid in enumerate(done[n:n + per]):
            x, y = (i % 2) * (px * 2 + 30), (i // 2) * (px + 24)
            for k, sub in enumerate(("before", "after")):
                p = out_dir / sub / (vid + ".png")
                if p.exists():
                    sheet.paste(Image.open(p).convert("RGB").resize((px, px), Image.LANCZOS), (x + k * px, y + 20))
            ImageDraw.Draw(sheet).text((x + 4, y + 4), "%d  %s  before | after" % (n + i + 1, vid), fill="black")
        sheet.save(out_dir / ("sheet-%d.jpg" % (n // per + 1)), quality=92)


def approve(which, covers=None, lib=None, log=print):
    covers = covers_dir(covers)
    st = load_state(covers)
    # "all" leaves out the covers someone took out of their songs again: those stay out until that person picks them
    ids = [v for v, s in st.items() if s.get("status") == "review" and not s.get("undone")] if which == "all" else [which]
    n = 0
    for vid in ids:
        if apply_one(vid, covers, lib):
            s = {k: v for k, v in (st.get(vid) or {}).items() if k != "undone"}
            update_state(covers, {vid: dict(s, status="applied", t=int(time.time()))})
            n += 1
    log("%d AI covers written into the MP3s" % n)
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--dry-run", action="store_true")
    a = sub.add_parser("approve")
    a.add_argument("which")
    sub.add_parser("adopt", help="bring finished covers from the covers folder's out folder into Cover review (roadmap 62)")
    t = sub.add_parser("trial", help="paint covers into a folder of your choice, to compare with the ones there now")
    t.add_argument("--out", required=True)
    t.add_argument("--count", type=int, default=20)
    t.add_argument("--ids", default="", help="comma separated; without it, a mix of covers with and without a line")
    t.add_argument("--every-try", action="store_true", help="make both tries on every cover")
    args = ap.parse_args(argv)
    if args.cmd == "trial":
        trial(args.out, [i for i in args.ids.split(",") if i.strip()], args.count, every=args.every_try)
    elif args.cmd == "status":
        print(json.dumps(status()))
    elif args.cmd == "adopt":
        print("%d covers ready for review" % len(adopt_outside(log=print)))
    elif args.cmd == "run":
        run(limit=args.limit, dry=args.dry_run)
    else:
        approve(args.which)
    return 0


if __name__ == "__main__":
    sys.exit(main())
