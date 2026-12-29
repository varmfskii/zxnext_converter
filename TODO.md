# TODO

Items deferred for later, if at all.

## GUI follow-ups

* Live preview: refresh the viewport automatically when options change.
* Crop/placement guide overlay in the viewport.
* Presets: save and load conversion settings.
* Check the GUI Scaling tab visually (pixel-aspect checkbox and controls).

## Conversion and palette work

* Thin bright features can lose colour in ULANext banks (area-weighted fitting).
  Try multi-start with a worst-case-aware selection.
* Test ULAplus palettes, 4/64 and 64/4 ULANext tiers, real photographs, 8-bit
  grids outside tier $FF, and human viewing.
* Re-check the new dither engine's two-color/multicolor palette rule (k-means vs
  cube anchors) and tune error-diffusion speckle.
* SHR colour solver searches free paper/ink/bright pairs; the hardware selects
  from a fixed set by a 3-bit value. `-u` appends a ULANext block FORMAT.md does
  not define for SHR.
* New ULANext bank methods need a 256x192 image; SHR with `-u` still uses legacy
  bank selection.

## Known converter and decoder limits

* 8-bit `.pal` detection: a 256-byte file is read as 128 nine-bit entries.
* `-P` and `-s` use `nargs="?"` and swallow the input file when placed before it.
* `--help` calls `mc` "cell-interleaved"; the code and FORMAT.md say linear raster.
* With `--pal-method legacy`, `-8` encodes a palette dithered against its 9-bit
  version.
* The original dither engine runs in gamma space; the new engine mixes in linear
  light.
* `io.py` shadows the stdlib module name.
* Pure-Python solvers are slow in the heaviest paths (`shr -u` about 26 s).
* SHR with ULANext does not record its two colours; decoding is best-effort and
  warns.
