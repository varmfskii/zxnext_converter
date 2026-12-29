"""The inverse program: dumps written by the converter must decode back to the converter's previews."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageChops

from zxnext_gfx.decode import DecodeError, decode, decode_file, detect_format
from zxnext_gfx.palettes import build_ulanext_extension

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    h, w = 192, 256
    y, x = np.mgrid[0:h, 0:w]
    rng = np.random.default_rng(3)
    im = np.stack([x / w, y / h, (np.sin(x / 20.0 + y / 30.0) + 1) / 2], -1)
    im[30:100, 20:110] = (0.9, 0.2, 0.15)
    im = np.clip(im + rng.normal(0, 0.03, im.shape), 0, 1)
    path = tmp_path_factory.mktemp("dec") / "img.png"
    Image.fromarray((im * 255).astype(np.uint8)).save(path)
    return path


def convert(source, tmp_path, *args):
    preview = tmp_path / "preview.png"
    r = subprocess.run([sys.executable, str(ROOT / "zxnext_convert.py"), *args, "-D", str(tmp_path), "-i", str(preview), str(source)],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    return Image.open(preview).convert("RGB")


def same(a, b):
    return a.size == b.size and ImageChops.difference(a, b).getbbox() is None


def run_decode(*args):
    return subprocess.run([sys.executable, str(ROOT / "zxnext_decode.py"), *map(str, args)], capture_output=True, text=True, cwd=ROOT)


# ------------------------------------------------------------------- round trips ---


@pytest.mark.parametrize("mode", ["scr", "shc", "mlt", "mc"])
def test_classic_attribute_modes(source, tmp_path, mode):
    preview = convert(source, tmp_path, "-m", mode, "-d", "b")
    assert same(decode_file(tmp_path / f"img.{mode}").image, preview)


@pytest.mark.parametrize("mode,extra", [("scr", ["-u"]), ("mlt", ["-u", "-k", "256"]), ("mc", ["-u", "-k", "2"])])
def test_ulanext_extension(source, tmp_path, mode, extra):
    preview = convert(source, tmp_path, "-m", mode, "-d", "b", *extra)
    r = decode_file(tmp_path / f"img.{mode}")
    assert same(r.image, preview) and "ULANext" in r.notes[0]


@pytest.mark.parametrize("mode,method", [("scr", "pair"), ("mlt", "pixel")])
def test_ulanext_new_bank_methods(source, tmp_path, mode, method):
    preview = convert(source, tmp_path, "-m", mode, "-d", "b", "-u", "--pal-method", method)
    r = decode_file(tmp_path / f"img.{mode}")
    assert same(r.image, preview) and "ULANext" in r.notes[0]


@pytest.mark.parametrize("mode", ["scr", "mlt"])
def test_ulaplus_extension(source, tmp_path, mode):
    """ULAplus stores 3-3-2 colours, so blue may differ by one 2-bit step; red, green and the bit pattern may not."""
    preview = np.asarray(convert(source, tmp_path, "-m", mode, "-d", "b", "-U")).astype(int)
    r = decode_file(tmp_path / f"img.{mode}")
    got = np.asarray(r.image).astype(int)
    assert "ULAplus" in r.notes[0]
    assert np.array_equal(got[..., :2], preview[..., :2]) and np.abs(got[..., 2] - preview[..., 2]).max() <= 74


@pytest.mark.parametrize("args,mode", [(["-m", "nxi", "-n", "16", "--pal-method", "auto"], "nxi"),
                                       (["-m", "nxi", "-n", "256", "-8", "--pal-method", "auto"], "nxi"),
                                       (["-m", "slr", "--pal-method", "auto"], "slr"), (["-m", "rad"], "rad"),
                                       (["-m", "sl2"], "sl2"), (["-m", "sl2", "-3"], "sl2")])
def test_palette_modes(source, tmp_path, args, mode):
    preview = convert(source, tmp_path, *args, "-d", "b")
    assert same(decode_file(tmp_path / f"img.{mode}").image, preview)


def test_layer2_640_is_non_square_and_normalises_to_the_preview(source, tmp_path):
    preview = convert(source, tmp_path, "-m", "sl2", "-6", "-d", "b")          # the converter's preview is already 2x tall
    r = decode_file(tmp_path / "img.sl2")
    assert r.format == "sl2-640" and r.image.size == (640, 256) and r.non_square
    assert same(r.normalized, preview)


def test_shr_with_hires_colour_byte(source, tmp_path):
    preview = convert(source, tmp_path, "-m", "shr", "-d", "b", "--hires-attr")
    r = decode_file(tmp_path / "img.shr")
    assert r.image.size == (512, 192) and r.normalized.size == (512, 384)
    assert same(r.image, preview.resize((512, 192), Image.NEAREST))           # the preview doubles each pixel vertically


def test_shr_without_colour_byte_defaults_to_black_on_white(source, tmp_path):
    preview = convert(source, tmp_path, "-m", "shr", "-d", "b")
    r = decode_file(tmp_path / "img.shr")
    assert {tuple(c) for c in np.unique(np.asarray(r.image).reshape(-1, 3), axis=0)} <= {(0, 0, 0), (215, 215, 215)}
    assert "no hires colour byte" in r.notes[0]
    assert same(r.image, preview.resize((512, 192), Image.NEAREST))           # not reversed: the dump uses black on white


def test_shr_ulanext_warns_it_is_best_effort():
    banks = [(i * 16, 0, 255 - i * 16) for i in range(16)]
    data = bytes(12288) + bytes([0x38]) + build_ulanext_extension(0x0F, banks, banks, 9)
    r = decode(data, "shr")
    assert any("best-effort" in w for w in r.warnings)


def test_pal_method_rejects_wrong_palette_kind(source, tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "zxnext_convert.py"), "-m", "nxi", "--pal-method", "pair",
                        "-D", str(tmp_path), str(source)], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode != 0 and "not available" in (r.stdout + r.stderr)
    r = subprocess.run([sys.executable, str(ROOT / "zxnext_convert.py"), "-m", "scr", "-u", "--pal-method", "kmeans",
                        "-D", str(tmp_path), str(source)], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode != 0 and "indexed/nibble" in (r.stdout + r.stderr)

# ---------------------------------------------------------------------- detection ---


@pytest.mark.parametrize("name,size,fmt", [
    ("a.scr", 6912, "scr"), ("a.SHC", 12288, "shc"), ("a.mlt", 12288, "mlt"), ("a.mc", 12288, "mc"), ("a.shr", 12288, "shr"),
    ("a.nxi", 49664, "nxi"), ("a.slr", 12800, "slr"), ("a.rad", 6176, "rad"),
    ("a.sl2", 49152, "sl2-256"), ("a.sl2", 49152 + 512, "sl2-256"), ("a.sl2", 81920 + 512, "sl2-320"),
    ("a.sl2", 81920 + 32, "sl2-640"), ("a.sl2", 81920 + 16, "sl2-640"),
])
def test_detect_format(name, size, fmt):
    assert detect_format(name, size)[0] == fmt


def test_ambiguous_sl2_is_flagged():
    fmt, warnings = detect_format("a.sl2", 81920)
    assert fmt == "sl2-320" and warnings and "sl2-640" in warnings[0]


@pytest.mark.parametrize("name,size", [("a.bin", 6912), ("a", 6912), ("a.sl2", 1234)])
def test_undetectable_formats_are_errors(name, size):
    with pytest.raises(DecodeError):
        detect_format(name, size)


@pytest.mark.parametrize("fmt,size", [("scr", 6000), ("scr", 6912 + 5), ("mlt", 12000), ("nxi", 49152 + 100),
                                      ("slr", 12288 + 10), ("rad", 6144 + 17), ("sl2-640", 81920 + 256),
                                      ("sl2-320", 81920 + 16), ("shr", 12288 + 70)])
def test_wrong_sizes_are_errors(fmt, size):
    with pytest.raises(DecodeError):
        decode(bytes(size), fmt)


def test_format_override_and_same_bytes_decode_differently(source, tmp_path):
    convert(source, tmp_path, "-m", "mlt", "-d", "b")
    data = (tmp_path / "img.mlt").read_bytes()
    odd = tmp_path / "picture.bin"
    odd.write_bytes(data)
    assert same(decode_file(odd, "mlt").image, decode_file(tmp_path / "img.mlt").image)
    assert not same(decode_file(odd, "mc").image, decode_file(odd, "mlt").image)       # same size, different layout


# ---------------------------------------------------------------------------- cli ---


def test_cli_output_file_and_normalize(source, tmp_path):
    convert(source, tmp_path, "-m", "scr", "-d", "b")
    assert run_decode(tmp_path / "img.scr", "-o", tmp_path / "scr.png").returncode == 0
    assert Image.open(tmp_path / "scr.png").size == (256, 192)
    convert(source, tmp_path, "-m", "sl2", "-6", "-d", "b")
    run_decode(tmp_path / "img.sl2", "-o", tmp_path / "native.png")
    run_decode(tmp_path / "img.sl2", "-o", tmp_path / "square.png", "--normalize")
    assert Image.open(tmp_path / "native.png").size == (640, 256) and Image.open(tmp_path / "square.png").size == (640, 512)
    run_decode(tmp_path / "img.scr", "-o", tmp_path / "scr_n.png", "-n")
    assert Image.open(tmp_path / "scr_n.png").size == (256, 192)               # square formats are untouched


def test_cli_errors_and_warnings(tmp_path):
    bad = tmp_path / "bad.scr"
    bad.write_bytes(bytes(100))
    r = run_decode(bad, "-o", tmp_path / "bad.png")
    assert r.returncode == 1 and "Error" in r.stderr and not (tmp_path / "bad.png").exists()
    amb = tmp_path / "amb.sl2"
    amb.write_bytes(bytes(81920))
    r = run_decode(amb, "-o", tmp_path / "amb.png")
    assert r.returncode == 0 and "Warning" in r.stderr and Image.open(tmp_path / "amb.png").size == (320, 256)
    r = run_decode(amb, "-f", "sl2-640", "-o", tmp_path / "amb.png")
    assert r.returncode == 0 and Image.open(tmp_path / "amb.png").size == (640, 256) and "Warning" not in r.stderr
    assert run_decode(tmp_path / "missing.scr", "-o", tmp_path / "x.png").returncode == 1
