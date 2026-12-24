r"""sonomill/covers/ai.py, was cover_ai.py (2 Dec 2026): works through the AI outpaint queue that cover_router writes (<covers>\ai-queue.jsonl).

For each song that needs AI (cover_settings.decide() said "ai_outpaint" or "smart_outpaint"), it builds a square canvas from
the kept original thumbnail: the picture (or the cropped panel) in the middle, the empty part pre-filled with a blur fill
and marked in a mask. ComfyUI paints the masked part. The result goes to <covers>\ai-out\<id>.png, and then:
  * hold_ai_for_review on (default): it waits there. `cover_ai.py approve <id|all>` (or the dashboard) writes it into the
    MP3, after saving the old cover in <covers>\backup.
  * hold_ai_for_review off: it is written into the MP3 at once, with the same backup.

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
"""
import argparse, io, json, os, random, sys, time, urllib.parse, urllib.request, uuid
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageStat

import sonomill.covers  # noqa: E402  (puts the app folder on the import path)
HERE = sonomill.covers.app_folder()   # the app folder (was this file's folder before the move)
from sonomill.covers import router as R  # noqa: E402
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


FINISHED = ("done", "review", "applied", "failed", "rejected")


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
OUTSIDE = ("out",)


def adopt_outside(covers=None, log=None):
    """Bring finished covers another painter left in OUTSIDE into the review flow. -> the ids taken, oldest queue first."""
    import shutil
    covers = covers_dir(covers)
    taken = {}
    for row in queue(covers):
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
            (covers / "ai-out").mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, covers / "ai-out" / (vid + ".png"))
            # Always held for review, whatever hold_ai_for_review says: another program painted it with its own settings.
            taken[vid] = {"status": "review", "t": int(time.time()), "method": row.get("method"), "painted": sub}
            break
    if taken:
        update_state(covers, taken)
        if log:
            log("%d covers painted outside this job are ready for review" % len(taken))
    return list(taken)


