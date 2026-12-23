from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from comfyui_column_atlas.media.sanitize import strip_metadata

MEDIA_VERSION = "2"


class MediaError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass
class RenderedDerivative:
    path: str  # public relative path, e.g. media/preview/xxx.webp
    width: int
    height: int


def derivative_cache_key(
    original_sha256: str,
    max_width: int,
    webp_quality: int,
) -> dict[str, object]:
    return {
        "original_sha256": original_sha256,
        "max_width": max_width,
        "webp_quality": webp_quality,
        "media_version": MEDIA_VERSION,
    }


def _target_size(width: int, height: int, max_width: int) -> tuple[int, int]:
    if width <= max_width:
        return width, height
    ratio = max_width / float(width)
    return max_width, max(1, round(height * ratio))


def _save_webp(clean: Image.Image, dest: Path, quality: int) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + f".tmp-{os.getpid()}")
    clean.save(tmp, format="WEBP", quality=quality, method=4)
    os.replace(tmp, dest)


def render_derivative(
    original_path: Path,
    *,
    image_id: str,
    preview_dir: Path,
    max_width: int,
    webp_quality: int,
) -> RenderedDerivative:
    """Render the single downscaled WebP shown on the site (cards and detail view)."""
    try:
        with Image.open(original_path) as opened:
            opened.load()
            img = ImageOps.exif_transpose(opened)
            width, height = img.size
            if width <= 0 or height <= 0:
                raise MediaError("IMAGE_INVALID_SIZE")
            base = strip_metadata(img)
    except MediaError:
        raise
    except Exception as exc:  # PIL raises several exception types for corrupt images
        raise MediaError("IMAGE_DECODE_FAILED") from exc

    target_size = _target_size(width, height, max_width)
    resized = (
        base if base.size == target_size else base.resize(target_size, Image.Resampling.LANCZOS)
    )
    dest = preview_dir / f"{image_id}.webp"
    _save_webp(strip_metadata(resized), dest, webp_quality)
    return RenderedDerivative(
        path=f"media/preview/{image_id}.webp",
        width=target_size[0],
        height=target_size[1],
    )
