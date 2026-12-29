"""Input/output conventions of both programs: -o names a file, -D a directory; names pick the mode / image type."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import zxnext_decode

ROOT = Path(__file__).resolve().parent.parent
SIZES = {"scr": 6912, "shc": 12288, "mlt": 12288, "mc": 12288, "shr": 12288, "slr": 12288 + 512, "rad": 6144 + 32,
         "nxi": 49152 + 512}


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    h, w = 192, 256
    y, x = np.mgrid[0:h, 0:w]
    arr = np.stack([x / w, y / h, (np.sin(x / 20.0) + 1) / 2], -1)
    d = tmp_path_factory.mktemp("io")
    Image.fromarray((arr * 255).astype(np.uint8)).save(d / "a.png")
    Image.fromarray((arr[::-1] * 255).astype(np.uint8)).save(d / "b.png")
    return d


def run(prog, *args, cwd=ROOT):
    return subprocess.run([sys.executable, str(ROOT / prog), *map(str, args)], capture_output=True, text=True, cwd=cwd)


# ------------------------------------------------------------------ converter ---


@pytest.mark.parametrize("ext", list(SIZES))
def test_mode_comes_from_the_output_name(source, tmp_path, ext):
    out = tmp_path / f"picture.{ext}"
    r = run("zxnext_convert.py", source / "a.png", "-o", out, "--pal-method", "auto")
    assert r.returncode == 0, r.stderr
    assert out.stat().st_size == SIZES[ext]


def test_extension_is_case_insensitive_and_sl2_works(source, tmp_path):
    assert run("zxnext_convert.py", source / "a.png", "-o", tmp_path / "x.MLT").returncode == 0
    assert (tmp_path / "x.MLT").stat().st_size == 12288
    assert run("zxnext_convert.py", source / "a.png", "-o", tmp_path / "y.sl2", "-3").returncode == 0
    assert (tmp_path / "y.sl2").stat().st_size == 81920 + 512


def test_no_output_name_keeps_the_old_default(source, tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    (work / "a.png").write_bytes((source / "a.png").read_bytes())
    assert run("zxnext_convert.py", work / "a.png").returncode == 0
    assert (work / "a.scr").exists()                                  # scr beside the input
    assert run("zxnext_convert.py", work / "a.png", "-m", "shc").returncode == 0 and (work / "a.shc").exists()


def test_output_directory_and_relative_output(source, tmp_path):
    out = tmp_path / "made" / "here"
    assert run("zxnext_convert.py", source / "a.png", "-m", "mc", "-D", out).returncode == 0
    assert (out / "a.mc").exists()                                    # directory created, name from the input
    assert run("zxnext_convert.py", source / "a.png", "-o", "pic.mlt", "-D", out).returncode == 0
    assert (out / "pic.mlt").exists()                                 # -o is relative to -D


def test_explicit_mode_with_unrecognised_or_missing_extension(source, tmp_path):
    assert run("zxnext_convert.py", source / "a.png", "-o", tmp_path / "odd.bin", "-m", "shc").returncode == 0
    assert (tmp_path / "odd.bin").stat().st_size == 12288
    assert run("zxnext_convert.py", source / "a.png", "-o", tmp_path / "bare", "-m", "mlt").returncode == 0
    assert (tmp_path / "bare.mlt").exists()                           # the mode's extension is added


@pytest.mark.parametrize("args,needle", [
    (["-o", "x.bin"], "cannot tell the screen mode"),
    (["-o", "x"], "cannot tell the screen mode"),
    (["-o", "x.mlt", "-m", "scr"], "extension"),
])
def test_converter_name_and_mode_errors(source, tmp_path, args, needle):
    args = [str(tmp_path / a) if a.startswith("x") else a for a in args]
    r = run("zxnext_convert.py", source / "a.png", *args)
    assert r.returncode != 0 and needle in (r.stdout + r.stderr)
    assert not list(tmp_path.iterdir())


def test_several_inputs_use_dash_m_and_dash_d_not_a_file_name(source, tmp_path):
    r = run("zxnext_convert.py", source / "a.png", source / "b.png", "-o", tmp_path / "x.mlt")
    assert r.returncode != 0 and "several input files" in (r.stdout + r.stderr)
    out = tmp_path / "many"
    assert run("zxnext_convert.py", source / "a.png", source / "b.png", "-D", out, "-m", "shc").returncode == 0
    assert (out / "a.shc").exists() and (out / "b.shc").exists()
    assert run("zxnext_convert.py", source / "a.png", source / "b.png", "-D", out).returncode == 0
    assert (out / "a.scr").exists() and (out / "b.scr").exists()      # no -o name to take a mode from: scr


def test_front_end_scripts_check_the_extension(source, tmp_path):
    assert run("to_mlt.py", source / "a.png", "-o", tmp_path / "ok.mlt").returncode == 0
    assert (tmp_path / "ok.mlt").exists()
    r = run("to_mlt.py", source / "a.png", "-o", tmp_path / "bad.scr")
    assert r.returncode != 0 and "extension" in (r.stdout + r.stderr)


def test_palette_file_follows_the_output_name(source, tmp_path):
    out = tmp_path / "pic.nxi"
    assert run("zxnext_convert.py", source / "a.png", "-o", out, "--auto-pal").returncode == 0
    assert (tmp_path / "pic.pal").exists()


# -------------------------------------------------------------------- decoder ---


@pytest.fixture
def dumps(source, tmp_path):
    for name, ext in (("a", "scr"), ("b", "mlt")):
        assert run("zxnext_convert.py", source / f"{name}.png", "-o", tmp_path / f"{name}.{ext}").returncode == 0
    return tmp_path


@pytest.mark.parametrize("name,fmt", [("out.png", "PNG"), ("out.bmp", "BMP"), ("out.gif", "GIF"), ("out.jpg", "JPEG"),
                                      ("out.tiff", "TIFF"), ("out.webp", "WEBP")])
def test_image_type_is_chosen_by_the_output_name(dumps, name, fmt):
    r = run("zxnext_decode.py", dumps / "a.scr", "-o", dumps / name)
    assert r.returncode == 0, r.stderr
    with Image.open(dumps / name) as im:
        assert im.format == fmt and im.size == (256, 192)


def test_unsupported_image_type_is_an_error(dumps):
    r = run("zxnext_decode.py", dumps / "a.scr", "-o", dumps / "out.xyz")
    assert r.returncode == 1 and "cannot write" in r.stderr and not (dumps / "out.xyz").exists()


def test_output_directory_names_files_after_the_inputs(dumps):
    out = dumps / "pics" / "deep"
    r = run("zxnext_decode.py", dumps / "a.scr", dumps / "b.mlt", "-D", out)
    assert r.returncode == 0 and (out / "a.png").exists() and (out / "b.png").exists()
    r = run("zxnext_decode.py", dumps / "a.scr", "-D", out, "-o", "named.bmp")
    assert r.returncode == 0 and (out / "named.bmp").exists()


def test_output_name_without_extension_gets_png(dumps):
    assert run("zxnext_decode.py", dumps / "a.scr", "-o", dumps / "plain").returncode == 0
    assert Image.open(dumps / "plain.png").size == (256, 192)


def test_one_output_name_for_several_inputs_is_refused(dumps):
    r = run("zxnext_decode.py", dumps / "a.scr", dumps / "b.mlt", "-o", dumps / "x.png")
    assert r.returncode == 2 and "several inputs" in r.stderr and not (dumps / "x.png").exists()


def test_no_output_name_displays_instead_of_saving(dumps, monkeypatch, capsys):
    shown = []
    monkeypatch.setattr(Image.Image, "show", lambda self, title=None, **kw: shown.append((title, self.size)))
    assert zxnext_decode.main([str(dumps / "a.scr")]) == 0
    assert shown == [("a.scr", (256, 192))]
    assert "displayed" in capsys.readouterr().out
    assert not list(dumps.glob("*.png"))                                # nothing was written
    shown.clear()
    assert zxnext_decode.main([str(dumps / "a.scr"), str(dumps / "b.mlt")]) == 0
    assert [t for t, _ in shown] == ["a.scr", "b.mlt"]                  # each input is shown
    shown.clear()
    assert zxnext_decode.main([str(dumps / "a.scr"), "-o", str(dumps / "saved.png")]) == 0
    assert not shown                                                    # a name means save, not display


def test_a_bad_input_does_not_stop_the_others(dumps):
    (dumps / "junk.scr").write_bytes(bytes(10))
    out = dumps / "o"
    r = run("zxnext_decode.py", dumps / "junk.scr", dumps / "a.scr", "-D", out)
    assert r.returncode == 1 and "junk.scr" in r.stderr and (out / "a.png").exists() and not (out / "junk.png").exists()
