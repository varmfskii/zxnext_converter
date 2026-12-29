#!/usr/bin/env python3
"""Convert ZX Spectrum / TS2068 / ZX Spectrum Next screen dumps back to images.

    zxnext_decode.py picture.scr                  show the picture
    zxnext_decode.py picture.scr -o picture.png   save it (the extension picks the image format)
    zxnext_decode.py *.mlt -D pictures            save every input as pictures/<name>.png

The dump format comes from the input's extension (.scr .shc .mlt .mc .shr .nxi .sl2 .slr .rad).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

from zxnext_gfx.decode import FORMATS, DecodeError, decode_file


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Convert Spectrum / Next screen dumps to images. With no output name the picture is displayed.",
    )
    p.add_argument("inputs", metavar="INPUT", nargs="+", type=Path,
                   help="screen dump(s) (.scr .shc .mlt .mc .shr .nxi .sl2 .slr .rad)")
    p.add_argument("-o", "--output", type=Path, metavar="FILE",
                   help="image file to write; its extension selects the image format (png, bmp, gif, jpg, tiff, "
                        "webp, ...). One input only. With no -o and no -D the picture is displayed instead.")
    p.add_argument("-D", "--output-dir", type=Path, metavar="DIR",
                   help="directory for output images (created if needed): writes DIR/<input name>.png for each "
                        "input, or places -o FILE inside it")
    p.add_argument("-n", "--normalize", action="store_true",
                   help="make pixels square: SHR (512x192) and 640x256 Layer 2 have pixels twice as tall as wide, "
                        "so double their height. Other formats are unaffected.")
    p.add_argument("-f", "--format", choices=FORMATS,
                   help="override the dump format normally taken from the extension (needed only for unusual "
                        "file names)")
    return p


def _target(src: Path, args: argparse.Namespace) -> Path | None:
    """Where to write the image for `src`, or None to display it."""
    if args.output is not None:
        path = args.output_dir / args.output if args.output_dir is not None else args.output
        return path if path.suffix else path.with_suffix(".png")
    if args.output_dir is not None:
        return args.output_dir / f"{src.stem}.png"
    return None


def _save(image: Image.Image, path: Path) -> None:
    Image.init()
    fmt = Image.registered_extensions().get(path.suffix.lower())
    if fmt is None or fmt not in Image.SAVE:
        raise ValueError(f"cannot write {path.suffix!r} images; use a name like picture.png")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.output is not None and len(args.inputs) > 1:
        parser.error("-o names a single image, so it cannot be used with several inputs; use -D instead")
    failed = False
    for src in args.inputs:
        try:
            result = decode_file(src, args.format)
            image = result.normalized if args.normalize else result.image
            target = _target(src, args)
            if target is None:
                image.show(title=src.name)
            else:
                _save(image, target)
        except (DecodeError, OSError, ValueError) as exc:
            print(f"Error: {src}: {exc}", file=sys.stderr)
            failed = True
            continue
        for warning in result.warnings:
            print(f"Warning: {src}: {warning}", file=sys.stderr)
        shape = "square pixels" if args.normalize and result.non_square else "native pixels"
        detail = "; ".join(result.notes)
        where = str(target) if target is not None else "displayed"
        print(f"{src} -> {where} ({image.width}x{image.height}, {result.format}, {shape}"
              f"{'; ' + detail if detail else ''})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
