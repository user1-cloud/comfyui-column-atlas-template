"""Fill parsed image data into a column record of the site database."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from comfyui_column_atlas.config.models import AppConfig
from comfyui_column_atlas.config.paths import ResolvedPaths
from comfyui_column_atlas.metadata.images import PARSER_VERSION
from comfyui_column_atlas.models.hashing import sha256_bytes
from comfyui_column_atlas.parser.core import ParsedImage, parse_image_bytes
from comfyui_column_atlas.parser.models import ModelResolver
from comfyui_column_atlas.schema.v2 import BaseModelEntry, PromptEntryModel
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import MetadataCache, OriginalStore


class ParseError(Exception):
    """Structural problem in the parser layer (column missing, image count mismatch...)."""


@dataclass
class ImageParseDiagnostic:
    ordinal: int
    image_id: str
    status: str
    prompt_count: int = 0
    lora_count: int = 0
    base_model_count: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    source_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ordinal": self.ordinal,
            "image_id": self.image_id,
            "status": self.status,
            "prompt_count": self.prompt_count,
            "lora_count": self.lora_count,
            "base_model_count": self.base_model_count,
            "warnings": list(self.warnings),
            "error": self.error,
        }


@dataclass
class FillOutcome:
    uid: str
    article_id: str
    images: list[ImageParseDiagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[ImageParseDiagnostic]:
        return [d for d in self.images if d.error]

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "article_id": self.article_id,
            "images": [d.to_dict() for d in self.images],
            "error_count": len(self.errors),
        }


def _load_parsed(
    data: bytes,
    *,
    sha: str,
    cache: MetadataCache,
    force: bool,
) -> ParsedImage:
    entry = None if force else cache.get(sha)
    if isinstance(entry, dict) and "status" in entry:
        return ParsedImage.from_cache_dict(entry)
    parsed = parse_image_bytes(data)
    cache.put(sha, parsed.to_cache_dict())
    return parsed


def fill_column(
    *,
    store: ColumnStore,
    uid: str,
    article_id: str,
    config: AppConfig,
    paths: ResolvedPaths,
    image_files: list[Path] | None = None,
    force: bool = False,
    resolver: ModelResolver | None = None,
) -> FillOutcome:
    detail = store.load_column(uid, article_id)
    if detail is None:
        raise ParseError(f"column not found in site database: {uid}/{article_id}")
    detail.images.sort(key=lambda i: i.ordinal)
    for index, image in enumerate(detail.images):
        image.ordinal = index

    explicit: list[Path] | None = None
    if image_files is not None:
        explicit = [Path(p) for p in image_files]
        if len(explicit) != len(detail.images):
            raise ParseError(
                f"column {uid}/{article_id} has {len(detail.images)} image(s) but "
                f"{len(explicit)} image file(s) were provided; pass one file per image in order"
            )

    cache = MetadataCache(paths.cache_dir, PARSER_VERSION)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    own_resolver = resolver is None
    if resolver is None:
        resolver = ModelResolver(config=config, paths=paths)

    outcome = FillOutcome(uid=uid, article_id=article_id)
    for index, image in enumerate(detail.images):
        source_path: Path | None = None
        source_name: str | None = None
        if explicit is not None:
            source_path = explicit[index]
            if not source_path.is_file():
                outcome.images.append(
                    ImageParseDiagnostic(
                        ordinal=index,
                        image_id=image.image_id,
                        status="missing_file",
                        error=f"IMAGE_FILE_NOT_FOUND: {source_path.name}",
                        source_name=source_path.name,
                    )
                )
                continue
            source_name = source_path.name
        elif image.original_url:
            found = originals.get_existing(image.original_url)
            if found is not None:
                source_path = found[0]
                source_name = found[0].name

        if source_path is None:
            outcome.images.append(
                ImageParseDiagnostic(
                    ordinal=index,
                    image_id=image.image_id,
                    status="original_unavailable",
                    error="ORIGINAL_IMAGE_NOT_AVAILABLE",
                )
            )
            continue

        try:
            data = source_path.read_bytes()
        except OSError as exc:
            outcome.images.append(
                ImageParseDiagnostic(
                    ordinal=index,
                    image_id=image.image_id,
                    status="corrupt",
                    error=f"IMAGE_READ_FAILED: {exc.__class__.__name__}",
                    source_name=source_name,
                )
            )
            continue

        sha = sha256_bytes(data)
        parsed = _load_parsed(data, sha=sha, cache=cache, force=force)
        usages = resolver.resolve_usages(parsed.lora_usages)
        if parsed.width is not None and parsed.height is not None:
            image.width = parsed.width
            image.height = parsed.height
        image.prompt_entries = [
            PromptEntryModel(
                role=p.get("role", "positive"),  # type: ignore[arg-type]
                text=str(p.get("text", "")),
                source_node_id=str(p.get("source_node_id", "") or ""),
            )
            for p in parsed.prompt_entries
        ]
        image.lora_usages = usages
        image.base_models = [
            BaseModelEntry(kind=str(b.get("kind", "")), name=str(b.get("name", "")))
            for b in parsed.base_models
        ]

        error = None
        if parsed.status not in ("ok", "no_workflow"):
            error = parsed.status.upper()
        outcome.images.append(
            ImageParseDiagnostic(
                ordinal=index,
                image_id=image.image_id,
                status=parsed.status,
                prompt_count=len(image.prompt_entries),
                lora_count=len(image.lora_usages),
                base_model_count=len(image.base_models),
                warnings=list(parsed.warnings),
                error=error,
                source_name=source_name,
            )
        )

    detail.image_count = len(detail.images)
    store.save_column(detail)
    cache.save()
    if own_resolver:
        resolver.save()
    return outcome


def parse_standalone(
    files: list[Path],
    *,
    resolver: ModelResolver | None = None,
) -> list[dict[str, Any]]:
    """Parse arbitrary image files without touching any site database."""
    results: list[dict[str, Any]] = []
    for path in files:
        try:
            data = path.read_bytes()
        except OSError as exc:
            results.append(
                {
                    "file": path.name,
                    "status": "corrupt",
                    "error": f"IMAGE_READ_FAILED: {exc.__class__.__name__}",
                    "prompt_entries": [],
                    "lora_usages": [],
                    "base_models": [],
                    "warnings": [],
                }
            )
            continue
        parsed = parse_image_bytes(data)
        if resolver is not None:
            loras: list[dict[str, Any]] = [
                u.model_dump(mode="json") for u in resolver.resolve_usages(parsed.lora_usages)
            ]
        else:
            from comfyui_column_atlas.metadata.loras import normalize_marker
            from comfyui_column_atlas.parser.models import name_model_key

            loras = [
                {
                    "model_key": name_model_key(
                        str(
                            u.get("normalized_marker") or normalize_marker(str(u.get("marker", "")))
                        )
                    ),
                    "marker": u.get("marker", ""),
                    "filename": None,
                    "sha256": None,
                    "enabled": True,
                    "stack_order": u.get("stack_order", 0),
                    "strength_model": u.get("strength_model"),
                    "strength_clip": u.get("strength_clip"),
                    "source_node_id": u.get("source_node_id", ""),
                }
                for u in parsed.lora_usages
            ]
        results.append(
            {
                "file": path.name,
                "sha256": sha256_bytes(data),
                "status": parsed.status,
                "width": parsed.width,
                "height": parsed.height,
                "prompt_entries": parsed.prompt_entries,
                "lora_usages": loras,
                "base_models": parsed.base_models,
                "warnings": parsed.warnings,
            }
        )
    return results
