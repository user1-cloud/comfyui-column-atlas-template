from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from comfyui_column_atlas.schema.v1 import (
    ArticleDetail,
    ArticlesIndexFile,
    AuthorsFile,
    Manifest,
    ModelsIndexFile,
    Report,
    SearchFile,
)

HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "errors": self.errors, "warnings": self.warnings}


def _load_json_text(files: dict[str, str], rel: str, errors: list[str]) -> Any | None:
    if rel not in files:
        errors.append(f"missing file: {rel}")
        return None
    try:
        return json.loads(files[rel])
    except ValueError as exc:
        errors.append(f"invalid JSON in {rel}: {exc}")
        return None


def _validate_model(obj: Any, cls: Any, rel: str, errors: list[str]) -> Any | None:
    try:
        return cls.model_validate(obj)
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", ()))
            errors.append(f"schema error in {rel} at {loc or '<root>'}: {err.get('msg')}")
        return None


def _check_relative_media_path(path: str) -> bool:
    if not path.startswith("media/"):
        return False
    if "\\" in path or path.startswith("/") or ".." in path.split("/"):
        return False
    if re.match(r"^[A-Za-z]:", path):
        return False
    return True


def _resolve_media(media_root: Path | None, rel: str) -> Path | None:
    if media_root is None:
        return None
    sub = rel[len("media/") :] if rel.startswith("media/") else rel
    root = media_root.resolve()
    candidate = (root / sub).resolve()
    if not candidate.is_relative_to(root):
        return None
    return candidate


