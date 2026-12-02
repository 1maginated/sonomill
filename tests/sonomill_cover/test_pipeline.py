import json
import statistics
import time

import numpy as np
import pytest
from PIL import Image

import synth
from conftest import load_sample
from sonomill_cover import (Box, CoverConfig, PlaceholderThumbnail, draw_debug,
                            make_square_cover)
from sonomill_cover import cropper
from sonomill_cover.cli import main as cli_main


def is_square(r, side=None):
    w, h = r.image.size
    return w == h and (side is None or w == side)


# ---- method selection

def test_placeholder_rejected(no_faces):
    with pytest.raises(PlaceholderThumbnail):
        make_square_cover(synth.placeholder(), face_finder=no_faces)


def test_cover_on_blur_takes_the_cover(no_faces):
    img, (x, y, s, _) = synth.cover_on_blur()
    r = make_square_cover(img, face_finder=no_faces)
    assert r.method == "cover-on-blur" and is_square(r)
    assert abs(r.box[0] - x) <= 6 and abs(r.box[2] - s) <= 8


def test_pillarboxed_square_art_used_whole(no_faces):
    img, expected = synth.solid_pillarbox()
    r = make_square_cover(img, face_finder=no_faces)
    assert r.method == "already-square"
    assert all(abs(a - b) <= 3 for a, b in zip(r.box, expected))


def test_letterboxed_hq_has_no_black_in_cover(no_faces):
    img, _ = synth.letterboxed_hq()
    r = make_square_cover(img, face_finder=no_faces)
    assert r.method == "smart" and is_square(r, 270)
    arr = np.asarray(r.image)
    assert arr[:3].mean() > 30 and arr[-3:].mean() > 30  # no black rows left


def test_already_square_input_passes_through(no_faces):
    img = synth.art(600, 600, 3)
    r = make_square_cover(img, face_finder=no_faces)
    assert r.method == "already-square" and r.box == (0, 0, 600, 600)


def test_portrait_input_gives_square(no_faces):
    r = make_square_cover(synth.art(720, 1280, 4), face_finder=no_faces)
    assert is_square(r, 720)


def test_sharp_subject_on_bokeh_not_treated_as_cover(no_faces):
    r = make_square_cover(synth.sharp_subject_on_bokeh(), face_finder=no_faces)
    assert r.method == "smart"


# ---- logo avoidance

@pytest.mark.parametrize("corner", ["tl", "tr", "bl", "br"])
def test_square_avoids_corner_mark(no_faces, corner):
    img, mark = synth.music_video_with_mark(seed=11, corner=corner)
    r = make_square_cover(img, face_finder=no_faces)
    assert Box(*r.box).intersect(Box(*mark)).area == 0


def test_choose_square_slides_before_shrinking():
    img = synth.art(1280, 720, 5)
    logo = Box(300, 600, 120, 60)       # would sit inside a centre square
    crop, notes = cropper.choose_square(img, [], [logo], CoverConfig())
    assert crop.intersect(logo).area == 0
    assert crop.w == 720                 # slid, did not shrink
    assert notes == []


def test_choose_square_keeps_faces():
    img = synth.art(1280, 720, 6)
    face = Box(60, 200, 150, 180)        # far left
    crop, _ = cropper.choose_square(img, [face], [], CoverConfig())
    assert crop.contains(face)


def test_choose_square_shrinks_when_logo_blocks_every_full_square():
    img = synth.art(1280, 720, 7)
    # Logos at the bottom corners of every full-height square position.
    logos = [Box(0, 640, 1280, 60)]
    crop, _ = cropper.choose_square(img, [], logos, CoverConfig())
    assert crop.intersect(logos[0]).area == 0 and crop.w < 720


def test_small_leftover_logo_is_inpainted(no_faces):
    img = synth.art(1280, 720, 8)
    cfg = CoverConfig(detect_overlay_marks=False)

    class OneLogo:
        def find(self, _):
            return [Box(600, 300, 80, 80)]  # every allowed square overlaps it a little

    r = make_square_cover(img, face_finder=no_faces, logo_library=OneLogo(), config=cfg)
    assert r.inpainted and "inpaint" in " ".join(r.notes)


# ---- faces (real public photos, YuNet)

