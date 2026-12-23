from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

# Bump when the extraction / normalization rules change so caches invalidate.
PARSER_VERSION = "3"

# Cheap byte-level heuristic used only by the collector when it has to decide
# which images of a long article deserve a full download (priority, not parsing).
_WORKFLOW_MARKERS = tuple(
    "class_type".encode(encoding) for encoding in ("utf-8", "utf-16-le", "utf-16-be")
)


def looks_like_workflow_bytes(prefix: bytes) -> bool:
    """Return True when an image header/prefix looks like it embeds a ComfyUI prompt graph."""
    if not prefix:
        return False
    return any(marker in prefix for marker in _WORKFLOW_MARKERS)


@dataclass
class ImageMetadataResult:
    status: str  # ok | no_workflow | malformed | unsupported | corrupt
    format: str | None = None
    prompt: dict[str, Any] | None = None
    workflow: Any | None = None
    error_code: str | None = None
    warnings: list[dict[str, str]] = field(default_factory=list)

    @property
    def has_prompt_metadata(self) -> bool:
        return self.status == "ok" and self.prompt is not None


def _decode_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        for encoding in ("utf-8-sig", "utf-8", "utf-16", "latin-1"):
            try:
                text = value.decode(encoding)
                if "\x00" in text:
                    text = text.replace("\x00", "")
                return text
            except (UnicodeDecodeError, LookupError):
                continue
        return None
    return str(value)


def _parse_json_candidate(text: str) -> tuple[Any | None, bool]:
    """Return (parsed, was_json_like)."""
    stripped = text.strip().lstrip("\ufeff")
    if not stripped:
        return None, False
    if stripped[0] not in "{[":
        return None, False
    try:
        return json.loads(stripped), True
    except ValueError:
        return None, True


def _collect_text_sources(img: Image.Image, fmt: str) -> dict[str, str]:
    sources: dict[str, str] = {}
    info = img.info or {}
    for key in ("prompt", "workflow", "Prompt", "Workflow"):
        if isinstance(info.get(key), (str, bytes)):
            decoded = _decode_text(info[key])
            if decoded:
                sources.setdefault(key.lower(), decoded)
    text_map = getattr(img, "text", None)
    if isinstance(text_map, dict):
        for key, value in text_map.items():
            decoded = _decode_text(value)
            if decoded:
                sources.setdefault(str(key).lower(), decoded)

    # PNG tEXt chunks can also carry arbitrary keys; inspect all of them.
    for key, value in info.items():
        if isinstance(key, str) and key.lower() not in sources:
            if isinstance(value, str) and '"class_type"' in value:
                sources[key.lower()] = value

    if fmt in ("JPEG", "MPO"):
        comment = _decode_text(info.get("comment"))
        if comment:
            sources.setdefault("comment", comment)
        xmp = _decode_text(info.get("xmp"))
        if xmp:
            sources.setdefault("xmp", xmp)
        try:
            exif = img.getexif()
            user_comment = exif.get(0x9286) if exif else None
            decoded = _decode_text(user_comment)
            if decoded:
                sources.setdefault("exif_user_comment", decoded)
            for tag in (0x9C9C, 0x010E, 0x010F):
                value = exif.get(tag) if exif else None
                decoded = _decode_text(value)
                if decoded and '"class_type"' in decoded:
                    sources.setdefault(f"exif_{tag}", decoded)
        except Exception:  # pragma: no cover - malformed EXIF is non-fatal
            pass
    elif fmt == "WEBP":
        for key in ("exif", "xmp", "comment"):
            decoded = _decode_text(info.get(key))
            if decoded:
                sources.setdefault(key, decoded)
    return sources


def _extract_from_sources(sources: dict[str, str]) -> ImageMetadataResult:
    prompt_text = sources.get("prompt")
    workflow_text = sources.get("workflow")
    result = ImageMetadataResult(status="no_workflow", error_code="NO_WORKFLOW_METADATA")

    if prompt_text is None:
        # Some tools embed a JSON envelope such as {"prompt": {...}, "workflow": {...}},
        # or put the node graph directly in a single channel (e.g. JPEG COM / EXIF).
        for text in sources.values():
            parsed, json_like = _parse_json_candidate(text)
            if isinstance(parsed, dict) and isinstance(parsed.get("prompt"), (dict, str)):
                prompt_text = (
                    parsed["prompt"]
                    if isinstance(parsed["prompt"], str)
                    else json.dumps(parsed["prompt"])
                )
                if workflow_text is None and parsed.get("workflow") is not None:
                    wf = parsed["workflow"]
                    workflow_text = wf if isinstance(wf, str) else json.dumps(wf)
                break
            if isinstance(parsed, dict) and any(
                isinstance(v, dict) and isinstance(v.get("class_type"), str)
                for v in parsed.values()
            ):
                prompt_text = text
                break

    if prompt_text is None and workflow_text is None:
        return result
    if prompt_text is None:
        # Only a UI workflow is present: not a ComfyUI prompt graph, so it does
        # not qualify as workflow metadata.
        result.warnings.append({"code": "ONLY_UI_WORKFLOW"})
        return result

    parsed_prompt, json_like = _parse_json_candidate(prompt_text)
    if json_like and parsed_prompt is None:
        return ImageMetadataResult(status="malformed", error_code="MALFORMED_PROMPT_JSON")
    if isinstance(parsed_prompt, str):
        parsed_prompt, json_like = _parse_json_candidate(parsed_prompt)
    if not isinstance(parsed_prompt, dict) or not parsed_prompt:
        return ImageMetadataResult(status="malformed", error_code="MALFORMED_PROMPT_JSON")

    result.status = "ok"
    result.error_code = None
    result.prompt = parsed_prompt

    if workflow_text:
        parsed_wf, wf_json_like = _parse_json_candidate(workflow_text)
        if wf_json_like and parsed_wf is None:
            result.warnings.append({"code": "MALFORMED_WORKFLOW_JSON"})
        elif isinstance(parsed_wf, dict):
            result.workflow = parsed_wf
    return result


def extract_image_metadata_image(img: Image.Image, fmt: str | None = None) -> ImageMetadataResult:
    fmt = (fmt or img.format or "").upper()
    if fmt not in ("PNG", "JPEG", "MPO", "WEBP"):
        return ImageMetadataResult(
            status="unsupported", format=fmt or None, error_code="UNSUPPORTED_IMAGE_FORMAT"
        )
    sources = _collect_text_sources(img, fmt)
    result = _extract_from_sources(sources)
    result.format = "JPEG" if fmt == "MPO" else fmt
    return result


def extract_image_metadata(source: str | Path | bytes) -> ImageMetadataResult:
    try:
        if isinstance(source, (bytes, bytearray)):
            stream: Any = io.BytesIO(source)
        else:
            stream = Path(source)
        with Image.open(stream) as img:
            fmt = (img.format or "").upper()
            result = extract_image_metadata_image(img, fmt)
            if result.status == "no_workflow" and fmt not in ("PNG", "JPEG", "MPO", "WEBP"):
                result = ImageMetadataResult(
                    status="unsupported", format=fmt or None, error_code="UNSUPPORTED_IMAGE_FORMAT"
                )
            return result
    except UnidentifiedImageError:
        return ImageMetadataResult(status="corrupt", error_code="CORRUPT_IMAGE")
    except (OSError, ValueError):
        return ImageMetadataResult(status="corrupt", error_code="CORRUPT_IMAGE")
