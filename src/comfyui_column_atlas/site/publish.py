"""Web layer publish: derive site data from the column database and build assets.

This module never parses image metadata or workflows. It only reads the JSON
records stored in `data/articles/**`, aggregates indexes, renders WebP previews
from already-downloaded originals and validates the bundle before writing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from comfyui_column_atlas import __version__ as TEMPLATE_VERSION
from comfyui_column_atlas.config.models import AppConfig
from comfyui_column_atlas.config.paths import ResolvedPaths
from comfyui_column_atlas.media.derivatives import MediaError, render_derivatives
from comfyui_column_atlas.media.sanitize import image_metadata_findings
from comfyui_column_atlas.privacy.scan import scan_text
from comfyui_column_atlas.schema.v2 import (
    ArticleDetail,
    ArticlesIndexFile,
    ArticleSummary,
    Author,
    AuthorsFile,
    BuildInfo,
    DerivativeInfo,
    Derivatives,
    Manifest,
    ManifestCounts,
    ManifestFiles,
    ManifestSite,
    ModelRecord,
    ModelsIndexFile,
    ModelUsageRecord,
    SearchDocument,
    SearchFile,
)
from comfyui_column_atlas.schema.validate import validate_files
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import (
    OriginalStore,
    diff_output,
    prune_orphan_media,
    stable_json,
    write_output_atomic,
    write_text_file,
)


@dataclass
class PublishOptions:
    render_media: bool = True
    force_media: bool = False
    dry_run: bool = False


@dataclass
class PublishOutcome:
    exit_code: int = 0
    report: dict[str, Any] = field(default_factory=dict)
    preview: dict[str, Any] | None = None
    error: str | None = None


def _sort_key(author_uid: str, published_at: str | None, article_id: str) -> tuple[Any, ...]:
    try:
        numeric_id: tuple[int, int, str] = (0, int(article_id), article_id)
    except ValueError:
        numeric_id = (1, 0, article_id)
    return (published_at or "", numeric_id, author_uid)


def _render_missing_derivatives(
    columns: list[ArticleDetail],
    *,
    config: AppConfig,
    paths: ResolvedPaths,
    force_media: bool,
) -> int:
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    rendered_count = 0
    for detail in columns:
        changed = False
        for image in detail.images:
            has_files = False
            if image.derivatives is not None:
                thumb = image.derivatives.thumbnail
                preview = image.derivatives.preview
                has_files = bool(
                    thumb
                    and preview
                    and (paths.media_dir / thumb.path[len("media/") :]).exists()
                    and (paths.media_dir / preview.path[len("media/") :]).exists()
                )
            if has_files and not force_media:
                continue
            original = originals.get_existing(image.original_url) if image.original_url else None
            if original is None:
                continue
            original_path, _sha = original
            try:
                rendered = render_derivatives(
                    original_path,
                    image_id=image.image_id,
                    thumb_dir=paths.thumb_dir,
                    preview_dir=paths.preview_dir,
                    thumbnail_max_width=config.media.thumbnail_max_width,
                    preview_max_width=config.media.preview_max_width,
                    webp_quality=config.media.webp_quality,
                )
            except MediaError:
                continue
            image.derivatives = Derivatives(
                thumbnail=DerivativeInfo(
                    path=rendered.thumbnail.path,
                    width=rendered.thumbnail.width,
                    height=rendered.thumbnail.height,
                ),
                preview=DerivativeInfo(
                    path=rendered.preview.path,
                    width=rendered.preview.width,
                    height=rendered.preview.height,
                ),
            )
            rendered_count += 1
            changed = True
        if changed:
            detail.image_count = len(detail.images)
    return rendered_count


def _derive_models(columns: list[ArticleDetail]) -> list[ModelRecord]:
    grouped: dict[str, dict[str, Any]] = {}
    for detail in columns:
        for image in detail.images:
            for usage in image.lora_usages:
                if not usage.enabled or not usage.model_key:
                    continue
                entry = grouped.setdefault(
                    usage.model_key,
                    {"marker": "", "filename": None, "sha256": None, "usages": []},
                )
                if not entry["marker"] and usage.marker:
                    entry["marker"] = usage.marker
                if entry["filename"] is None and usage.filename:
                    entry["filename"] = usage.filename
                if entry["sha256"] is None and usage.sha256:
                    entry["sha256"] = usage.sha256
                entry["usages"].append(
                    ModelUsageRecord(
                        author_uid=detail.author_uid,
                        article_id=detail.article_id,
                        image_id=image.image_id,
                        stack_order=usage.stack_order,
                        strength_model=usage.strength_model,
                        strength_clip=usage.strength_clip,
                        source_node_id=usage.source_node_id,
                    )
                )
    records: list[ModelRecord] = []
    for model_key, entry in grouped.items():
        usages = sorted(
            entry["usages"],
            key=lambda u: (u.author_uid, u.article_id, u.stack_order, u.image_id),
        )
        records.append(
            ModelRecord(
                model_key=model_key,
                kind="lora",
                marker=entry["marker"] or model_key,
                filename=entry["filename"],
                sha256=entry["sha256"],
                usages=usages,
            )
        )
    records.sort(key=lambda m: (m.marker.lower(), m.model_key))
    return records


def _build_search_docs(
    columns: list[ArticleDetail], authors: list[Any], locale: str
) -> list[SearchDocument]:
    author_names = {a.uid: a.name for a in authors}
    docs: list[SearchDocument] = []
    for detail in columns:
        markers: list[str] = []
        base_names: list[str] = []
        prompt_chunks: list[str] = []
        for image in detail.images:
            for usage in image.lora_usages:
                marker = usage.marker or usage.model_key
                if marker and marker not in markers:
                    markers.append(marker)
            for base in image.base_models:
                if base.name and base.name not in base_names:
                    base_names.append(base.name)
            for prompt in image.prompt_entries:
                if prompt.text:
                    prompt_chunks.append(prompt.text[:400])
        text = " ".join(
            part
            for part in [
                detail.title,
                author_names.get(detail.author_uid, ""),
                " ".join(markers),
                " ".join(base_names),
                " ".join(prompt_chunks)[:1200],
            ]
            if part
        )
        thumb_path = None
        cover = next(
            (i for i in detail.images if i.image_id == detail.cover_image_id),
            detail.images[0] if detail.images else None,
        )
        if cover and cover.derivatives and cover.derivatives.thumbnail:
            thumb_path = cover.derivatives.thumbnail.path
        docs.append(
            SearchDocument(
                id=f"{detail.author_uid}:{detail.article_id}",
                title=detail.title,
                author=author_names.get(detail.author_uid, ""),
                text=text,
                models=markers,
                author_uid=detail.author_uid,
                article_id=detail.article_id,
                published_at=detail.published_at,
                thumbnail_path=thumb_path,
            )
        )
    return docs


def _collect_referenced_media(files: dict[str, str]) -> set[str]:
    import json

    referenced: set[str] = set()
    for rel, text in files.items():
        if not (rel.startswith("articles/") and rel.endswith(".json")):
            continue
        try:
            data = json.loads(text)
        except ValueError:
            continue
        for image in data.get("images", []) or []:
            deriv = image.get("derivatives")
            if not isinstance(deriv, dict):
                continue
            for kind in ("thumbnail", "preview"):
                info = deriv.get(kind)
                if isinstance(info, dict) and isinstance(info.get("path"), str):
                    referenced.add(info["path"])
    return referenced


def publish_site(
    *,
    config: AppConfig,
    paths: ResolvedPaths,
    site_dir: Path,
    env: Mapping[str, str] | None = None,
    options: PublishOptions | None = None,
    now: datetime | None = None,
) -> PublishOutcome:
    options = options or PublishOptions()
    store = ColumnStore(paths.output_dir)

    # ------------------------------------------------------------ load database
    try:
        columns = store.load_all_columns()
    except Exception as exc:  # invalid JSON / schema in a column record
        return PublishOutcome(exit_code=2, error=f"invalid column record: {exc}")

    for detail in columns:
        detail.images.sort(key=lambda i: i.ordinal)
        for index, image in enumerate(detail.images):
            image.ordinal = index
        detail.image_count = len(detail.images)

    media_rendered = 0
    if options.render_media and not options.dry_run:
        media_rendered = _render_missing_derivatives(
            columns, config=config, paths=paths, force_media=options.force_media
        )

    ordered = sorted(
        columns,
        key=lambda c: _sort_key(c.author_uid, c.published_at, c.article_id),
        reverse=True,
    )

    # ------------------------------------------------------------------ authors
    authors_file = store.load_authors()
    known = {a.uid for a in authors_file.authors}
    for detail in ordered:
        if detail.author_uid not in known:
            authors_file.authors.append(
                Author(
                    uid=detail.author_uid,
                    name=f"UID {detail.author_uid}",
                    profile_url=f"https://space.bilibili.com/{detail.author_uid}",
                    avatar_url=None,
                )
            )
            known.add(detail.author_uid)
    authors_file.authors.sort(key=lambda a: a.uid)
    authors_file = AuthorsFile.model_validate(authors_file.model_dump(mode="json"))

    # ----------------------------------------------------------- derive indexes
    files: dict[str, str] = {}
    summaries: list[ArticleSummary] = []
    for detail in ordered:
        payload = detail.model_dump(mode="json")
        files[f"articles/{detail.author_uid}/{detail.article_id}.json"] = stable_json(payload)
        cover = next(
            (i for i in detail.images if i.image_id == detail.cover_image_id),
            detail.images[0] if detail.images else None,
        )
        thumb = cover.derivatives.thumbnail if cover and cover.derivatives else None
        preview = cover.derivatives.preview if cover and cover.derivatives else None
        workflow_image_count = sum(
            1
            for image in detail.images
            if image.prompt_entries or image.lora_usages or image.base_models
        )
        summaries.append(
            ArticleSummary(
                article_id=detail.article_id,
                author_uid=detail.author_uid,
                title=detail.title,
                url=detail.url,
                published_at=detail.published_at,
                updated_at=detail.updated_at,
                cover_image_id=detail.cover_image_id,
                image_count=detail.image_count,
                thumbnail=thumb,
                preview=preview,
                has_workflow=workflow_image_count > 0,
                workflow_image_count=workflow_image_count,
            )
        )

    models = _derive_models(ordered)
    counts = ManifestCounts(
        articles=len(ordered),
        images=sum(c.image_count for c in ordered),
        models=len(models),
        authors=len(authors_file.authors),
    )

    files["authors.json"] = stable_json(authors_file.model_dump(mode="json"))
    files["articles.index.json"] = stable_json(
        ArticlesIndexFile(articles=summaries).model_dump(mode="json")
    )
    files["models.index.json"] = stable_json(ModelsIndexFile(models=models).model_dump(mode="json"))
    manifest = Manifest(
        site=ManifestSite(
            default_locale=config.site.default_locale,
            locales=list(config.site.locales),
            base=config.site.base,
            title=config.site.title,
            description=config.site.description,
        ),
        counts=counts,
        files=ManifestFiles(
            search={loc: f"search/{loc}.json" for loc in config.site.locales},
            article_files=[f"articles/{c.author_uid}/{c.article_id}.json" for c in ordered],
        ),
    )
    files["manifest.json"] = stable_json(manifest.model_dump(mode="json"))
    for locale in config.site.locales:
        docs = _build_search_docs(ordered, authors_file.authors, locale)
        files[f"search/{locale}.json"] = stable_json(
            SearchFile(locale=locale, documents=docs).model_dump(mode="json")
        )

    # ------------------------------------------------ validation & privacy scan
    validation = validate_files(files, media_root=paths.media_dir, check_media=not options.dry_run)
    if not validation.ok:
        return PublishOutcome(
            exit_code=2,
            report=counts.model_dump(mode="json"),
            error="validation failed: " + "; ".join(validation.errors[:5]),
        )

    privacy_findings: list[str] = []
    for rel, text in sorted(files.items()):
        for rule, _line in scan_text(
            text, forbidden_strings=config.privacy.forbidden_strings, env=env
        ):
            privacy_findings.append(f"{rel}:{rule}")
    if not options.dry_run:
        for rel in sorted(_collect_referenced_media(files)):
            actual = paths.media_dir / rel[len("media/") :]
            if actual.exists():
                for finding in image_metadata_findings(actual):
                    privacy_findings.append(f"{rel}:{finding}")
    if privacy_findings:
        return PublishOutcome(
            exit_code=2,
            report=counts.model_dump(mode="json"),
            error="privacy scan failed: " + ", ".join(sorted(set(privacy_findings))[:8]),
        )

    report: dict[str, Any] = {
        **counts.model_dump(mode="json"),
        "media_rendered": media_rendered,
    }

    if options.dry_run:
        diff = diff_output(paths.output_dir, files)
        return PublishOutcome(
            exit_code=0,
            report=report,
            preview={
                "changed_files": diff.changed,
                "deleted_files": diff.deleted,
            },
        )

    result = write_output_atomic(paths.output_dir, files)
    prune_orphan_media(paths.media_dir, _collect_referenced_media(files))
    build_info = BuildInfo(
        generated_at=(now or datetime.now(UTC)).astimezone(UTC).isoformat(),
        template_version=TEMPLATE_VERSION,
    )
    write_text_file(site_dir / "build-info.json", stable_json(build_info.model_dump(mode="json")))
    report["changed_files"] = result.changed
    return PublishOutcome(exit_code=0, report=report)
