"""Image loading, aspect-ratio cropping, scaling, and file output helpers."""

from pathlib import Path
from PIL import Image, ImageOps

from .color import RGB
from .palettes import encode_palette_bytes


def load_image(image_path: str | Path, mode: str = "RGB") -> Image.Image:
    """Read an image from disk using PIL and normalize orientation and color mode."""
    path = Path(image_path)
    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {path}")

    with Image.open(path) as img:
        oriented = ImageOps.exif_transpose(img)
        return oriented.convert(mode)


def crop_to_aspect_ratio(
    image: Image.Image,
    target_width: int = 4,
    target_height: int = 3,
) -> Image.Image:
    """Center-crop an image to the target aspect ratio (e.g. 4:3 or 5:4)."""
    width, height = image.size
    current_ratio = width / height
    target_ratio = target_width / target_height

    if abs(current_ratio - target_ratio) < 1e-6:
        return image.copy()

    if current_ratio > target_ratio:
        new_width = round(height * target_ratio)
        left = (width - new_width) // 2
        right = left + new_width
        box = (left, 0, right, height)
    else:
        new_height = round(width / target_ratio)
        top = (height - new_height) // 2
        bottom = top + new_height
        box = (0, top, width, bottom)

    return image.crop(box)


def resize_image(
    image: Image.Image,
    width: int = 256,
    height: int = 192,
    resample: Image.Resampling = Image.Resampling.LANCZOS,
) -> Image.Image:
    """Resize an image to exact (width, height) dimensions."""
    return image.resize((width, height), resample=resample)


SCALING_MODES = ("none", "fit-width", "fit-height", "full-fit", "compromise", "fit-min", "fit-max")

RESAMPLING_MODES = ("nearest", "bilinear", "bicubic")

_RESAMPLE_FILTERS = {
    "nearest": Image.Resampling.NEAREST,
    "bilinear": Image.Resampling.BILINEAR,
    "bicubic": Image.Resampling.BICUBIC,
}

PLACEMENTS = ("center", "nw", "north", "ne", "east", "se", "south", "sw", "west")

_PLACEMENT_ANCHORS = {
    "nw": (0.0, 0.0),
    "north": (0.5, 0.0),
    "ne": (1.0, 0.0),
    "west": (0.0, 0.5),
    "center": (0.5, 0.5),
    "east": (1.0, 0.5),
    "sw": (0.0, 1.0),
    "south": (0.5, 1.0),
    "se": (1.0, 1.0),
}


def fit_image_to_target(
    image: Image.Image,
    width: int,
    height: int,
    scaling: str = "fit-max",
    resample: str | Image.Resampling = "bicubic",
    placement: str = "center",
    pixel_aspect: tuple[float, float] = (1.0, 1.0),
    background: RGB = (0, 0, 0),
) -> Image.Image:
    """Fit an image into a width x height canvas using a named scaling mode.

    full-fit stretches to the canvas and ignores placement; every other mode
    keeps the aspect ratio.  none skips resampling, keeps the original pixels
    and ignores pixel_aspect.  placement (center, nw, north, ne, east, se,
    south, sw, west) sets where the image sits on the canvas when it is cropped
    or padded.  pixel_aspect is the display width/height multiplier of one
    screen pixel (e.g. (1, 2) for SHR and SL2 640x256, whose pixels are twice
    as tall as wide) so non-square pixels keep the image proportions.
    """
    if scaling not in SCALING_MODES:
        raise ValueError(f"Unknown scaling mode '{scaling}' (choose from {', '.join(SCALING_MODES)})")
    if placement not in PLACEMENTS:
        raise ValueError(f"Unknown placement '{placement}' (choose from {', '.join(PLACEMENTS)})")
    if isinstance(resample, str):
        if resample not in RESAMPLING_MODES:
            raise ValueError(f"Unknown resample mode '{resample}' (choose from {', '.join(RESAMPLING_MODES)})")
        resample_filter = _RESAMPLE_FILTERS[resample]
    else:
        resample_filter = resample

    iw, ih = image.size
    ax, ay = pixel_aspect
    if scaling == "none":
        scaled = image
        new_w, new_h = iw, ih
    elif scaling == "full-fit":
        scaled = image.resize((width, height), resample=resample_filter)
        new_w, new_h = width, height
    else:
        scale_w = (width * ax) / iw
        scale_h = (height * ay) / ih
        if scaling == "fit-width":
            factor = scale_w
        elif scaling == "fit-height":
            factor = scale_h
        elif scaling == "fit-min":
            factor = min(scale_w, scale_h)
        elif scaling == "fit-max":
            factor = max(scale_w, scale_h)
        else:  # compromise
            factor = (scale_w + scale_h) / 2
        new_w = max(1, round(iw * factor / ax))
        new_h = max(1, round(ih * factor / ay))
        scaled = image if (new_w, new_h) == (iw, ih) else image.resize((new_w, new_h), resample=resample_filter)

    canvas = Image.new("RGB", (width, height), background)
    if scaling == "full-fit":
        x = y = 0
    else:
        fx, fy = _PLACEMENT_ANCHORS[placement]
        x = round((width - new_w) * fx)
        y = round((height - new_h) * fy)
    canvas.paste(scaled, (x, y))
    return canvas


def scale_image_for_display(image: Image.Image, scale: int) -> Image.Image:
    """Scale a preview image by an integer factor (>= 1) using nearest-neighbor pixels."""
    if scale < 1:
        raise ValueError(f"Display scale factor must be >= 1, got {scale}")
    if scale == 1:
        return image
    w, h = image.size
    return image.resize((w * scale, h * scale), resample=Image.Resampling.NEAREST)


def save_screen_dump(data: bytes, output_path: str | Path, expected_min_size: int) -> Path:
    """Write a raw screen memory dump plus any prefix/extension bytes."""
    if len(data) < expected_min_size:
        raise ValueError(f"Expected at least {expected_min_size} bytes, got {len(data)}")
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def save_next_pal_file(
    palette: list[RGB],
    output_path: str | Path,
    pal_bits: int = 9,
) -> Path:
    """Save palette (up to 257 colors) as a Next .pal file (1 or 2 bytes/entry)."""
    raw = encode_palette_bytes(palette, pal_bits=pal_bits)
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path


def save_preview_image(image: Image.Image, output_path: str | Path) -> Path:
    """Save the converted preview image in a PIL-supported format inferred from extension."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path
