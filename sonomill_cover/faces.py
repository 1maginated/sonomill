"""Face detection with OpenCV's built-in YuNet detector (cv2.FaceDetectorYN).

The YuNet weights (MIT, 232 KB) are not shipped. They are fetched once into a
cache folder, checked against a pinned SHA-256, and reused. If the model can't
be found or fetched, face detection is skipped and the crop still works.
"""

from __future__ import annotations

import hashlib
import logging
import os
import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from .types import Box

log = logging.getLogger(__name__)

MODEL_NAME = "face_detection_yunet_2023mar.onnx"
MODEL_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
MODEL_URLS = (
    # Official OpenCV model zoo (git LFS, served via a redirect).
    "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
    "face_detection_yunet_2023mar.onnx",
    # Same bytes (identical SHA-256) from the YuNet authors' training repo.
    "https://raw.githubusercontent.com/ShiqiYu/libfacedetection.train/master/onnx/"
    "yunet_s_640_640.onnx",
)
ENV_MODEL = "SONOMILL_YUNET_MODEL"   # explicit path to the .onnx
ENV_CACHE = "SONOMILL_CACHE_DIR"     # cache folder override


def cache_dir() -> Path:
    if os.environ.get(ENV_CACHE):
        return Path(os.environ[ENV_CACHE])
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Sonomill" / "cache"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "sonomill"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve_model(allow_download: bool = True) -> Path | None:
    """Return a verified YuNet model path, downloading it once if allowed."""
    if os.environ.get(ENV_MODEL):
        p = Path(os.environ[ENV_MODEL])
        return p if p.is_file() else None
    target = cache_dir() / "models" / MODEL_NAME
    if target.is_file() and _sha256(target) == MODEL_SHA256:
        return target
    if not allow_download:
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    for url in MODEL_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Sonomill-cover/0.1"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read(2_000_000)
            if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
                log.warning("YuNet download from %s failed the checksum", url)
                continue
            tmp = target.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(target)
            return target
        except OSError as e:  # network errors, HTTP errors
            log.warning("YuNet download from %s failed: %s", url, e)
    return None


class FaceFinder:
    """Thin wrapper that keeps one detector and resizes it per image."""

    def __init__(self, model_path: Path | None = None, *, score_threshold: float = 0.75,
                 max_side: int = 640, allow_download: bool = True):
        self.max_side = max_side
        path = model_path or resolve_model(allow_download)
        self._det = None
        if path is None:
            log.warning("YuNet model unavailable; face detection is off")
            return
        self._det = cv2.FaceDetectorYN.create(str(path), "", (320, 320),
                                              score_threshold, 0.3, 50)

    @classmethod
    def disabled(cls) -> "FaceFinder":
        """A finder that never finds faces and never touches the network."""
        self = cls.__new__(cls)
        self.max_side, self._det = 640, None
        return self

    @property
    def available(self) -> bool:
        return self._det is not None

    def find(self, rgb: np.ndarray) -> list[tuple[Box, float]]:
        """Return (box, score) for each face, in the coordinates of ``rgb``."""
        if self._det is None:
            return []
        h, w = rgb.shape[:2]
        s = min(1.0, self.max_side / max(h, w))
        img = rgb if s == 1.0 else cv2.resize(rgb, (round(w * s), round(h * s)),
                                              interpolation=cv2.INTER_AREA)
        bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        self._det.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, faces = self._det.detect(bgr)
        out: list[tuple[Box, float]] = []
        if faces is None:
            return out
        for f in faces:
            x, y, fw, fh = (float(v) / s for v in f[:4])
            box = Box(max(0, round(x)), max(0, round(y)), round(fw), round(fh))
            out.append((box, float(f[-1])))
        return out
