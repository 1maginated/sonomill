import cv2
import pytest

import synth
from sonomill_cover import Box, LogoLibrary, find_overlay_marks


def covers(found: list[Box], target: tuple[int, int, int, int]) -> bool:
    t = Box(*target)
    return any(f.intersect(t).area >= 0.6 * t.area for f in found)


@pytest.mark.parametrize("corner", ["tl", "tr", "bl", "br"])
def test_white_corner_mark_found(corner):
    img, box = synth.music_video_with_mark(seed=11, corner=corner)
    assert covers(find_overlay_marks(img), box)


def test_black_corner_mark_found():
    img = (synth.art(1280, 720, 13) * 0.5 + 90).astype("uint8")
    box = synth.draw_mark(img, "LOGO", "tr", colour=(10, 10, 10))
    assert covers(find_overlay_marks(synth.jpeg(img)), box)


def test_no_marks_on_plain_art():
    hits = sum(bool(find_overlay_marks(synth.art(1280, 720, s))) for s in range(30))
    assert hits == 0


def test_centre_title_text_is_left_alone():
    img = (synth.art(1280, 720, 3) * 0.55 + 50).astype("uint8")
    cv2.putText(img, "TITLE", (500, 380), cv2.FONT_HERSHEY_DUPLEX, 1.4, (255, 255, 255), 3)
    assert find_overlay_marks(img) == []


def test_template_library_finds_known_logo(tmp_path):
    img, box = synth.music_video_with_mark(seed=14, corner="br")
    x, y, w, h = box
    tpl = img[y - 4:y + h + 4, x - 4:x + w + 4]
    cv2.imwrite(str(tmp_path / "channel.png"), cv2.cvtColor(tpl, cv2.COLOR_RGB2BGR))
    lib = LogoLibrary(tmp_path)
    assert covers(lib.find(img), box)
    # and not on a frame without it
    assert lib.find(synth.art(1280, 720, 15)) == []


def test_empty_library_finds_nothing(tmp_path):
    assert LogoLibrary(tmp_path).find(synth.art(1280, 720, 1)) == []
    assert LogoLibrary(None).find(synth.art(1280, 720, 1)) == []
