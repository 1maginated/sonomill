"""Sonomill default cover cropper: YouTube thumbnail -> square album cover, CPU only."""

from .bars import BarConfig, find_content_box, find_embedded_cover
from .cropper import (CoverConfig, CoverResult, PlaceholderThumbnail, draw_debug,
                      make_square_cover)
from .faces import FaceFinder, resolve_model
from .logos import LogoConfig, LogoLibrary, find_overlay_marks
from .types import Box

__all__ = [
    "BarConfig", "Box", "CoverConfig", "CoverResult", "FaceFinder", "LogoConfig",
    "LogoLibrary", "PlaceholderThumbnail", "draw_debug", "find_content_box",
    "find_embedded_cover", "find_overlay_marks", "make_square_cover", "resolve_model",
]
__version__ = "0.1.0"
