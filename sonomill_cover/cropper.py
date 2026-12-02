"""Turn a YouTube thumbnail into a square album cover (CPU only).

Pipeline (cheapest first, stop as soon as one step is sure):

1. Reject YouTube's 120x90 grey "missing thumbnail" placeholder.
2. Trim solid letterbox / pillarbox bars.
3. Look for a sharp near-square cover on blurred side bars and take just that.
4. If what is left is already near-square, centre-square it.
5. Otherwise find faces (YuNet) and corner logos / corner text, then let
   ``smartcrop`` (MIT) score candidate squares with faces boosted and logos
   penalised. Keep the best square that holds every face and touches no logo,
   sliding first and shrinking a little (down to ``min_scale``) only if needed.
6. If a small piece of a logo is still inside, patch it with OpenCV inpaint.
7. Fall back to a centre crop if anything fails.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
import smartcrop
from PIL import Image

from .bars import BarConfig, find_content_box, find_embedded_cover
from .faces import FaceFinder
from .logos import LogoConfig, LogoLibrary, find_overlay_marks
from .types import Box

log = logging.getLogger(__name__)

Mode = Literal["smart", "center", "cover"]
Method = Literal["cover-on-blur", "already-square", "smart", "center", "custom"]


class PlaceholderThumbnail(ValueError):
    """YouTube returned its grey 'no thumbnail' image (try another size)."""


@dataclass(frozen=True)
class CoverConfig:
    bars: BarConfig = field(default_factory=BarConfig)
    logos: LogoConfig = field(default_factory=LogoConfig)
    square_lo: float = 0.92          # content this close to square is used whole
    square_hi: float = 1.08
    min_scale: float = 0.85          # smallest square, as a share of the short side
    scale_steps: int = 3
    work_side: int = 256             # smartcrop scores a copy with this short side
    face_weight: float = 2.0
    logo_weight: float = -4.0
    detect_overlay_marks: bool = True
    inpaint_leftovers: bool = True
    inpaint_max_frac: float = 0.02   # patch only if the logo piece is < 2% of the cover
    jpeg_quality: int = 92


@dataclass
class CoverResult:
    image: Image.Image                         # the square cover (RGB)
    box: tuple[int, int, int, int]             # crop box in the source image (x, y, w, h)
    method: Method
    content_box: tuple[int, int, int, int]     # source minus solid bars
    faces: list[tuple[int, int, int, int]] = field(default_factory=list)
    forbidden: list[tuple[int, int, int, int]] = field(default_factory=list)
    inpainted: bool = False
    notes: list[str] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)

    @property
    def total_ms(self) -> float:
        return self.timings_ms.get("total", 0.0)

    def save(self, path: str | Path, quality: int = 92) -> None:
        self.image.save(path, quality=quality, optimize=True)

    def to_dict(self) -> dict:
        return {"box": self.box, "method": self.method, "content_box": self.content_box,
                "faces": self.faces, "forbidden": self.forbidden, "inpainted": self.inpainted,
                "notes": self.notes, "timings_ms": {k: round(v, 2) for k, v in self.timings_ms.items()},
                "size": self.image.size}


# ---------------------------------------------------------------- helpers

def load_rgb(src: str | Path | Image.Image | np.ndarray) -> np.ndarray:
    """Load a path / PIL image / RGB ndarray as a contiguous uint8 RGB array."""
    if isinstance(src, np.ndarray):
        arr = src
        if arr.ndim == 2:
            arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
        elif arr.shape[2] == 4:
            arr = arr[..., :3]
        return np.ascontiguousarray(arr, dtype=np.uint8)
    if not isinstance(src, Image.Image):
        src = Image.open(src)
    return np.asarray(src.convert("RGB"), dtype=np.uint8).copy()


def is_placeholder(rgb: np.ndarray) -> bool:
    h, w = rgb.shape[:2]
    return (w, h) == (120, 90) and float(rgb.std()) < 25


def centre_square(box: Box) -> Box:
    side = min(box.w, box.h)
    return Box(box.x + (box.w - side) // 2, box.y + (box.h - side) // 2, side, side)


def _faces_fit(cand: Box, faces: list[Box]) -> bool:
    return all(cand.contains(f) for f in faces)


def choose_square(rgb: np.ndarray, faces: list[Box], forbidden: list[Box],
                  cfg: CoverConfig) -> tuple[Box, list[str]]:
    """Pick a square inside ``rgb`` (whole image is the search area)."""
    notes: list[str] = []
    h, w = rgb.shape[:2]
    side = min(w, h)
    s = min(1.0, cfg.work_side / side)
    small = cv2.resize(rgb, (max(1, round(w * s)), max(1, round(h * s))),
                       interpolation=cv2.INTER_AREA) if s < 1 else rgb
    sh, sw = small.shape[:2]
    boost = np.zeros((sh, sw), np.float32)
    for f in faces:
        g = f.grown(0.4).scaled(s)
        boost[max(0, g.y):max(0, g.y1), max(0, g.x):max(0, g.x1)] += cfg.face_weight
    for z in forbidden:
        g = z.scaled(s)
        boost[max(0, g.y):max(0, g.y1), max(0, g.x):max(0, g.x1)] += cfg.logo_weight
    sside = min(sw, sh)
    # analyse() (not crop()) so smaller squares are offered too: crop() never
    # scores a square smaller than the short side.
    res = smartcrop.SmartCrop().analyse(
        Image.fromarray(small), sside, sside, min_scale=cfg.min_scale,
        max_scale=1.0, num_scale_steps=cfg.scale_steps, step=4, boost=boost)

    cands = []
    for c in res["crops"]:
        b = Box(round(c["x"] / s), round(c["y"] / s), round(c["width"] / s), round(c["height"] / s))
        side_b = min(b.w, b.h, w - b.x, h - b.y)
        b = Box(b.x, b.y, side_b, side_b)
        cands.append((b, c["score"]))

    def overlap(b: Box) -> int:
        return sum(b.intersect(z).area for z in forbidden)

    # Prefer: no logo, all faces, biggest square, best score.
    biggest_face = max(faces, key=lambda f: f.area) if faces else None
    tiers = [
        lambda b: overlap(b) == 0 and _faces_fit(b, faces),
        lambda b: overlap(b) == 0 and (biggest_face is None or b.contains(biggest_face)),
        lambda b: overlap(b) == 0,
    ]
    for i, ok in enumerate(tiers):
        good = [(b, sc) for b, sc in cands if ok(b)]
        if good:
            if i == 1:
                notes.append("not every face fits; kept the largest")
            elif i == 2 and faces:
                notes.append("faces could not be kept clear of logos")
            # Largest size first (within one scale step), then score.
            best = max(good, key=lambda t: (round(t[0].w / side, 2), t[1]))
            return best[0], notes
    notes.append("every square touches a logo; picked the least overlap")
    best = min(cands, key=lambda t: (overlap(t[0]), -t[0].w, -t[1]))
    return best[0], notes


def _inpaint(rgb: np.ndarray, crop: Box, forbidden: list[Box], cfg: CoverConfig) -> bool:
    pieces = [crop.intersect(z) for z in forbidden]
    pieces = [p for p in pieces if p.area]
    if not pieces or sum(p.area for p in pieces) > cfg.inpaint_max_frac * crop.area:
        return False
    mask = np.zeros(rgb.shape[:2], np.uint8)
    for p in pieces:
        mask[p.y:p.y1, p.x:p.x1] = 255
    rgb[:] = cv2.inpaint(rgb, mask, 5, cv2.INPAINT_TELEA)
    return True


# ---------------------------------------------------------------- main API

_default_faces: FaceFinder | None = None


def default_face_finder() -> FaceFinder:
    global _default_faces
    if _default_faces is None:
        _default_faces = FaceFinder()
    return _default_faces


def make_square_cover(
    src: str | Path | Image.Image | np.ndarray,
    *,
    size: int | None = None,
    mode: Mode = "smart",
    config: CoverConfig = CoverConfig(),
    face_finder: FaceFinder | None = None,
    logo_library: LogoLibrary | None = None,
    custom_box: tuple[int, int, int, int] | None = None,
) -> CoverResult:
    """Make a square cover from a thumbnail.

    ``mode``: ``smart`` (default), ``center`` (plain centre square after bar
    trim) or ``cover`` (same as smart; kept so a per-track override can ask for
    it explicitly). ``custom_box`` skips detection and uses that square.
    ``size``: output side in pixels (default: keep the crop's own size).
    """
    t: dict[str, float] = {}
    t0 = time.perf_counter()

    def lap(name: str, since: float) -> float:
        now = time.perf_counter()
        t[name] = (now - since) * 1000
        return now

    rgb = load_rgb(src)
    tick = lap("load", t0)
    if is_placeholder(rgb):
        raise PlaceholderThumbnail("YouTube placeholder thumbnail (120x90 grey)")
    H, W = rgb.shape[:2]
    notes: list[str] = []
    faces: list[Box] = []
    forbidden: list[Box] = []
    inpainted = False

    if custom_box is not None:
        crop, method, content = centre_square(Box(*custom_box)), "custom", Box(0, 0, W, H)
    else:
        content = find_content_box(rgb, config.bars)
        tick = lap("bars", tick)
        view = rgb[content.y:content.y1, content.x:content.x1]
        crop = None
        method: Method = "center"
        if mode != "center":
            cover = find_embedded_cover(view, config.bars)
            tick = lap("cover_detect", tick)
            if cover is not None:
                crop, method = centre_square(cover).shift(content.x, content.y), "cover-on-blur"
            elif mode == "cover":
                notes.append("no embedded cover found; used smart crop")
        if crop is None:
            ar = content.w / max(1, content.h)
            if config.square_lo <= ar <= config.square_hi:
                crop, method = centre_square(content), "already-square"
            elif mode == "center":
                crop = centre_square(content)
            else:
                try:
                    finder = face_finder or default_face_finder()
                    faces = [b for b, _ in finder.find(view)]
                    tick = lap("faces", tick)
                    if logo_library is not None:
                        forbidden += logo_library.find(view)
                    if config.detect_overlay_marks:
                        forbidden += find_overlay_marks(view, config.logos)
                    tick = lap("logos", tick)
                    local, n = choose_square(view, faces, forbidden, config)
                    notes += n
                    tick = lap("smartcrop", tick)
                    if config.inpaint_leftovers and forbidden:
                        view = view.copy()
                        inpainted = _inpaint(view, local, forbidden, config)
                        if inpainted:
                            rgb = rgb.copy()
                            rgb[content.y:content.y1, content.x:content.x1] = view
                            notes.append("patched a small logo piece (inpaint)")
                    crop, method = local.shift(content.x, content.y), "smart"
                except Exception as e:  # never fail a download over a cover
                    log.exception("smart crop failed, using centre")
                    notes.append(f"smart crop failed ({type(e).__name__}); centre crop")
                    crop, method = centre_square(content), "center"

    out = Image.fromarray(rgb[crop.y:crop.y1, crop.x:crop.x1])
    if size and out.size != (size, size):
        out = out.resize((size, size), Image.Resampling.LANCZOS)
    t["total"] = (time.perf_counter() - t0) * 1000
    shift = lambda b: b.shift(content.x, content.y).as_tuple()  # noqa: E731
    return CoverResult(image=out, box=crop.as_tuple(), method=method,
                       content_box=content.as_tuple(), faces=[shift(f) for f in faces],
                       forbidden=[shift(z) for z in forbidden], inpainted=inpainted,
                       notes=notes, timings_ms=t)


def draw_debug(src: str | Path | Image.Image | np.ndarray, result: CoverResult) -> Image.Image:
    """Source image with the content box (blue), faces (green), logos (red), crop (yellow)."""
    img = cv2.cvtColor(load_rgb(src), cv2.COLOR_RGB2BGR)
    th = max(2, img.shape[1] // 400)

    def rect(b, colour):
        x, y, w, h = b
        cv2.rectangle(img, (x, y), (x + w - 1, y + h - 1), colour, th)

    rect(result.content_box, (255, 128, 0))
    for f in result.faces:
        rect(f, (0, 200, 0))
    for z in result.forbidden:
        rect(z, (0, 0, 255))
    rect(result.box, (0, 230, 255))
    cv2.putText(img, result.method, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 230, 255), 2)
    return Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
