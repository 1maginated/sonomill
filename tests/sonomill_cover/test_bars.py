import numpy as np

import synth
from sonomill_cover import Box, find_content_box, find_embedded_cover


def close(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


# ---- solid bars

def test_letterbox_trimmed_exactly():
    img, expected = synth.letterboxed_hq()
    assert close(find_content_box(img).as_tuple(), expected, 2)


def test_solid_colour_pillarbox_trimmed():
    img, expected = synth.solid_pillarbox()
    assert close(find_content_box(img).as_tuple(), expected, 3)


def test_black_pillarbox_and_letterbox_together():
    frame = np.zeros((360, 480, 3), np.uint8)
    frame[45:315, 60:420] = synth.art(360, 270, 9)
    assert close(find_content_box(synth.jpeg(frame)).as_tuple(), (60, 45, 360, 270), 2)


def test_dark_scene_not_trimmed():
    img = synth.dark_scene()
    assert find_content_box(img).as_tuple() == (0, 0, 1280, 720)


def test_flat_edged_art_not_trimmed():
    # Mid-tone art whose edge columns happen to be fairly flat (like a studio wall).
    img, _ = synth.music_video_with_mark()
    assert find_content_box(img).as_tuple() == (0, 0, 1280, 720)


def test_one_sided_flat_colour_strip_is_content():
    img = synth.art(1280, 720, 12)
    img[:, :150] = (200, 180, 40)  # a flat yellow wall on one side only
    assert find_content_box(img).x == 0


def test_never_trims_most_of_the_frame():
    frame = np.zeros((720, 1280, 3), np.uint8)
    frame[340:380, 600:680] = 255  # tiny bright patch on black
    box = find_content_box(frame)
    assert box.w * box.h >= 0.3 * 1280 * 720


# ---- embedded cover on blurred bars

def test_cover_on_blur_found():
    img, expected = synth.cover_on_blur()
    box = find_embedded_cover(img)
    assert box is not None and close(box.as_tuple(), expected, 6)


def test_smaller_cover_on_blur_found_on_both_axes():
    img, expected = synth.cover_on_blur(side=500)
    box = find_embedded_cover(img)
    assert box is not None and close(box.as_tuple(), expected, 6)


def test_off_centre_cover_found():
    img, expected = synth.cover_on_blur(offset=120, seed=21)
    box = find_embedded_cover(img)
    assert box is not None and close(box.as_tuple(), expected, 6)


def test_plain_art_is_not_a_cover():
    for seed in range(10):
        assert find_embedded_cover(synth.art(1280, 720, seed)) is None


def test_tall_sharp_subject_on_bokeh_is_not_a_cover():
    # The main false-positive risk from the research report.
    assert find_embedded_cover(synth.sharp_subject_on_bokeh()) is None


def test_flat_image_is_not_a_cover():
    assert find_embedded_cover(np.full((720, 1280, 3), 90, np.uint8)) is None


def test_box_helpers():
    a, b = Box(0, 0, 10, 10), Box(5, 5, 10, 10)
    assert a.intersect(b).as_tuple() == (5, 5, 5, 5)
    assert Box(0, 0, 20, 20).contains(a) and not a.contains(b)
    assert Box(10, 10, 10, 10).grown(0.5).as_tuple() == (8, 8, 14, 14)
