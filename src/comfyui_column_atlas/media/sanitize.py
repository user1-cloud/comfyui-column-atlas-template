from __future__ import annotations

from pathlib import Path

from PIL import Image

ALLOWED_WEBP_INFO_KEYS = {"background", "loop", "duration", "timestamp", "lossless", "alpha_mode"}


def strip_metadata(img: Image.Image) -> Image.Image:
    """Flatten to pixels only so no EXIF / XMP / text chunks survive re-encoding."""
    mode = img.mode
    if mode == "P":
        if "transparency" in img.info:
            mode = "RGBA"
        else:
            mode = "RGB"
    elif mode in ("LA", "PA"):
        mode = "RGBA"
    elif mode in ("1", "L", "I", "I;16", "F"):
        mode = "L" if mode in ("1", "L") else "RGB"
    elif mode not in ("RGB", "RGBA"):
        mode = "RGBA" if "A" in mode else "RGB"
    converted = img.convert(mode)
    clean = Image.frombytes(mode, converted.size, converted.tobytes())
    clean.info = {}
    return clean


def image_metadata_findings(path: Path) -> list[str]:
    """Return privacy finding codes for embedded metadata in a derivative image."""
    findings: list[str] = []
    try:
        with Image.open(path) as img:
            info = img.info or {}
            for key in info:
                if key not in ALLOWED_WEBP_INFO_KEYS:
                    findings.append(f"IMAGE_METADATA:{key}")
            if img.format == "PNG" and getattr(img, "text", None):
                findings.append("IMAGE_METADATA:png_text")
            try:
                exif = img.getexif()
                if exif and len(exif) > 0:
                    findings.append("IMAGE_METADATA:exif")
            except Exception:  # pragma: no cover
                pass
    except OSError:
        findings.append("IMAGE_UNREADABLE")
    return findings


def derivative_has_metadata(path: Path) -> bool:
    return bool(image_metadata_findings(path))
