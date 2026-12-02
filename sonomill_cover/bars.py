"""Find the real picture inside a thumbnail.

Two cheap detectors, no models:

* ``find_content_box`` trims solid bars (black letterbox/pillarbox, or a flat
  colour) with a row/column scan.
* ``find_embedded_cover`` finds a sharp, near-square album cover sitting on a
  blurred copy of itself (the common "Official Audio" layout) with a
  per-column / per-row sharpness profile.

Thresholds come from the Sonomill research report and were tuned only on
synthetic images. They live in :class:`BarConfig` so they can be tuned on a
labelled set of real thumbnails later.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .types import Box


@dataclass(frozen=True)
class BarConfig:
    dark_max: float = 28.0        # a bar row/col mean must be below this (if black) ...
    std_max: float = 10.0         # ... and this flat (std of gray values)
    color_tol: float = 14.0       # flat coloured bars: |mean - edge colour| below this
    color_std_max: float = 4.0    # ... and flatter than this
    min_bar: int = 2              # thinner than this is just JPEG fuzz, keep it
    max_trim_frac: float = 0.6    # never trim more than this share of either axis
    sym_tol_frac: float = 0.04    # coloured (non-black) bars must be symmetric within this
    # embedded cover
    sharp_ratio: float = 0.30     # side strip sharpness < ratio * centre sharpness
    smooth_px: int = 9            # box filter on the sharpness profile
    min_side_frac: float = 0.06   # each blurred side must be at least this wide
    square_lo: float = 0.88       # accepted cover aspect (w/h)
    square_hi: float = 1.12


def _flat_run(means: np.ndarray, stds: np.ndarray, ref: float, cfg: BarConfig,
              dark: bool) -> int:
    """Length of the run of flat lines starting at index 0."""
    if dark:
        ok = (stds <= cfg.std_max) & (means <= cfg.dark_max)
    else:
        # Coloured bars are drawn by an editor, so they are much flatter than any
        # real wall or sky; demand that.
        ok = (stds <= cfg.color_std_max) & (np.abs(means - ref) <= cfg.color_tol)
    bad = np.flatnonzero(~ok)
    return int(bad[0]) if len(bad) else len(ok)


def _trim_axis(gray: np.ndarray, axis: int, cfg: BarConfig) -> tuple[int, int]:
    """Return (start, end) of content along rows (axis=0) or columns (axis=1)."""
    red = 1 if axis == 0 else 0  # cv2.reduce: 1 collapses columns -> one value per row
    means = cv2.reduce(gray, red, cv2.REDUCE_AVG).ravel()
    sq = cv2.reduce(gray * gray, red, cv2.REDUCE_AVG).ravel()
    stds = np.sqrt(np.maximum(sq - means * means, 0))
    n = len(means)
    lo_ref, hi_ref = float(means[0]), float(means[-1])
    lo_dark, hi_dark = lo_ref <= cfg.dark_max, hi_ref <= cfg.dark_max
    lo = _flat_run(means, stds, lo_ref, cfg, lo_dark)
    hi = _flat_run(means[::-1], stds[::-1], hi_ref, cfg, hi_dark)
    lo = lo if lo >= cfg.min_bar else 0
    hi = hi if hi >= cfg.min_bar else 0
    # Coloured bars must come in symmetric pairs; a lone flat strip of sky or wall
    # is more likely content than a bar.
    tol = max(4, int(cfg.sym_tol_frac * n))
    if lo and not lo_dark and not (hi and abs(lo - hi) <= tol):
        lo = 0
    if hi and not hi_dark and not (lo and abs(lo - hi) <= tol):
        hi = 0
    if lo + hi > cfg.max_trim_frac * n:
        return 0, n
    return lo, n - hi


def find_content_box(rgb: np.ndarray, cfg: BarConfig = BarConfig()) -> Box:
    """Trim solid letterbox / pillarbox bars. Returns the content box."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    h, w = gray.shape
    y0, y1 = _trim_axis(gray, 0, cfg)
    x0, x1 = _trim_axis(gray[y0:y1], 1, cfg)
    # A second row pass catches a frame that has both kinds of bar.
    y0b, y1b = _trim_axis(gray[y0:y1, x0:x1], 0, cfg)
    return Box(x0, y0 + y0b, x1 - x0, y1b - y0b)


def _sharp_span(profile: np.ndarray, cfg: BarConfig) -> tuple[int, int] | None:
    n = len(profile)
    k = max(1, cfg.smooth_px)
    prof = np.convolve(profile, np.ones(k) / k, mode="same")
    centre = float(np.median(prof[n // 3: 2 * n // 3]))
    if centre <= 1e-6:
        return None
    sharp = np.nonzero(prof >= cfg.sharp_ratio * centre)[0]
    if len(sharp) == 0:
        return None
    lo, hi = int(sharp[0]), int(sharp[-1]) + 1
    # The box filter blurs the cover edge outward by about k/2 pixels.
    lo = min(lo + k // 2, n)
    hi = max(hi - k // 2, lo)
    return lo, hi


def _sides_are_soft(energy: np.ndarray, lo: int, hi: int, axis: int, cfg: BarConfig) -> bool:
    prof = energy.mean(axis=axis)
    inner = float(prof[lo:hi].mean()) if hi > lo else 0.0
    parts = [prof[:lo], prof[hi:]]
    side = [float(p.mean()) for p in parts if len(p)]
    return bool(side) and inner > 0 and max(side) < cfg.sharp_ratio * inner


def find_embedded_cover(rgb: np.ndarray, cfg: BarConfig = BarConfig()) -> Box | None:
    """Find a sharp near-square cover on blurred side bars, or None.

    ``rgb`` should already have solid bars trimmed.
    """
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    energy = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))

    cols = _sharp_span(energy.mean(axis=0), cfg)
    if cols is None:
        return None
    x0, x1 = cols
    min_side = cfg.min_side_frac * w
    if x0 < min_side or (w - x1) < min_side:
        return None  # no clear blurred bar on both sides
    if not _sides_are_soft(energy, x0, x1, 0, cfg):
        return None

    # Rows inside the sharp columns: the cover may also be shorter than the frame.
    y0, y1 = 0, h
    rows = _sharp_span(energy[:, x0:x1].mean(axis=1), cfg)
    if rows is not None:
        ry0, ry1 = rows
        if (ry0 >= cfg.min_side_frac * h and (h - ry1) >= cfg.min_side_frac * h
                and _sides_are_soft(energy[:, x0:x1], ry0, ry1, 1, cfg)):
            y0, y1 = ry0, ry1

    bw, bh = x1 - x0, y1 - y0
    if bh <= 0 or not (cfg.square_lo <= bw / bh <= cfg.square_hi):
        return None
    return Box(x0, y0, bw, bh)
