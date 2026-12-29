# ZX Spectrum / TS2068 / ZX Spectrum Next Screen Converter

Convert images into classic Spectrum, TS2068, and ZX Spectrum Next raw screen dumps using a shared `zxnext_gfx` library, a comprehensive CLI (`zxnext_convert.py`), and mode-specific front ends.

## Project Structure

* `zxnext_decode.py`: the inverse program, dump back to an image (see "Converting back" below).
* `zxnext_gfx/`: Reusable conversion library (`color.py`, `palettes.py`, `attrs.py`, `dither.py`, `pack.py`, `io.py`) plus the palette-selection modules described below (`palette_chooser.py` and the modules it dispatches to).
* `tests/`: pytest suite (chooser behaviour, plus CLI round trips decoded by independent decoders).
* `FINDINGS.md`: what was measured while building the palette selection, with caveats and open items.
* `zxnext_convert.py`: Full-featured CLI supporting all screen modes and flags (see "Output files" below).
* `to_scr.py`, `to_shc.py`, `to_shr.py`, `to_mlt.py`, `to_mc.py`: Spectrum / TS2068 / ULANext / ULAplus front ends.
* `to_nxi.py`, `to_sl2.py`, `to_slr.py`, `to_rad.py`: ZX Spectrum Next front ends.

## Output files

Both programs name their output the same way: `-o FILE` is the output file and `-D DIR` the output directory (created if needed). With both, `FILE` is taken relative to `DIR`.

```
python zxnext_convert.py photo.png -o picture.mlt          # mode comes from the .mlt extension
python zxnext_convert.py photo.png -o picture.bin -m shc   # unusual name: say the mode with -m
python zxnext_convert.py photo.png -m nxi -D out           # out/photo.nxi
python zxnext_convert.py a.png b.png c.png -m mlt -D out   # several inputs: -m and -D, no -o
```

The mode is `-m` if given, otherwise taken from the `-o` extension (`.scr .shc .shr .mlt .mc .nxi .sl2 .slr .rad`), otherwise `scr`. `-m` and the extension must agree; a name without an extension gets the mode's. `-o` names a single file, so it is refused when several inputs are given, and then the mode comes from `-m` (default `scr`). With no `-o` the output is the input name with the mode's extension, beside the input or in `-D`. The palette file (`--auto-pal`, `-P`) and the other options follow the dump's name. The `to_*.py` front ends have a fixed mode, so their `-o` extension has to match it. (The directory option used to be `-o`; it is `-D` now.)

## Supported Formats and Layout

* `scr` (`to_scr.py`): `256x192`, `8x8` attrs, `6,912` B (`6,144` bitmap + `768` attrs), `4:3` crop; interleaved bitmap + linear `24x32` attrs; optional ULANext or ULAplus extension.
* `shc` (`to_shc.py`): `256x192`, `8x1` attrs, `12,288` B (`6,144` bitmap + `6,144` attrs), `4:3` crop; interleaved bitmap + interleaved `192x32` attrs; optional ULANext or ULAplus extension.
* `shr` (`to_shr.py`): `512x192`, 2-color hi-res, `12,288` B (+ optional 1 B attr), `4:3` crop; two `6,144`-B Spectrum-interleaved pages (even 8-px columns first, odd 8-px columns second).
* `mlt` (`to_mlt.py`): `256x192`, `8x1` attrs, `12,288` B (`6,144` bitmap + `6,144` attrs), `4:3` crop; Spectrum-interleaved bitmap + linear raster attrs.
* `mc` (`to_mc.py`): `256x192`, `8x1` attrs, `12,288` B (`6,144` bitmap + `6,144` attrs), `4:3` crop; linear raster bitmap + linear raster attrs.
* `nxi` (`to_nxi.py`): `256x192`, 8-bit indexed (`256` color), `49,152` B pixels, `4:3` crop; palette prefix enabled by default (`--no-nxi-pal-prefix` to omit).
* `sl2` (`to_sl2.py`, `-2`): `256x192`, 8-bit indexed (`256` color), `49,152` B pixels, `4:3` crop; linear raster pixels; palette appended by default (`--no-pal-append` to omit).
* `sl2` (`to_sl2.py`, `-3`): `320x256`, 8-bit indexed (`256` color), `81,920` B pixels, `5:4` crop; column-major `x * 256 + y`; palette appended by default (`--no-pal-append` to omit).
* `sl2` (`to_sl2.py`, `-6`): `640x256`, 4-bit nibble (`16` color), `81,920` B pixels, `5:4` crop; `(x // 2) * 256 + y` with `(nibble(x, y) << 4) | nibble(x + 1, y)`; palette appended by default (`--no-pal-append` to omit); preview scaled `2x` vertically (`640x512`).
* `slr` (`to_slr.py`): `128x96`, 8-bit indexed (`256` color), `12,288` B pixels, `4:3` crop; linear row-major pixels; palette appended by default (`--no-pal-append` to omit).
* `rad` (`to_rad.py`): `128x96`, 4-bit nibble (`16` color), `6,144` B pixels, `4:3` crop; linear row-packed nibbles; palette appended by default (`--no-pal-append` to omit).
## Palette selection

Auto palettes for the indexed and nibble modes (`nxi`, `sl2`, `slr`, `rad`), and ULANext ink/paper banks for the 256x192 attribute modes with `-u`, can be chosen with `--pal-method`:

