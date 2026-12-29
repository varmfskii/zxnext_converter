"""Scaling modes, resampling, placement and pixel aspect in fit_image_to_target and the CLI."""

import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from zxnext_convert import pixel_aspect_for_mode
from zxnext_gfx import PLACEMENTS, RESAMPLING_MODES, SCALING_MODES, fit_image_to_target

ROOT = Path(__file__).resolve().parent.parent
RED = (255, 0, 0)


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "zxnext_convert.py"), *map(str, args)],
                          capture_output=True, text=True, cwd=ROOT)


@pytest.mark.parametrize("scaling,expected", [
    ("none", (28, 46, 228, 146)),
    ("fit-width", (0, 32, 256, 160)),
    ("fit-height", (0, 0, 256, 192)),
    ("full-fit", (0, 0, 256, 192)),
    ("compromise", (0, 16, 256, 176)),
    ("fit-min", (0, 32, 256, 160)),
    ("fit-max", (0, 0, 256, 192)),
])
def test_size_modes_scale_200x100_into_256x192(scaling, expected):
    out = fit_image_to_target(Image.new("RGB", (200, 100), RED), 256, 192, scaling=scaling)
    assert out.size == (256, 192)
    assert out.getbbox() == expected


def test_fit_width_and_fit_min_keep_aspect_ratio_of_tall_image():
    tall = Image.new("RGB", (100, 200), RED)
    fit_width = fit_image_to_target(tall, 256, 192, scaling="fit-width")
    assert fit_width.getbbox() == (0, 0, 256, 192)  # 256x512, cropped
    fit_min = fit_image_to_target(tall, 256, 192, scaling="fit-min")
    assert fit_min.getbbox() == (80, 0, 176, 192)   # 96x192, padded left and right
    fit_max = fit_image_to_target(tall, 256, 192, scaling="fit-max")
    assert fit_max.getbbox() == (0, 0, 256, 192)


def test_placement_moves_non_full_fit_modes_and_full_fit_ignores_it():
    img = Image.new("RGB", (200, 100), RED)
    for scaling in ("none", "fit-width", "fit-min", "compromise"):
        center = fit_image_to_target(img, 256, 192, scaling=scaling, placement="center")
        nw = fit_image_to_target(img, 256, 192, scaling=scaling, placement="nw")
        assert center.tobytes() != nw.tobytes()
    base = fit_image_to_target(img, 256, 192, scaling="full-fit", placement="center")
    for placement in PLACEMENTS:
        out = fit_image_to_target(img, 256, 192, scaling="full-fit", placement=placement)
        assert out.getbbox() == (0, 0, 256, 192)
        assert out.tobytes() == base.tobytes()


@pytest.mark.parametrize("placement,expected", [
    ("nw", (0, 0, 200, 100)),
    ("north", (28, 0, 228, 100)),
    ("ne", (56, 0, 256, 100)),
    ("west", (0, 46, 200, 146)),
    ("center", (28, 46, 228, 146)),
    ("east", (56, 46, 256, 146)),
    ("sw", (0, 92, 200, 192)),
    ("south", (28, 92, 228, 192)),
    ("se", (56, 92, 256, 192)),
])
def test_placements_at_none(placement, expected):
    out = fit_image_to_target(Image.new("RGB", (200, 100), RED), 256, 192,
                              scaling="none", placement=placement)
    assert out.getbbox() == expected


def test_none_does_not_resample():
    img = Image.new("RGB", (200, 100), RED)
    outputs = [fit_image_to_target(img, 256, 192, scaling="none", resample=r) for r in RESAMPLING_MODES]
    assert all(o.tobytes() == outputs[0].tobytes() for o in outputs)
    assert fit_image_to_target(img, 640, 256, scaling="none", pixel_aspect=(1.0, 2.0)).getbbox() == (220, 78, 420, 178)


def test_resample_modes():
    img = Image.new("RGB", (2, 2))
    img.putdata([(255, 0, 0), (0, 0, 255), (0, 0, 255), (255, 0, 0)])
    nearest = fit_image_to_target(img, 8, 8, scaling="full-fit", resample="nearest")
    assert {c for _, c in nearest.getcolors(64)} == {(255, 0, 0), (0, 0, 255)}
    for r in ("bilinear", "bicubic"):
        out = fit_image_to_target(img, 8, 8, scaling="full-fit", resample=r)
        assert out.size == (8, 8)
        assert len(out.getcolors(64)) > 2  # blended edge colours


@pytest.mark.parametrize("mode,aspect,target,expected", [
    ("shr", (1.0, 2.0), (512, 192), (0, 0, 512, 192)),
    ("sl2-640", (1.0, 2.0), (640, 256), (0, 8, 640, 248)),
])
def test_non_square_pixels_keep_image_proportions(mode, aspect, target, expected):
    img = Image.new("RGB", (160, 120), RED)  # 4:3
    out = fit_image_to_target(img, *target, scaling="fit-min", pixel_aspect=aspect)
    assert out.getbbox() == expected, mode


def test_shr_and_sl2_640_share_the_same_tall_pixel_aspect():
    assert pixel_aspect_for_mode("shr", "256x192") == (1.0, 2.0)
    assert pixel_aspect_for_mode("sl2", "640x256") == (1.0, 2.0)
    assert pixel_aspect_for_mode("sl2", "320x256") == (1.0, 1.0)
    assert pixel_aspect_for_mode("scr", "256x192") == (1.0, 1.0)


def test_invalid_names_raise():
    img = Image.new("RGB", (10, 10))
    with pytest.raises(ValueError):
        fit_image_to_target(img, 10, 10, scaling="bogus")
    with pytest.raises(ValueError):
        fit_image_to_target(img, 10, 10, resample="bogus")
    with pytest.raises(ValueError):
        fit_image_to_target(img, 10, 10, placement="bogus")


def test_cli_scaling_options(tmp_path):
    src = tmp_path / "in.png"
    Image.new("RGB", (200, 100), RED).save(src)
    out = tmp_path / "out.scr"
    r = run(src, "-o", out, "--scaling", "none", "--resample", "nearest", "--placement", "se")
    assert r.returncode == 0, r.stderr
    assert out.stat().st_size == 6912
    split = tmp_path / "split.png"
    img = Image.new("RGB", (200, 100), (0, 0, 0))
    img.paste((255, 255, 255), (0, 0, 10, 100))
    img.paste((255, 255, 255), (190, 0, 200, 100))
    img.save(split)
    fixed = tmp_path / "fixed.shr"
    square = tmp_path / "square.shr"
    assert run(split, "-o", fixed, "-m", "shr").returncode == 0
    assert run(split, "-o", square, "-m", "shr", "--no-fix-pixel-aspect").returncode == 0
    assert fixed.stat().st_size == square.stat().st_size == 12288
    assert fixed.read_bytes() != square.read_bytes()
    r = run(src, "-o", tmp_path / "bad.scr", "--scaling", "bogus")
    assert r.returncode != 0
    r = run(src, "-o", tmp_path / "bad.scr", "--resample", "bogus")
    assert r.returncode != 0
    r = run(src, "-o", tmp_path / "bad.scr", "--placement", "bogus")
    assert r.returncode != 0
