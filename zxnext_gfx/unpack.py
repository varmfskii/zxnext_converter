"""Inverse of pack.py: turn dump bytes back into pixel planes (numpy)."""

from __future__ import annotations

import numpy as np

_Y = np.arange(192)[:, None]
_BX = np.arange(32)[None, :]
# Spectrum / TS2068 / Next interleaved video offsets, (192, 32)
SPECTRUM_OFFSETS = ((_Y & 0xC0) << 5) | ((_Y & 0x07) << 8) | ((_Y & 0x38) << 2) | _BX


def _bytes(data: bytes, expected: int, what: str) -> np.ndarray:
    if len(data) != expected:
        raise ValueError(f"{what}: expected {expected} bytes, got {len(data)}")
    return np.frombuffer(data, dtype=np.uint8)


def spectrum_plane(data: bytes) -> np.ndarray:
    """6,144 bytes in Spectrum order -> (192, 32) bytes in screen order."""
    return _bytes(data, 6144, "Spectrum-order plane")[SPECTRUM_OFFSETS]


def linear_plane(data: bytes) -> np.ndarray:
    """6,144 bytes in left-to-right, top-to-bottom order -> (192, 32)."""
    return _bytes(data, 6144, "linear plane").reshape(192, 32)


def cell_attributes(data: bytes) -> np.ndarray:
    """768 attribute bytes (24 x 32 cells) -> (192, 32), repeated down each 8-scanline cell."""
    return np.repeat(_bytes(data, 768, "attribute block").reshape(24, 32), 8, axis=0)


def bits(plane: np.ndarray) -> np.ndarray:
    """(H, C) bytes -> (H, C * 8) bool, most significant bit leftmost."""
    return np.unpackbits(plane, axis=1).astype(bool)


def shr_bitmap(data: bytes) -> np.ndarray:
    """12,288 SHR bytes (two interleaved pages) -> (192, 512) bool."""
    raw = _bytes(data, 12288, "SHR bitmap")
    cols = np.empty((192, 64), dtype=np.uint8)
    cols[:, 0::2] = spectrum_plane(raw[:6144].tobytes())
    cols[:, 1::2] = spectrum_plane(raw[6144:].tobytes())
    return bits(cols)


def rowmajor(data: bytes, width: int, height: int) -> np.ndarray:
    """width*height index bytes, left to right, top to bottom -> (height, width)."""
    return _bytes(data, width * height, "row-major indices").reshape(height, width)


def sl2_320x256(data: bytes) -> np.ndarray:
    """81,920 bytes stored column by column -> (256, 320) indices."""
    return _bytes(data, 81920, "SL2 320x256").reshape(320, 256).T


def sl2_640x256(data: bytes) -> np.ndarray:
    """81,920 bytes of column-ordered nibble pairs -> (256, 640) 4-bit indices."""
    cols = _bytes(data, 81920, "SL2 640x256").reshape(320, 256)
    out = np.empty((256, 640), dtype=np.uint8)
    out[:, 0::2] = (cols >> 4).T
    out[:, 1::2] = (cols & 0x0F).T
    return out


def nibbles_rowpacked(data: bytes, width: int, height: int) -> np.ndarray:
    """Two 4-bit pixels per byte, high nibble leftmost -> (height, width)."""
    packed = _bytes(data, width // 2 * height, "nibble-packed pixels").reshape(height, width // 2)
    out = np.empty((height, width), dtype=np.uint8)
    out[:, 0::2] = packed >> 4
    out[:, 1::2] = packed & 0x0F
    return out