def status(covers=None):
    covers = covers_dir(covers)
    st = load_state(covers)
    counts = {}
    for v in st.values():
        counts[v.get("status", "?")] = counts.get(v.get("status", "?"), 0) + 1
    return {"waiting": len(queue(covers)), **counts}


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
def trim_gutter(pic, tol=10):
    """Cut blank bands (white paper, black bars) off a panel's edges, so the model grows the picture and not its margin.
    A band is a row/column that is almost one flat colour and very light or very dark. Trims at most GUTTER_MAX a side."""
    a = np.asarray(pic.convert("L"), dtype=np.float32)
    h, w = a.shape

    def blank(line):
        m = line.mean()
        return line.std() < tol and (m > 215 or m < 35)

    lim_x, lim_y = int(w * GUTTER_MAX), int(h * GUTTER_MAX)
    t = 0
    while t < lim_y and blank(a[t]):
        t += 1
    b = h
    while h - b < lim_y and blank(a[b - 1]):
        b -= 1
    l = 0
    while l < lim_x and blank(a[t:b, l]):
        l += 1
    r = w
    while w - r < lim_x and blank(a[t:b, r - 1]):
        r -= 1
    if (l, t, r, b) == (0, 0, w, h):
        return pic
    # step 2 px further in: anti-aliased panel lines would otherwise leave a thin light seam
    l, t = min(l + 2, w // 4) if l else 0, min(t + 2, h // 4) if t else 0
    r, b = max(r - 2, w * 3 // 4) if r < w else w, max(b - 2, h * 3 // 4) if b < h else h
    return pic.crop((l, t, r, b))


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


def canvas(img, method, info, side=SIDE):
    """(canvas RGB, mask L) for one picture: the picture or panel scaled to fit, centred, the rest pre-filled with a blur
    fill and white in the mask (white = paint here)."""
    im = R._rgb(img)
    box = info.get("inset") if method == "smart_outpaint" and info.get("inset") else info["content"]
    pic = im.crop(box)
    if method == "smart_outpaint":
        pic = trim_gutter(pic)
    w, h = pic.size
    k = side / max(w, h)
    pw, ph = max(1, round(w * k)), max(1, round(h * k))
    pic = pic.resize((pw, ph), Image.LANCZOS)
    x, y = (side - pw) // 2, (side - ph) // 2
    if method == "smart_outpaint":      # panels: start from the panel's own edge colours, not its paper margin
        base = edge_prefill(pic, side, x, y)
    else:                               # whole pictures: a blurred copy gives the model a real scene to grow
        base = R._fill(pic, (0, 0, pw, ph), "blur").resize((side, side), Image.LANCZOS)
        base.paste(pic, (x, y))
    mask = Image.new("L", (side, side), 255)
    keep = Image.new("L", (max(1, pw - 2 * FEATHER), max(1, ph - 2 * FEATHER)), 0)
    mask.paste(keep, (x + FEATHER if pw > 2 * FEATHER else x, y + FEATHER if ph > 2 * FEATHER else y))
    mask = mask.filter(ImageFilter.GaussianBlur(FEATHER / 2))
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
def _canvas_for(vid, row, covers):
    src = R.original_path(vid, covers)
    if src is None:
        raise FileNotFoundError("no original kept")
    im = R._rgb(src)
    shape, info = R.classify(im, has_title=row.get("shape") == "wide_title", text_only=row.get("shape") == "text_card")
    base, mask = canvas(im, row.get("method") or "ai_outpaint", info)
    return shape, base, mask


def _save_out(vid, out, covers):
    d = covers / "ai-out"
    d.mkdir(parents=True, exist_ok=True)
    p = d / (vid + ".png")
    out.save(p)
    return p


def paint_cloud(vid, row, cfg, service, covers):
    """Like paint(), through a hosted service (sonomill.covers.cloud). The service only sees a 496 px copy of the canvas,
    so its middle is softer than the original: "repaint" becomes "blend" here, and the original stays in the middle."""
    shape, base, mask = _canvas_for(vid, row, covers)
    out = service.paint(base, seed=random.randint(1, 2 ** 31))
    if out.size != base.size:
        out = out.resize(base.size, Image.LANCZOS)
    edge = cfg.get("ai_edge")
    return _save_out(vid, finish(out, base, mask, "blend" if edge not in ("keep_original", "blend") else edge), covers)


def paint(vid, row, cfg, comfy, covers):
    """-> output path. Raises on any failure (the caller records it and moves on)."""
    shape, base, mask = _canvas_for(vid, row, covers)
    img_name = comfy.upload(base, "sonomill_%s.png" % vid)
    mask_name = comfy.upload(mask, "sonomill_%s_mask.png" % vid)
    out = comfy.run(workflow_graph(img_name, mask_name, random.randint(1, 2 ** 31), prompt=PROMPTS.get(shape), shape=shape))
    if out.size != base.size:
        out = out.resize(base.size, Image.LANCZOS)
    return _save_out(vid, finish(out, base, mask, cfg.get("ai_edge")), covers)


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
    """Write <covers>\\ai-out\\<id>.png into the song's MP3 (old cover saved first). -> True when written.
    mp3: the song's path when the caller already knows it (the review page passes it, so a batch does not walk the library each time)."""
    p = covers / "ai-out" / (vid + ".png")
    mp3 = mp3 or _find_mp3(vid, lib)
    if not p.exists() or mp3 is None:
        return False
    R._backup_cover(vid, mp3, covers)
    from sonomill.fetch import extsources
    buf = io.BytesIO()
    Image.open(p).convert("RGB").resize((1000, 1000), Image.LANCZOS).save(buf, "JPEG", quality=92)
    extsources.embed_cover(mp3, buf.getvalue())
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
            adopt_outside(covers, log)                  # 62: before anything is painted, so none is painted twice
        except Exception as e:
            log("covers painted elsewhere were not checked: %s" % e)
    if not S.ai_on(cfg):
        log("AI outpaint is off (preset %s, where %s): nothing to do" % (cfg["preset"], cfg["ai_where"]))
        return {"done": 0, "skipped": "ai off"}
    together = not place and len(lanes.places(cfg)) > 1
    if together and not dry and queue(covers):
        return lanes.run_all(covers, cfg, min(limit or 10 ** 9, cfg["ai_per_night"] or 10 ** 9), log, now, comfy, lib, cloud)
    if not together and cfg["ai_quiet_hours_only"] and not in_window(cfg.get("ai_quiet_hours", "01:00-07:00"), now):
        log("outside the quiet hours %s: nothing started" % cfg.get("ai_quiet_hours"))
        return {"done": 0, "skipped": "not quiet hours"}
    todo = queue(covers)
    cap = min(x for x in (limit or 10 ** 9, cfg["ai_per_night"] or 10 ** 9))
    todo = todo[:cap]
    if dry or not todo:
        log("%d covers waiting for AI; this run would paint %d" % (len(queue(covers)), len(todo)))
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
    night = night or lanes.Night(covers, len(todo))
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
            try:
                if service is not None:
                    paint_cloud(vid, row, cfg, service, covers)
                    C.count_one(covers)
                else:
                    if cfg["ai_where"] == "remote":
                        _mark(url, hold=PAINT_WAIT_S)
                    paint(vid, row, cfg, comfy, covers)
                stat = "review"
                if not cfg["hold_ai_for_review"]:
                    stat = "applied" if apply_one(vid, covers, lib) else "done"
                st[vid] = {"status": stat, "t": int(time.time()), "method": row.get("method")}
                update_state(covers, {vid: st[vid]})
                done += 1
                log("cover %s: %s" % (vid, stat))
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


def _unload(url, log):
    try:
        from sonomill.worker import free as WF
        WF.free(["the cover run ended"], kinds=("comfy",), urls=[url], log=log)
    except Exception:
        pass


def approve(which, covers=None, lib=None, log=print):
    covers = covers_dir(covers)
    st = load_state(covers)
    ids = [v for v, s in st.items() if s.get("status") == "review"] if which == "all" else [which]
    n = 0
    for vid in ids:
        if apply_one(vid, covers, lib):
            update_state(covers, {vid: dict(st.get(vid) or {}, status="applied", t=int(time.time()))})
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
    args = ap.parse_args(argv)
    if args.cmd == "status":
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
