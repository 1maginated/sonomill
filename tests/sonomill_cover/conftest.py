from __future__ import annotations

import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))   # the repo root, where sonomill_cover lives

from sonomill_cover import FaceFinder, resolve_model  # noqa: E402

DATA = HERE / "data"


@pytest.fixture(scope="session")
def face_finder():
    """The real YuNet when SONOMILL_YUNET_MODEL names its file, otherwise skip the face tests (tests/_no_network.py)."""
    if os.environ.get("SONOMILL_OFFLINE"):
        pytest.skip("offline run")
    path = resolve_model(allow_download=False)
    if path is None:
        pytest.skip("set SONOMILL_YUNET_MODEL to the YuNet model file to run this")
    return FaceFinder(path)


@pytest.fixture(scope="session")
def no_faces():
    return FaceFinder.disabled()


def load_sample(name: str) -> np.ndarray:
    p = DATA / name
    if not p.is_file():
        pytest.skip(f"sample {name} missing; run python tests/fetch_samples.py")
    return cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB)
