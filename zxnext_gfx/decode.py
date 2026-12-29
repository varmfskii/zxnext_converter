"""Decode Spectrum-family / ZX Next screen dumps (the formats in FORMAT.md) back to images.

    result = decode_file("picture.mlt")
    result.image        # native pixels
    result.normalized   # square pixels: 2:1 formats (SHR 512x192, SL2 640x256) get doubled height

The colour rules mirror zxnext_convert exactly, so a converted dump decodes back to its preview:

  * attribute modes (scr shc mlt mc): classic 16-colour palette, or the ULAplus / ULANext
    extension when one follows the screen data
  * shr: the optional hires colour byte is an attribute-style byte (default $38, black on white)
  * palette modes (nxi sl2 slr rad): the dump's own palette (8-bit: 1 byte per entry, 9-bit:
    2 bytes); without one, the Next default 8-bit palette for 8-bit indices and the classic
    16 colours for 4-bit indices.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from . import unpack
from .attrs import decode_attribute_colors
from .color import ULANEXT_TIERS, next_8bit_byte_to_rgb, next_9bit_bytes_to_rgb
from .palettes import build_classic_16_palette

RGB = tuple[int, int, int]

FORMATS = ("scr", "shc", "mlt", "mc", "shr", "nxi", "sl2-256", "sl2-320", "sl2-640", "slr", "rad")
NON_SQUARE = ("shr", "sl2-640")                 # pixels twice as tall as wide
_EXTENSIONS = {".scr": "scr", ".shc": "shc", ".mlt": "mlt", ".mc": "mc", ".shr": "shr", ".nxi": "nxi",
               ".slr": "slr", ".rad": "rad", ".sl2": "sl2"}
DEFAULT_HIRES_ATTR = 0x38


class DecodeError(ValueError):
    """The data is not a valid dump of the requested format."""


@dataclass
class DecodeResult:
    image: Image.Image                          # native pixels
    format: str
    notes: list[str] = field(default_factory=list)       # what was found (extensions, palette kind)
    warnings: list[str] = field(default_factory=list)    # things the caller should know

    @property
    def non_square(self) -> bool:
        return self.format in NON_SQUARE

    @property
    def normalized(self) -> Image.Image:
        """Square-pixel version: 2:1 formats get doubled height, others are unchanged."""
        if not self.non_square:
            return self.image
        w, h = self.image.size
        return self.image.resize((w, h * 2), Image.NEAREST)


# ------------------------------------------------------------------------- detection ---


def detect_format(name: str, size: int) -> tuple[str, list[str]]:
    """Format from the file extension (and size for .sl2); returns (format, warnings)."""
    ext = Path(name).suffix.lower()
    if ext not in _EXTENSIONS:
        raise DecodeError(f"cannot tell the format from extension {ext or '(none)'!r}; use --format "
                          f"({', '.join(FORMATS)})")
    fmt = _EXTENSIONS[ext]
    if fmt != "sl2":
        return fmt, []
    if size in (49152, 49152 + 256, 49152 + 512):
        return "sl2-256", []
    if size in (81920 + 16, 81920 + 32):
        return "sl2-640", []
    if size in (81920 + 256, 81920 + 512):
        return "sl2-320", []
    if size == 81920:
        return "sl2-320", ["81,920 bytes with no palette is both 320x256x8 and 640x256x4; assuming 320x256 "
                           "(use --format sl2-640 for the 4-bit layout)"]
    raise DecodeError(f"{size} bytes does not match any .sl2 layout")


# --------------------------------------------------------------------------- palettes ---


def _colors(raw: bytes, bits: int) -> list[RGB]:
    if bits == 9:
        return [next_9bit_bytes_to_rgb(raw[i], raw[i + 1]) for i in range(0, len(raw), 2)]
    return [next_8bit_byte_to_rgb(b) for b in raw]


def _palette(raw: bytes, full: int, what: str) -> tuple[list[RGB], str]:
    """Palette of `full` entries from 1 or 2 bytes per entry; defaults when raw is empty."""
    if not raw:
        if full == 256:
            return [next_8bit_byte_to_rgb(i) for i in range(256)], "default Next palette"
        return build_classic_16_palette(), "classic 16 colours"
    if len(raw) == full:
        return _colors(raw, 8), "8-bit palette"
    if len(raw) == full * 2:
        return _colors(raw, 9), "9-bit palette"
    raise DecodeError(f"{what}: {len(raw)} palette bytes; expected {full} or {full * 2}")


def _ulaplus_colors(raw: bytes) -> list[RGB]:
    out = []
    for b in raw:                        # GGGRRRBB -> the Next's RRRGGGBB expansion
        g3, r3, b2 = b >> 5, (b >> 2) & 7, b & 3
        out.append(next_8bit_byte_to_rgb((r3 << 5) | (g3 << 2) | b2))
    return out


@dataclass
class _Extension:
    kind: str = "none"                   # none | ulaplus | ulanext
    mask: int = 0
    ulaplus: list[RGB] = field(default_factory=lambda: [(0, 0, 0)] * 64)
    ink: list[RGB] = field(default_factory=list)
    paper: list[RGB] = field(default_factory=list)
    bits: int = 9
    label: str = ""


def _parse_ulanext(rest: bytes) -> _Extension:
    mask = rest[0]
    if mask not in ULANEXT_TIERS:
        raise DecodeError(f"unrecognised trailing data ({len(rest)} bytes; first byte ${mask:02X} is not a ULANext mask)")
    n_ink, n_pap = ULANEXT_TIERS[mask]
    body = rest[1:]
    for bits, width in ((9, 2), (8, 1)):
        need = n_ink * width + 1 if mask == 0xFF else (n_ink + n_pap) * width
        if len(body) != need:
            continue
        pos, ink, paper = 0, [], []
        for _ in range(n_ink):
            ink.append(_colors(body[pos : pos + width], bits)[0]); pos += width
        if mask == 0xFF:
            paper.append(next_8bit_byte_to_rgb(body[pos]))        # the shared paper is always 8-bit
        else:
            for _ in range(n_pap):
                paper.append(_colors(body[pos : pos + width], bits)[0]); pos += width
        return _Extension("ulanext", mask, ink=ink, paper=paper, bits=bits,
                          label=f"ULANext ${mask:02X} ({n_ink}/{n_pap}, {bits}-bit palette)")
    raise DecodeError(f"ULANext ${mask:02X} extension has {len(body)} palette bytes; "
                      f"expected {(n_ink * 2 + 1) if mask == 0xFF else (n_ink + n_pap) * 2} (9-bit) or "
                      f"{(n_ink + 1) if mask == 0xFF else n_ink + n_pap} (8-bit)")


def _parse_extension(rest: bytes) -> _Extension:
    if not rest:
        return _Extension()
    if len(rest) == 64:
        return _Extension("ulaplus", ulaplus=_ulaplus_colors(rest), label="ULAplus palette")
    return _parse_ulanext(rest)


# ---------------------------------------------------------------------------- render ---


def _attribute_lut(ext: _Extension, palette_16: list[RGB]):
    ink = np.zeros((256, 3), dtype=np.uint8)
    paper = np.zeros((256, 3), dtype=np.uint8)
    for a in range(256):
        ci, cp = decode_attribute_colors(a, ext.kind == "ulanext", ext.kind == "ulaplus", ext.mask, palette_16,
                                         ext.ulaplus, ext.ink, ext.paper)
        ink[a], paper[a] = ci, cp
    return ink, paper


def _render_attribute(bitmap: np.ndarray, attrs: np.ndarray, ext: _Extension) -> Image.Image:
    ink_lut, paper_lut = _attribute_lut(ext, build_classic_16_palette())
    per_pixel = np.repeat(attrs, 8, axis=1)                       # (192, 256)
    out = np.where(bitmap[..., None], ink_lut[per_pixel], paper_lut[per_pixel])
    return Image.fromarray(out.astype(np.uint8))


def _split(data: bytes, base: int, fmt: str) -> tuple[bytes, bytes]:
    if len(data) < base:
        raise DecodeError(f"{fmt}: {len(data)} bytes is too short; the screen data alone needs {base}")
    return data[:base], data[base:]


def _decode_attribute_mode(data: bytes, fmt: str) -> DecodeResult:
    base = 6912 if fmt == "scr" else 12288
    body, rest = _split(data, base, fmt)
    if fmt == "scr":
        bitmap, attrs = unpack.spectrum_plane(body[:6144]), unpack.cell_attributes(body[6144:])
    elif fmt == "shc":
        bitmap, attrs = unpack.spectrum_plane(body[:6144]), unpack.spectrum_plane(body[6144:])
    elif fmt == "mlt":
        bitmap, attrs = unpack.spectrum_plane(body[:6144]), unpack.linear_plane(body[6144:])
    else:                                                          # mc
        bitmap, attrs = unpack.linear_plane(body[:6144]), unpack.linear_plane(body[6144:])
    ext = _parse_extension(rest)
    image = _render_attribute(unpack.bits(bitmap), attrs, ext)
    return DecodeResult(image, fmt, notes=[ext.label or "classic 16-colour attributes"])


def _decode_shr(data: bytes) -> DecodeResult:
    body, rest = _split(data, 12288, "shr")
    notes, warnings = [], []
    hires, ext = DEFAULT_HIRES_ATTR, _Extension()
    if len(rest) == 64:                                            # ULAplus palette, no colour byte
        ext = _parse_extension(rest)
    elif rest:
        hires = rest[0]
        ext = _parse_extension(rest[1:])
        notes.append(f"hires colour byte ${hires:02X}")
    else:
        notes.append(f"no hires colour byte; using ${DEFAULT_HIRES_ATTR:02X} (black on white)")
    if ext.label:
        notes.append(ext.label)
    if ext.kind == "ulanext":
        warnings.append("SHR with a ULANext extension does not record which two palette entries are used; "
                        "the colour pair shown is a best-effort reading of the hires colour byte")
    ink_lut, paper_lut = _attribute_lut(ext, build_classic_16_palette())
    bitmap = unpack.shr_bitmap(body)
    out = np.where(bitmap[..., None], ink_lut[hires], paper_lut[hires])
    return DecodeResult(Image.fromarray(out.astype(np.uint8)), "shr", notes, warnings)


def _indexed_image(indices: np.ndarray, palette: list[RGB]) -> Image.Image:
    pal = np.array(palette + [(0, 0, 0)] * (256 - len(palette)), dtype=np.uint8)
    return Image.fromarray(pal[indices])


def _decode_palette_mode(data: bytes, fmt: str) -> DecodeResult:
    spec = {  # format: (pixel bytes, palette entries, palette position, width, height)
        "nxi": (49152, 256, "prefix", 256, 192), "sl2-256": (49152, 256, "suffix", 256, 192),
        "sl2-320": (81920, 256, "suffix", 320, 256), "slr": (12288, 256, "suffix", 128, 96),
        "sl2-640": (81920, 16, "suffix", 640, 256), "rad": (6144, 16, "suffix", 128, 96),
    }[fmt]
    pixel_bytes, entries, where, w, h = spec
    extra = len(data) - pixel_bytes
    if extra < 0 or extra not in (0, entries, entries * 2):
        raise DecodeError(f"{fmt}: {len(data)} bytes; expected {pixel_bytes} pixel bytes plus 0, {entries} or "
                          f"{entries * 2} palette bytes")
    if where == "prefix":
        raw_pal, pixels = data[:extra], data[extra:]
    else:
        pixels, raw_pal = data[:pixel_bytes], data[pixel_bytes:]
    palette, kind = _palette(raw_pal, entries, fmt)
    if fmt == "sl2-320":
        idx = unpack.sl2_320x256(pixels)
    elif fmt == "sl2-640":
        idx = unpack.sl2_640x256(pixels)
    elif fmt == "rad":
        idx = unpack.nibbles_rowpacked(pixels, w, h)
    else:
        idx = unpack.rowmajor(pixels, w, h)
    return DecodeResult(_indexed_image(idx, palette), fmt, notes=[kind])


# ---------------------------------------------------------------------------- public ---


def decode(data: bytes, fmt: str) -> DecodeResult:
    """Decode dump bytes of a known format."""
    if fmt not in FORMATS:
        raise DecodeError(f"unknown format {fmt!r}; choose from {FORMATS}")
    if fmt in ("scr", "shc", "mlt", "mc"):
        return _decode_attribute_mode(data, fmt)
    if fmt == "shr":
        return _decode_shr(data)
    return _decode_palette_mode(data, fmt)


def decode_file(path: str | Path, fmt: str | None = None) -> DecodeResult:
    """Decode a dump file; the format comes from its extension unless `fmt` is given."""
    path = Path(path)
    data = path.read_bytes()
    warnings: list[str] = []
    if fmt is None:
        fmt, warnings = detect_format(path.name, len(data))
    result = decode(data, fmt)
    result.warnings = warnings + result.warnings
    return result
