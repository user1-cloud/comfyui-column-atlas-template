from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from comfyui_column_atlas.media.sanitize import strip_metadata

MEDIA_VERSION = "1"


class MediaError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass
class RenderedDerivative:
    path: str  # public relative path, e.g. media/thumb/xxx.webp
    width: int
    height: int


@dataclass
class RenderedDerivatives:
    thumbnail: RenderedDerivative | None
    preview: RenderedDerivative | None


def derivative_cache_key(
    original_sha256: str,
    thumbnail_max_width: int,
    preview_max_width: int,
    webp_quality: int,
) -> dict[str, object]:
    return {
        "original_sha256": original_sha256,
        "thumbnail_max_width": thumbnail_max_width,
        "preview_max_width": preview_max_width,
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


def render_derivatives(
    original_path: Path,
    *,
    image_id: str,
    thumb_dir: Path,
    preview_dir: Path,
    thumbnail_max_width: int,
    preview_max_width: int,
    webp_quality: int,
) -> RenderedDerivatives:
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

    thumb_size = _target_size(width, height, thumbnail_max_width)
    preview_size = _target_size(width, height, preview_max_width)

    thumb_img = (
        base if base.size == thumb_size else base.resize(thumb_size, Image.Resampling.LANCZOS)
    )
    preview_img = (
        base if base.size == preview_size else base.resize(preview_size, Image.Resampling.LANCZOS)
    )

    thumb_file = thumb_dir / f"{image_id}.webp"
    preview_file = preview_dir / f"{image_id}.webp"
    _save_webp(strip_metadata(thumb_img), thumb_file, webp_quality)
    _save_webp(strip_metadata(preview_img), preview_file, webp_quality)

    return RenderedDerivatives(
        thumbnail=RenderedDerivative(
            path=f"media/thumb/{image_id}.webp", width=thumb_size[0], height=thumb_size[1]
        ),
        preview=RenderedDerivative(
            path=f"media/preview/{image_id}.webp", width=preview_size[0], height=preview_size[1]
        ),
    )