* `legacy` (default): the original median-cut / frequency builders.
* `kmeans`: weighted k-means in OKLab on the Next colour grid (closest-colour fidelity).
* `cube`: robust RGB-box corners as fixed anchors plus k-means for the remaining colours (suited to error diffusion).
* `auto`: `kmeans` for `none`/`bayer`, `cube` for `floyd-steinberg`/`atkinson`.

The new methods draw colours from the 9-bit grid, or the 8-bit grid with `-8`, so an 8-bit file reproduces the preview exactly. `-n` is limited to 2-256 for these modes. Palettes shorter than 256 entries are padded to the full 256-entry palette the 8-bit-index formats require.

For ULANext banks (`scr`, `shc`, `mlt`, `mc` with `-u`), `--pal-method` takes `legacy`, `auto` (`pair`, or `paper` for tier `$FF`), `pair` (cell-pair fit), `pixel`, `independent`, or `paper` (tier `$FF` only). Bank selection also uses the chooser's matched per-cell attributes. New bank methods need a 256x192 mode; SHR with `-u` uses `legacy`.

The same logic is available programmatically through one entry point, including ULANext ink/paper banks:

```python
from zxnext_gfx.palette_chooser import PaletteOptions, choose_palette

r = choose_palette(img, PaletteOptions(size=16, dither="floyd-steinberg"))          # r.palette
r = choose_palette(img, PaletteOptions(ulanext_mask=0x0F, mode="mlt"))              # r.ink_bank, r.paper_bank, r.attributes
r = choose_palette(img, PaletteOptions(ulanext_mask=0xFF, bits=8, method="pixel"))  # force a technique
```

`method="auto"` resolves from `PaletteOptions.resolve_method()`; any technique can be forced. Bank requests also return per-cell attributes (`assign=True`, the default) chosen with the same cost the banks were fitted for; use them instead of the repo's own attribute chooser. Both the simple-palette and ULANext bank selection are wired into `zxnext_convert.py` through `--pal-method`.

The new methods need `numpy` (`pip install -r requirements.txt`); `legacy` does not. Run the tests with `pip install -r requirements-dev.txt && python -m pytest`.

The `auto` rules are provisional, based on benchmarks with synthetic images; see `FINDINGS.md`.

## Dithering

`-d` accepts the original four algorithms (`bayer`, `floyd-steinberg`, `atkinson`, `none`) plus a newer set, implemented in `zxnext_gfx/dithering.py`:

* two-color (threshold style): `bayer2`, `bayer4`, `bayer8`, `bayer16`, `halftone4` (clustered dot), `bluenoise` (void-and-cluster), `noise` (white noise)
* multicolor (error diffusion): `jarvis`, `stucki`, `burkes`, `sierra`, `sierra2`, `sierra-lite`, `riemersma` (Hilbert curve), and `floyd-steinberg` / `atkinson`

Aliases such as `fs`, `jjn`, `blue` also work. `--dither-engine auto` (default) keeps the original four on the original engine and sends every other name to the new one; `--dither-engine new` forces the new engine for everything (so `-d bayer` becomes the new 8x8 Bayer). The new engine mixes colours in linear light (`--dither-gamma` switches to gamma-encoded sRGB, as the original engine does) and has `--dither-strength`. `-c` is in 0-255 units; the new engine uses its own default clamp unless `-c` is changed.

Every algorithm is classed as *two-color* or *multicolor* (`zxnext_gfx/dither_names.py`). The class drives palette selection (`--pal-method auto`: k-means for two-color and no dither, cube anchors for multicolor), so a new algorithm only needs to be put in the right class. In attribute modes (scr, shc, mlt, mc, ULANext, ULAplus, SHR) every algorithm chooses between a cell's ink and paper; in palette modes the two-color algorithms plan the best pair of nearby palette colours and a mixing ratio per pixel and let the threshold pick, while the multicolor ones snap to the nearest colour and diffuse the error.

## Converting back to an image

`zxnext_decode.py` turns dumps back into images. The output name decides what happens:

```
python zxnext_decode.py picture.mlt                  # no name: the picture is displayed
python zxnext_decode.py picture.mlt -o picture.png   # saved; the extension picks the image type (png, bmp, gif, jpg, tiff, webp, ...)
python zxnext_decode.py picture.shr -o out.png -n    # square pixels
python zxnext_decode.py *.scr -D pictures            # pictures/<name>.png for every input
```

Several inputs are fine with `-D` or when displaying, but not with `-o` (one name, many pictures). `-D` names files after their inputs, as PNG; with `-o` too, the name is taken relative to the directory. A bad input is reported and the others are still processed (exit status 1).

The format is taken from the extension (`.scr .shc .mlt .mc .shr .nxi .sl2 .slr .rad`), and the colours follow the converter's own rules, so a dump written by `zxnext_convert.py` decodes to its preview. ULAplus and ULANext extensions are read when present.

* `-n` / `--normalize`: SHR (512x192) and 640x256 Layer 2 have pixels twice as tall as wide; this doubles their height so the picture has square pixels. Every other format is unchanged (the low-resolution formats keep their native 128x96).
* `-f` / `--format`: only needed for unusual file names, or for a `.sl2` of exactly 81,920 bytes with no palette, which is both 320x256x8 and 640x256x4 (320x256 is assumed, with a warning).

Without a palette in the file, 8-bit index formats use the Next default palette and 4-bit formats the classic 16 colours; SHR without a colour byte is black on white. SHR with a ULANext extension does not record which two palette entries are used, so that one is a best-effort reading and prints a warning. ULAplus stores 3-3-2 colours, so blue can differ by one step from the converter's 9-bit preview.
