"""Parser layer: extract ComfyUI prompts, LoRAs and base models from images.

All parse diagnostics stay inside this layer. Callers decide what (if anything)
to persist; the site database only receives final values and empty arrays.
"""

from __future__ import annotations

import io
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from comfyui_column_atlas.metadata.images import extract_image_metadata
from comfyui_column_atlas.metadata.loras import extract_loras
from comfyui_column_atlas.metadata.prompts import extract_prompts
from comfyui_column_atlas.metadata.workflow import normalize_workflow


@dataclass
class ParsedImage:
    status: str  # ok | no_workflow | no_prompt_entries | malformed_json | corrupt | unsupported
    width: int | None = None
    height: int | None = None
    prompt_entries: list[dict[str, Any]] = field(default_factory=list)
    lora_usages: list[dict[str, Any]] = field(default_factory=list)
    base_models: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def to_cache_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_cache_dict(cls, data: dict[str, Any]) -> ParsedImage:
        return cls(
            status=str(data.get("status", "no_workflow")),
            width=data.get("width"),
            height=data.get("height"),
            prompt_entries=[dict(p) for p in data.get("prompt_entries", []) or []],
            lora_usages=[dict(u) for u in data.get("lora_usages", []) or []],
            base_models=[dict(b) for b in data.get("base_models", []) or []],
            warnings=[str(w) for w in data.get("warnings", []) or []],
        )


def _collect_image_size(source: Path | bytes) -> tuple[int | None, int | None]:
    try:
        if isinstance(source, bytes):
            with Image.open(io.BytesIO(source)) as img:
                return ImageOps.exif_transpose(img).size
        with Image.open(source) as img:
            return ImageOps.exif_transpose(img).size
    except Exception:
        return None, None


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def parse_image_bytes(data: bytes) -> ParsedImage:
    meta = extract_image_metadata(data)
    width, height = _collect_image_size(data)
    warnings: list[str] = []
    prompt_entries: list[dict[str, Any]] = []
    lora_usages: list[dict[str, Any]] = []
    base_models: list[dict[str, Any]] = []

    if meta.status == "ok":
        graph = normalize_workflow(meta.prompt, meta.workflow)
        prompts = extract_prompts(graph)
        loras = extract_loras(graph)
        prompt_entries = [
            {"role": p.role, "text": p.text, "source_node_id": p.source_node_id} for p in prompts
        ]
        lora_usages = [
            {
                "marker": u.marker,
                "normalized_marker": u.normalized_marker,
                "strength_model": u.strength_model,
                "strength_clip": u.strength_clip,
                "source_node_id": u.source_node_id,
                "stack_order": u.stack_order,
            }
            for u in loras.usages
        ]
        base_models = [{"kind": b.kind, "name": b.name} for b in loras.base_models]
        for warning in graph.warnings:
            warnings.append(str(warning.get("code", "GRAPH_WARNING")))
        for warning in meta.warnings:
            warnings.append(str(warning.get("code", "METADATA_WARNING")))
        status = "ok" if prompt_entries else "no_prompt_entries"
        if not prompt_entries:
            warnings.append("NO_PROMPT_ENTRIES")
    elif meta.status == "malformed":
        status = "malformed_json"
        warnings.append("MALFORMED_PROMPT_JSON")
    elif meta.status == "unsupported":
        status = "unsupported"
        warnings.append("UNSUPPORTED_IMAGE_FORMAT")
    elif meta.status == "corrupt":
        status = "corrupt"
        warnings.append("CORRUPT_IMAGE")
    else:
        status = "no_workflow"
        for warning in meta.warnings:
            warnings.append(str(warning.get("code", "METADATA_WARNING")))

    return ParsedImage(
        status=status,
        width=width,
        height=height,
        prompt_entries=prompt_entries,
        lora_usages=lora_usages,
        base_models=base_models,
        warnings=_dedupe(warnings),
    )


def parse_image_file(path: Path) -> ParsedImage:
    try:
        data = path.read_bytes()
    except OSError:
        return ParsedImage(status="corrupt", warnings=["IMAGE_READ_FAILED"])
    return parse_image_bytes(data)