@pytest.mark.parametrize("name,x_frac", [("lena.jpg", 0.0), ("lena.jpg", 1.0),
                                         ("messi5.jpg", 0.0), ("messi5.jpg", 1.0)])
def test_real_face_kept_when_off_centre(face_finder, name, x_frac):
    frame, _ = synth.place_photo(load_sample(name), x_frac=x_frac)
    r = make_square_cover(frame, face_finder=face_finder)
    assert r.faces, "YuNet should see the face"
    for f in r.faces:
        assert Box(*r.box).contains(Box(*f))


def test_face_finder_reports_faces(face_finder):
    faces = face_finder.find(load_sample("lena.jpg"))
    assert len(faces) == 1 and faces[0][1] > 0.8


# ---- modes, API shapes, robustness

def test_center_mode_is_plain_centre(no_faces):
    img, _ = synth.music_video_with_mark()
    r = make_square_cover(img, mode="center", face_finder=no_faces)
    assert r.method == "center" and r.box == (280, 0, 720, 720)


def test_custom_box(no_faces):
    r = make_square_cover(synth.art(1280, 720, 1), custom_box=(10, 20, 300, 300), face_finder=no_faces)
    assert r.box == (10, 20, 300, 300) and r.method == "custom"


def test_inputs_path_pil_array_agree(tmp_path, no_faces):
    img, _ = synth.cover_on_blur()
    p = tmp_path / "t.png"
    Image.fromarray(img).save(p)
    boxes = {make_square_cover(src, face_finder=no_faces).box
             for src in (img, Image.fromarray(img), p, str(p))}
    assert len(boxes) == 1


def test_rgba_and_gray_inputs(no_faces):
    rgba = np.dstack([synth.art(640, 360, 2), np.full((360, 640), 255, np.uint8)])
    assert is_square(make_square_cover(rgba, face_finder=no_faces))
    gray = synth.art(640, 360, 2)[..., 0]
    assert is_square(make_square_cover(gray, face_finder=no_faces))


def test_output_size(no_faces):
    r = make_square_cover(synth.art(1280, 720, 1), size=500, face_finder=no_faces)
    assert r.image.size == (500, 500)


def test_smartcrop_failure_falls_back_to_centre(monkeypatch, no_faces):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(cropper, "choose_square", boom)
    r = make_square_cover(synth.art(1280, 720, 1), face_finder=no_faces)
    assert r.method == "center" and r.box == (280, 0, 720, 720) and r.notes


def test_tiny_image(no_faces):
    assert is_square(make_square_cover(synth.art(40, 20, 1), face_finder=no_faces))


def test_debug_overlay_and_dict(no_faces):
    img, _ = synth.music_video_with_mark()
    r = make_square_cover(img, face_finder=no_faces)
    assert draw_debug(img, r).size == (1280, 720)
    json.dumps(r.to_dict())


# ---- speed (CPU budget; the report expects 10-30 ms per image)

def test_speed_budget(face_finder):
    frames = [synth.cover_on_blur()[0], synth.letterboxed_hq()[0],
              synth.music_video_with_mark()[0], synth.place_photo(load_sample("lena.jpg"))[0]]
    make_square_cover(frames[0], face_finder=face_finder)  # warm up
    times = []
    for _ in range(3):
        for f in frames:
            t = time.perf_counter()
            make_square_cover(f, face_finder=face_finder)
            times.append((time.perf_counter() - t) * 1000)
    assert statistics.median(times) < 80, times


# ---- CLI

def test_cli_batch(tmp_path, capsys):
    src = tmp_path / "in"
    src.mkdir()
    Image.fromarray(synth.cover_on_blur()[0]).save(src / "a.jpg")
    Image.fromarray(synth.letterboxed_hq()[0]).save(src / "b.jpg")
    Image.fromarray(synth.placeholder()).save(src / "c.png")
    out = tmp_path / "out"
    code = cli_main([str(src), "-o", str(out), "--size", "300", "--no-faces", "--json", "--debug"])
    assert code == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert {Path(l["file"]).name for l in lines} == {"a.jpg", "b.jpg"}
    assert Image.open(out / "a.jpg").size == (300, 300)
    assert (out / "a_debug.jpg").is_file()


from pathlib import Path  # noqa: E402