def validate_files(
    files: dict[str, str],
    *,
    media_root: Path | None = None,
    check_media: bool = True,
) -> ValidationResult:
    result = ValidationResult()
    errors = result.errors

    manifest_obj = _load_json_text(files, "manifest.json", errors)
    manifest: Manifest | None = None
    if manifest_obj is not None:
        manifest = _validate_model(manifest_obj, Manifest, "manifest.json", errors)
    if manifest is not None:
        if not manifest.schema_version.startswith("1."):
            errors.append("manifest.json: unsupported schema major version")

    authors_obj = _load_json_text(files, "authors.json", errors)
    authors = (
        _validate_model(authors_obj, AuthorsFile, "authors.json", errors) if authors_obj else None
    )
    article_index_obj = _load_json_text(files, "articles.index.json", errors)
    article_index = (
        _validate_model(article_index_obj, ArticlesIndexFile, "articles.index.json", errors)
        if article_index_obj
        else None
    )
    models_obj = _load_json_text(files, "models.index.json", errors)
    models_index = (
        _validate_model(models_obj, ModelsIndexFile, "models.index.json", errors)
        if models_obj
        else None
    )
    report_obj = _load_json_text(files, "report.json", errors)
    _validate_model(report_obj, Report, "report.json", errors) if report_obj else None

    author_map: dict[str, Any] = {}
    if authors is not None:
        for author in authors.authors:
            if author.uid in author_map:
                errors.append(f"authors.json: duplicate uid {author.uid}")
            author_map[author.uid] = author

    article_ids: dict[tuple[str, str], ArticleDetail] = {}
    referenced_media: set[str] = set()
    if article_index is not None:
        seen_keys: set[tuple[str, str]] = set()
        for summary in article_index.articles:
            key = (summary.author_uid, summary.article_id)
            if key in seen_keys:
                errors.append(
                    f"articles.index.json: duplicate article {summary.author_uid}/{summary.article_id}"
                )
            seen_keys.add(key)
            if summary.author_uid not in author_map:
                errors.append(f"articles.index.json: unknown author {summary.author_uid}")
            rel = f"articles/{summary.author_uid}/{summary.article_id}.json"
            obj = _load_json_text(files, rel, errors)
            if obj is None:
                continue
            detail = _validate_model(obj, ArticleDetail, rel, errors)
            if detail is None:
                continue
            if detail.article_id != summary.article_id or detail.author_uid != summary.author_uid:
                errors.append(f"{rel}: article identity does not match index")
            if detail.title != summary.title or detail.url != summary.url:
                errors.append(f"{rel}: title/url does not match index summary")
            if detail.image_count != len(detail.images):
                errors.append(f"{rel}: image_count mismatch")
            workflow_count = sum(1 for i in detail.images if i.has_workflow)
            if detail.workflow_image_count != workflow_count:
                errors.append(f"{rel}: workflow_image_count mismatch")
            if workflow_count < 1:
                errors.append(f"{rel}: published article has no workflow image")
            ordinals = [i.ordinal for i in detail.images]
            if ordinals != list(range(len(detail.images))):
                errors.append(f"{rel}: image ordinals are not contiguous from 0")
            ids = [i.image_id for i in detail.images]
            if len(ids) != len(set(ids)):
                errors.append(f"{rel}: duplicate image_id")
            if detail.cover_image_id is not None and detail.cover_image_id not in ids:
                errors.append(f"{rel}: cover_image_id not found in images")
            for image in detail.images:
                if image.has_workflow:
                    if not image.prompt_entries:
                        errors.append(
                            f"{rel}: image {image.image_id} has_workflow without prompt entries"
                        )
                else:
                    if image.prompt_entries or image.lora_usages:
                        errors.append(
                            f"{rel}: non-workflow image {image.image_id} carries prompt/model data"
                        )
                if image.derivatives is not None:
                    for kind, info in (
                        ("thumbnail", image.derivatives.thumbnail),
                        ("preview", image.derivatives.preview),
                    ):
                        if info is None:
                            continue
                        if not _check_relative_media_path(info.path):
                            errors.append(f"{rel}: invalid {kind} media path {info.path!r}")
                            continue
                        referenced_media.add(info.path)
                        if check_media and media_root is not None:
                            resolved = _resolve_media(media_root, info.path)
                            if resolved is None or not resolved.exists():
                                errors.append(f"{rel}: missing media file {info.path}")
                for usage in image.lora_usages:
                    if not usage.model_key:
                        errors.append(f"{rel}: empty model_key in image {image.image_id}")
            article_ids[key] = detail
        if manifest is not None:
            expected_files = sorted(
                f"articles/{a.author_uid}/{a.article_id}.json" for a in article_index.articles
            )
            if sorted(manifest.files.article_files) != expected_files:
                errors.append("manifest.json: article_files does not match articles.index.json")
            expected_article_files = set(expected_files)
            actual_article_files = {
                f for f in files if f.startswith("articles/") and f.endswith(".json")
            }
            for extra in sorted(actual_article_files - expected_article_files):
                errors.append(f"unreferenced article file: {extra}")

    if models_index is not None:
        model_keys: set[str] = set()
        for model in models_index.models:
            if model.model_key in model_keys:
                errors.append(f"models.index.json: duplicate model_key {model.model_key}")
            model_keys.add(model.model_key)
            if model.local_filename and (
                "/" in model.local_filename
                or "\\" in model.local_filename
                or ".." in model.local_filename
            ):
                errors.append(
                    f"models.index.json: local_filename must be a basename ({model.model_key})"
                )
            if model.sha256 is not None and not HEX64_RE.match(model.sha256):
                errors.append(f"models.index.json: invalid sha256 for {model.model_key}")
            if model.civitai_status in ("exact", "derived") and model.civitai is None:
                errors.append(f"models.index.json: civitai info missing for {model.model_key}")
            for usage in model.usages:
                detail = article_ids.get((usage.author_uid, usage.article_id))
                if detail is None:
                    # A model may reference an article not present only if the index was validated first.
                    if article_index is not None:
                        errors.append(
                            f"models.index.json: usage references unknown article {usage.author_uid}/{usage.article_id}"
                        )
                    continue
                image = next((i for i in detail.images if i.image_id == usage.image_id), None)
                if image is None:
                    errors.append(
                        f"models.index.json: usage references unknown image {usage.image_id} in {usage.article_id}"
                    )
                    continue
                if not any(u.model_key == model.model_key and u.enabled for u in image.lora_usages):
                    errors.append(
                        f"models.index.json: usage {model.model_key}/{usage.image_id} not backed by article lora_usages"
                    )
        if article_index is not None:
            for detail in article_ids.values():
                for image in detail.images:
                    for usage in image.lora_usages:
                        if usage.model_key not in model_keys:
                            errors.append(
                                f"article {detail.author_uid}/{detail.article_id} image {image.image_id}: "
                                f"unknown model_key {usage.model_key}"
                            )

    if manifest is not None:
        for locale, rel in manifest.files.search.items():
            obj = _load_json_text(files, rel, errors)
            if obj is None:
                continue
            search = _validate_model(obj, SearchFile, rel, errors)
            if search is not None and search.locale != locale:
                errors.append(f"{rel}: locale mismatch ({search.locale} != {locale})")

    if manifest is not None and article_index is not None:
        if manifest.counts.articles_published != len(article_index.articles):
            result.warnings.append(
                "manifest.json: articles_published count differs from index length"
            )
    return result


def read_data_files(data_dir: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    if not data_dir.exists():
        return files
    for path in sorted(data_dir.rglob("*")):
        if path.is_file():
            rel = str(path.relative_to(data_dir)).replace("\\", "/")
            files[rel] = path.read_text(encoding="utf-8")
    return files


def validate_site(
    data_dir: Path, media_root: Path | None = None, *, check_media: bool = True
) -> ValidationResult:
    files = read_data_files(data_dir)
    if not files:
        result = ValidationResult()
        result.errors.append("data directory is empty or missing")
        return result
    return validate_files(files, media_root=media_root, check_media=check_media)
