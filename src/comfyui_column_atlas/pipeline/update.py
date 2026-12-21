from __future__ import annotations

import io
import os
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from comfyui_column_atlas import __version__ as TEMPLATE_VERSION
from comfyui_column_atlas.config.models import AppConfig
from comfyui_column_atlas.config.paths import (
    ResolvedPaths,
    resolve_lora_dirs,
)
from comfyui_column_atlas.media.derivatives import (
    MEDIA_VERSION,
    MediaError,
    derivative_cache_key,
    render_derivatives,
)
from comfyui_column_atlas.media.sanitize import image_metadata_findings
from comfyui_column_atlas.metadata.images import PARSER_VERSION, extract_image_metadata
from comfyui_column_atlas.metadata.loras import (
    extract_loras,
    normalize_marker,
)
from comfyui_column_atlas.metadata.prompts import extract_prompts
from comfyui_column_atlas.metadata.workflow import normalize_workflow
from comfyui_column_atlas.models.civitai import CivitaiClient
from comfyui_column_atlas.models.discover import discover_local_loras
from comfyui_column_atlas.models.hashing import HashCache, sha256_bytes
from comfyui_column_atlas.models.matching import ModelMatchContext, UsageInput, resolve_models
from comfyui_column_atlas.pipeline.cache import CacheLayer, OriginalStore
from comfyui_column_atlas.pipeline.errors import EntityIssue, dedupe_sort_issues
from comfyui_column_atlas.pipeline.export import (
    diff_output,
    prune_orphan_media,
    stable_json,
    write_output_atomic,
    write_text_file,
)
from comfyui_column_atlas.pipeline.state import (
    State,
    StateLock,
    load_state,
    save_state,
)
from comfyui_column_atlas.privacy.scan import scan_text
from comfyui_column_atlas.schema.v1 import (
    ArticleDetail,
    ArticlesIndexFile,
    ArticleSummary,
    Author,
    AuthorsFile,
    BaseModelEntry,
    BuildInfo,
    DerivativeInfo,
    Derivatives,
    ImageEntry,
    Issue,
    LoraUsageModel,
    Manifest,
    ManifestFiles,
    ManifestSite,
    ModelsIndexFile,
    PromptEntryModel,
    Report,
    ReportCounts,
    SearchDocument,
    SearchFile,
)
from comfyui_column_atlas.schema.validate import validate_files
from comfyui_column_atlas.sources.base import (
    ColumnSummary,
    ListResult,
    SourceAdapter,
    SourceColumn,
    SourceError,
    SourceImage,
)

FORCE_STAGES = {"metadata", "hash", "civitai", "media", "export"}
DEGRADED_CODES = {
    "SOURCE_LIST_DEGRADED",
    "DETAIL_FETCH_DEGRADED",
    "IMAGE_FETCH_DEGRADED",
    "ARTICLE_UPDATE_DEGRADED",
}


@dataclass
class UpdateOptions:
    offline: bool = False
    skip_fetch: bool = False
    force: set[str] = field(default_factory=set)
    dry_run: bool = False

    def __post_init__(self) -> None:
        unknown = set(self.force) - FORCE_STAGES
        if unknown:
            raise ValueError(f"unknown force stage(s): {', '.join(sorted(unknown))}")


@dataclass
class UpdateOutcome:
    report: dict[str, Any]
    exit_code: int = 0
    dry_run: bool = False
    preview: dict[str, Any] | None = None
    error: str | None = None
    changed_files: list[str] = field(default_factory=list)


@dataclass
class ProcessedImage:
    image_id: str
    ordinal: int
    original_url: str
    width: int | None
    height: int | None
    has_workflow: bool
    parse_status: str
    derivatives: dict[str, Any] | None
    prompt_entries: list[dict[str, Any]]
    raw_usages: list[dict[str, Any]]
    base_models: list[dict[str, Any]]
    parse_warnings: list[str] = field(default_factory=list)


@dataclass
class ProcessedArticle:
    author_uid: str
    author_name: str
    article_id: str
    title: str
    url: str
    published_at: str | None
    updated_at: str | None
    images: list[ProcessedImage]
    preserved_prior: bool = False
    summary: str = ""


def _summary_to_dict(summary: ColumnSummary) -> dict[str, Any]:
    return {
        "author_uid": summary.author_uid,
        "article_id": summary.article_id,
        "title": summary.title,
        "url": summary.url,
        "published_at": summary.published_at,
        "updated_at": summary.updated_at,
        "summary": summary.summary,
        "cover_url": summary.cover_url,
        "fingerprint": summary.fingerprint,
        "author_name": summary.author_name,
    }


def _summary_from_dict(data: dict[str, Any]) -> ColumnSummary:
    return ColumnSummary(
        author_uid=str(data.get("author_uid", "")),
        article_id=str(data.get("article_id", "")),
        title=str(data.get("title", "")),
        url=str(data.get("url", "")),
        published_at=data.get("published_at"),
        updated_at=data.get("updated_at"),
        summary=str(data.get("summary", "") or ""),
        cover_url=data.get("cover_url"),
        fingerprint=str(data.get("fingerprint", "") or ""),
        author_name=str(data.get("author_name", "") or ""),
    )


def _column_to_dict(column: SourceColumn) -> dict[str, Any]:
    return {
        "author_uid": column.author_uid,
        "author_name": column.author_name,
        "article_id": column.article_id,
        "title": column.title,
        "url": column.url,
        "published_at": column.published_at,
        "updated_at": column.updated_at,
        "cover_url": column.cover_url,
        "source_fingerprint": column.source_fingerprint,
        "summary": column.summary,
        "images": [
            {"url": img.url, "ordinal": img.ordinal, "width": img.width, "height": img.height}
            for img in column.images
        ],
    }


def _column_from_dict(data: dict[str, Any]) -> SourceColumn:
    images = [
        SourceImage(
            url=str(img.get("url", "")),
            ordinal=int(img.get("ordinal", i)),
            width=img.get("width"),
            height=img.get("height"),
        )
        for i, img in enumerate(data.get("images", []) or [])
    ]
    return SourceColumn(
        author_uid=str(data.get("author_uid", "")),
        author_name=str(data.get("author_name", "") or ""),
        article_id=str(data.get("article_id", "")),
        title=str(data.get("title", "")),
        url=str(data.get("url", "")),
        published_at=data.get("published_at"),
        updated_at=data.get("updated_at"),
        cover_url=data.get("cover_url"),
        images=images,
        source_fingerprint=str(data.get("source_fingerprint", "")),
        summary=str(data.get("summary", "") or ""),
    )


def _article_sort_key(
    author_uid: str, published_at: str | None, article_id: str
) -> tuple[Any, ...]:
    try:
        numeric_id: tuple[int, int, str] = (0, int(article_id), article_id)
    except ValueError:
        numeric_id = (1, 0, article_id)
    return (published_at or "", numeric_id, author_uid)


def load_prior_articles(output_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    articles_dir = output_dir / "articles"
    if not articles_dir.exists():
        return result
    import json

    for path in sorted(articles_dir.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("author_uid") and data.get("article_id"):
            result[(str(data["author_uid"]), str(data["article_id"]))] = data
    return result


def _prior_image_to_processed(image: dict[str, Any], ordinal: int) -> ProcessedImage:
    raw_usages = []
    for usage in image.get("lora_usages", []) or []:
        raw_usages.append(
            {
                "marker": "",
                "normalized_marker": "",
                "strength_model": usage.get("strength_model"),
                "strength_clip": usage.get("strength_clip"),
                "source_node_id": usage.get("source_node_id", ""),
                "stack_order": usage.get("stack_order", 0),
                "existing_model_key": usage.get("model_key"),
            }
        )
    return ProcessedImage(
        image_id=str(image.get("image_id")),
        ordinal=ordinal,
        original_url=str(image.get("original_url")),
        width=image.get("width"),
        height=image.get("height"),
        has_workflow=bool(image.get("has_workflow")),
        parse_status=str(image.get("parse_status", "no_workflow")),
        derivatives=image.get("derivatives"),
        prompt_entries=[dict(p) for p in image.get("prompt_entries", []) or []],
        raw_usages=raw_usages,
        base_models=[dict(b) for b in image.get("base_models", []) or []],
        parse_warnings=[str(w) for w in image.get("parse_warnings", []) or []],
    )


def _prior_article_to_processed(
    detail: dict[str, Any], *, author_name: str = "", summary: str = ""
) -> ProcessedArticle:
    images: list[ProcessedImage] = []
    ordered = sorted(detail.get("images", []) or [], key=lambda i: i.get("ordinal", 0))
    for index, image in enumerate(ordered):
        images.append(_prior_image_to_processed(image, index))
    return ProcessedArticle(
        author_uid=str(detail.get("author_uid")),
        author_name=author_name,
        article_id=str(detail.get("article_id")),
        title=str(detail.get("title")),
        url=str(detail.get("url")),
        published_at=detail.get("published_at"),
        updated_at=detail.get("updated_at"),
        images=images,
        preserved_prior=True,
        summary=summary,
    )


def _collect_image_size(source: Path | bytes) -> tuple[int | None, int | None]:
    try:
        if isinstance(source, bytes):
            with Image.open(io.BytesIO(source)) as img:
                transposed = ImageOps.exif_transpose(img)
                return transposed.size
        with Image.open(source) as img:
            transposed = ImageOps.exif_transpose(img)
            return transposed.size
    except Exception:
        return None, None


class AtlasPipeline:
    def __init__(
        self,
        *,
        config: AppConfig,
        paths: ResolvedPaths,
        site_dir: Path,
        source: SourceAdapter | None = None,
        civitai_client: CivitaiClient | None = None,
        env: Mapping[str, str] | None = None,
        now: datetime | None = None,
    ) -> None:
        self.config = config
        self.paths = paths
        self.site_dir = site_dir
        self.source = source
        self.civitai_client = civitai_client
        self.env = os.environ if env is None else env
        self.now = now or datetime.now(UTC)
        self._issues: list[dict[str, Any]] = []
        self._images_failed = 0
        self._excluded = 0
        self._media_would_render: set[str] = set()
        self._rendered_media: list[Path] = []
        self._degraded = False

    # ------------------------------------------------------------------ helpers
    def _add_issue(
        self,
        *,
        scope: str,
        code: str,
        retryable: bool = False,
        author_uid: str | None = None,
        article_id: str | None = None,
        image_id: str | None = None,
        model_key: str | None = None,
    ) -> None:
        issue = EntityIssue(
            scope=scope,
            code=code,
            retryable=retryable,
            author_uid=author_uid,
            article_id=article_id,
            image_id=image_id,
            model_key=model_key,
        ).to_dict()
        self._issues.append(issue)
        if code in DEGRADED_CODES:
            self._degraded = True

    # ------------------------------------------------------------------- updates
    def run_update(self, options: UpdateOptions | None = None) -> UpdateOutcome:
        options = options or UpdateOptions()
        prior_state = load_state(self.paths.state_dir)
        prev_articles = load_prior_articles(self.paths.output_dir)
        cache = CacheLayer(self.paths.cache_dir, PARSER_VERSION)

        lock_cm = nullcontext() if options.dry_run else StateLock(self.paths.cache_dir)
        with lock_cm:
            if not options.dry_run:
                # Output and public media directories are created only when a
                # valid bundle is actually exported, so a failed first build
                # writes nothing publishable.
                for directory in (
                    self.paths.state_dir,
                    self.paths.cache_dir,
                    self.paths.originals_dir,
                    self.paths.logs_dir,
                ):
                    directory.mkdir(parents=True, exist_ok=True)
            outcome = self._run_locked(
                options=options,
                state=prior_state,
                prev_articles=prev_articles,
                cache=cache,
            )
        return outcome

    def _run_locked(
        self,
        *,
        options: UpdateOptions,
        state: State,
        prev_articles: dict[tuple[str, str], dict[str, Any]],
        cache: CacheLayer,
    ) -> UpdateOutcome:
        paths = self.paths
        config = self.config
        local_mode = bool(getattr(self.source, "is_local", False))
        source_uids = [str(u) for u in (getattr(self.source, "uids", None) or []) if str(u).strip()]
        uids = source_uids or list(config.sources.bilibili.uids)
        online_bilibili = local_mode or (not options.offline and not options.skip_fetch)
        online_any = not options.offline

        originals = OriginalStore(paths.cache_dir, paths.originals_dir)
        hash_cache = HashCache(paths.cache_dir / "hash_cache.json")

        owned_civitai: CivitaiClient | None = None
        civitai_client = self.civitai_client
        if (
            civitai_client is None
            and config.models.civitai_base_url
            and config.update.civitai_query_enabled
            and online_any
        ):
            token = self.env.get(config.models.civitai_token_env) or None
            owned_civitai = CivitaiClient(config.models.civitai_base_url, token=token)
            civitai_client = owned_civitai

        try:
            published: dict[tuple[str, str], ProcessedArticle] = {}
            column_state_entries: dict[str, dict[str, Any]] = {}
            processed_uids: list[str] = []

            if not uids:
                self._add_issue(scope="config", code="NO_UIDS_CONFIGURED")

            for uid in uids:
                try:
                    list_result = self._refresh_list(
                        uid,
                        state=state,
                        cache=cache,
                        online_bilibili=online_bilibili,
                        dry_run=options.dry_run,
                    )
                except SourceError as exc:
                    self._add_issue(
                        scope="uid", code=exc.code, retryable=exc.retryable, author_uid=uid
                    )
                    self._preserve_uid_articles(uid, prev_articles, published, state)
                    continue
                except Exception:
                    self._add_issue(
                        scope="uid", code="UID_UPDATE_FAILED", retryable=True, author_uid=uid
                    )
                    self._preserve_uid_articles(uid, prev_articles, published, state)
                    continue

                processed_uids.append(uid)
                # Fresh successful list replaces this UID's column state; degraded cached list keeps entries.
                fresh = not list_result.from_cache
                for summary in list_result.items:
                    try:
                        article, state_entry = self._process_article(
                            uid=uid,
                            summary=summary,
                            state=state,
                            prev_articles=prev_articles,
                            cache=cache,
                            originals=originals,
                            options=options,
                            online_bilibili=online_bilibili,
                            online_any=online_any,
                        )
                    except Exception:
                        self._add_issue(
                            scope="article",
                            code="ARTICLE_PROCESS_FAILED",
                            retryable=True,
                            author_uid=uid,
                            article_id=summary.article_id,
                        )
                        prior = prev_articles.get((uid, summary.article_id))
                        if prior:
                            published[(uid, summary.article_id)] = _prior_article_to_processed(
                                prior, author_name=summary.author_name, summary=summary.summary
                            )
                            if (uid, summary.article_id) in state.columns:
                                column_state_entries[state.column_key(uid, summary.article_id)] = (
                                    state.columns[state.column_key(uid, summary.article_id)]
                                )
                        continue
                    if state_entry is not None:
                        column_state_entries[state.column_key(uid, summary.article_id)] = (
                            state_entry
                        )
                    if article is not None:
                        published[(uid, summary.article_id)] = article
                if fresh:
                    prefix = f"{uid}:"
                    for key in list(state.columns):
                        if key.startswith(prefix) and key not in column_state_entries:
                            state.columns.pop(key, None)
                # merge this UID's entries into public state columns
                for key, entry in column_state_entries.items():
                    if key.startswith(f"{uid}:"):
                        state.columns[key] = entry

            # Model resolution
            prev_key_to_norm: dict[str, str] = {}
            for norm, rec in state.models.items():
                if isinstance(rec, dict) and isinstance(rec.get("model_key"), str):
                    prev_key_to_norm[rec["model_key"]] = norm

            usage_inputs: list[UsageInput] = []
            image_usage_refs: list[tuple[ProcessedImage, list[dict[str, Any]]]] = []
            for art in published.values():
                for img in art.images:
                    resolved_raw: list[dict[str, Any]] = []
                    for ru in img.raw_usages:
                        existing_key = ru.get("existing_model_key")
                        if existing_key:
                            norm = prev_key_to_norm.get(str(existing_key))
                            if norm is None:
                                rec = state.models.get(str(existing_key), {})
                                norm = normalize_marker(str(rec.get("marker", existing_key)))
                            rec = state.models.get(norm, {})
                            marker = str(rec.get("marker") or ru.get("marker") or norm)
                            normalized = normalize_marker(marker)
                        else:
                            marker = str(ru.get("marker", ""))
                            normalized = str(
                                ru.get("normalized_marker") or normalize_marker(marker)
                            )
                        if not normalized:
                            continue
                        raw = {**ru, "marker": marker, "normalized_marker": normalized}
                        resolved_raw.append(raw)
                        usage_inputs.append(
                            UsageInput(
                                marker=marker,
                                normalized_marker=normalized,
                                author_uid=art.author_uid,
                                article_id=art.article_id,
                                image_id=img.image_id,
                                image_ordinal=img.ordinal,
                                stack_order=int(ru.get("stack_order", 0) or 0),
                                strength_model=ru.get("strength_model"),
                                strength_clip=ru.get("strength_clip"),
                            )
                        )
                    image_usage_refs.append((img, resolved_raw))

            # Local model scan
            lora_resolution = resolve_lora_dirs(config)
            for issue in lora_resolution.issues:
                self._add_issue(
                    scope=issue.get("scope", "config"), code=issue["code"], retryable=False
                )
            discovery = discover_local_loras(lora_resolution.dirs)
            if discovery.scan_available:
                for issue in discovery.issues:
                    self._add_issue(
                        scope=issue.get("scope", "config"), code=issue["code"], retryable=False
                    )

            model_ctx = ModelMatchContext(
                scan_available=discovery.scan_available,
                discovery=discovery,
                hash_cache=hash_cache,
                civitai_client=civitai_client,
                civitai_base_url=config.models.civitai_base_url,
                civitai_query_enabled=config.update.civitai_query_enabled,
                civitai_negative_ttl_days=config.models.civitai_negative_ttl_days,
                offline=not online_any,
                force_hash="hash" in options.force,
                force_civitai="civitai" in options.force,
                today=self.now.astimezone(UTC).date(),
                name_overrides=config.models.name_overrides,
            )
            resolution = resolve_models(
                usage_inputs,
                dict(state.models),
                dict(state.aliases),
                model_ctx,
            )
            self.state_marker_lookup = {
                model.model_key: model.marker for model in resolution.models
            }
            for issue in resolution.issues:
                self._issues.append(issue)
            key_by_norm = {norm: rec["model_key"] for norm, rec in resolution.state_models.items()}
            for img, raw_list in image_usage_refs:
                public_usages: list[LoraUsageModel] = []
                for ru in raw_list:
                    norm = ru["normalized_marker"]
                    model_key = key_by_norm.get(norm)
                    if not model_key:
                        continue
                    public_usages.append(
                        LoraUsageModel(
                            model_key=model_key,
                            enabled=True,
                            stack_order=int(ru.get("stack_order", 0) or 0),
                            strength_model=ru.get("strength_model"),
                            strength_clip=ru.get("strength_clip"),
                            source_node_id=str(ru.get("source_node_id", "") or ""),
                        )
                    )
                img.raw_usages = public_usages  # type: ignore[assignment]

            state.models = resolution.state_models
            state.aliases = resolution.aliases
            state.adapter_versions = {
                str(getattr(self.source, "source_id", "bilibili") or "bilibili"): (
                    getattr(self.source, "version", "") if self.source else ""
                ),
                "parser": PARSER_VERSION,
                "media": MEDIA_VERSION,
            }

            # ---------------------------------------------------------- build data
            ordered_articles = sorted(
                published.values(),
                key=lambda a: _article_sort_key(a.author_uid, a.published_at, a.article_id),
                reverse=True,
            )
            author_names: dict[str, str] = {}
            for art in ordered_articles:
                if art.author_name:
                    author_names[art.author_uid] = art.author_name
            for uid in uids:
                if uid not in author_names:
                    snap = state.list_snapshots.get(uid, [])
                    for item in snap:
                        if item.get("author_name"):
                            author_names[uid] = str(item["author_name"])
                            break

            authors = [
                Author(
                    uid=uid,
                    name=author_names.get(uid) or f"UID {uid}",
                    profile_url=f"https://space.bilibili.com/{uid}",
                    avatar_url=None,
                )
                for uid in sorted({a.author_uid for a in ordered_articles})
            ]

            files: dict[str, str] = {}
            summaries: list[ArticleSummary] = []
            for art in ordered_articles:
                detail = self._build_detail(art)
                detail_dict = detail.model_dump(mode="json")
                rel = f"articles/{art.author_uid}/{art.article_id}.json"
                files[rel] = stable_json(detail_dict)
                cover = next(
                    (i for i in detail.images if i.image_id == detail.cover_image_id), None
                )
                thumb = cover.derivatives.thumbnail if cover and cover.derivatives else None
                preview = cover.derivatives.preview if cover and cover.derivatives else None
                summaries.append(
                    ArticleSummary(
                        article_id=art.article_id,
                        author_uid=art.author_uid,
                        title=art.title,
                        url=art.url,
                        published_at=art.published_at,
                        updated_at=art.updated_at,
                        cover_image_id=detail.cover_image_id,
                        workflow_image_count=detail.workflow_image_count,
                        image_count=detail.image_count,
                        thumbnail=thumb,
                        preview=preview,
                    )
                )

            issues_final = dedupe_sort_issues(self._issues + resolution.issues)
            counts = ReportCounts(
                articles_published=len(ordered_articles),
                articles_excluded_without_workflow=self._excluded,
                images_total=sum(a.image_count for a in summaries),
                images_failed=self._images_failed,
                models_total=resolution.counts["models_total"],
                models_not_checked=resolution.counts["models_not_checked"],
            )

            if not ordered_articles:
                status = "failed"
            elif self._degraded:
                status = "degraded"
            elif issues_final:
                status = "partial"
            else:
                status = "complete"

            report = Report(
                status=status,  # type: ignore[arg-type]
                counts=counts,
                issues=[Issue.model_validate(i) for i in issues_final],
            )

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
                    article_files=[
                        f"articles/{s.author_uid}/{s.article_id}.json" for s in summaries
                    ],
                ),
            )
            files["manifest.json"] = stable_json(manifest.model_dump(mode="json"))
            files["authors.json"] = stable_json(
                AuthorsFile(authors=authors).model_dump(mode="json")
            )
            files["articles.index.json"] = stable_json(
                ArticlesIndexFile(articles=summaries).model_dump(mode="json")
            )
            files["models.index.json"] = stable_json(
                ModelsIndexFile(models=resolution.models).model_dump(mode="json")
            )
            files["report.json"] = stable_json(report.model_dump(mode="json"))
            for locale in config.site.locales:
                docs = self._build_search_docs(ordered_articles, authors, locale)
                files[f"search/{locale}.json"] = stable_json(
                    SearchFile(locale=locale, documents=docs).model_dump(mode="json")
                )

            # Validation + privacy before writing anything.
            validation = validate_files(
                files,
                media_root=paths.media_dir,
                check_media=not options.dry_run,
            )
            if not validation.ok:
                return UpdateOutcome(
                    report=report.model_dump(mode="json"),
                    exit_code=2,
                    dry_run=options.dry_run,
                    error="validation failed: " + "; ".join(validation.errors[:5]),
                )
            privacy_findings: list[str] = []
            for rel, text in sorted(files.items()):
                for rule, _line in scan_text(
                    text,
                    forbidden_strings=config.privacy.forbidden_strings,
                    env=self.env,
                ):
                    privacy_findings.append(f"{rel}:{rule}")
            if not options.dry_run:
                referenced = self._collect_referenced_media(files)
                for rel in sorted(referenced):
                    actual = paths.media_dir / rel[len("media/") :]
                    if actual.exists():
                        for finding in image_metadata_findings(actual):
                            privacy_findings.append(f"{rel}:{finding}")
            if privacy_findings:
                return UpdateOutcome(
                    report=report.model_dump(mode="json"),
                    exit_code=2,
                    dry_run=options.dry_run,
                    error="privacy scan failed: " + ", ".join(sorted(set(privacy_findings))[:8]),
                )

            if options.dry_run:
                diff = diff_output(paths.output_dir, files)
                preview = {
                    "status": status,
                    "counts": counts.model_dump(mode="json"),
                    "issues": issues_final,
                    "changed_files": diff.changed,
                    "deleted_files": diff.deleted,
                    "media_would_render": sorted(self._media_would_render),
                }
                exit_code = 1 if status == "failed" else 0
                return UpdateOutcome(
                    report=report.model_dump(mode="json"),
                    exit_code=exit_code,
                    dry_run=True,
                    preview=preview,
                    changed_files=diff.changed,
                )

            if status == "failed":
                self._cleanup_failed_media(prev_articles)
                return UpdateOutcome(
                    report=report.model_dump(mode="json"),
                    exit_code=1,
                    error="no valid workflow data; existing output was left untouched",
                )

            export_result = write_output_atomic(paths.output_dir, files)
            referenced_media = self._collect_referenced_media(files)
            prune_orphan_media(paths.media_dir, referenced_media)
            cache.save()
            originals.save()
            hash_cache.save()
            save_state(paths.state_dir, state, state.adapter_versions)
            build_info = BuildInfo(
                generated_at=self.now.astimezone(UTC).isoformat(),
                template_version=TEMPLATE_VERSION,
            )
            write_text_file(
                self.site_dir / "build-info.json", stable_json(build_info.model_dump(mode="json"))
            )

            exit_code = 0
            if config.update.strict_mode and status in ("partial", "degraded"):
                exit_code = 1
            return UpdateOutcome(
                report=report.model_dump(mode="json"),
                exit_code=exit_code,
                dry_run=False,
                changed_files=export_result.changed,
            )
        finally:
            if owned_civitai is not None:
                owned_civitai.close()

    # ------------------------------------------------------------------- stages
    def _refresh_list(
        self,
        uid: str,
        *,
        state: State,
        cache: CacheLayer,
        online_bilibili: bool,
        dry_run: bool,
    ) -> ListResult:
        fetch_error: SourceError | None = None
        if online_bilibili:
            if self.source is None:
                fetch_error = SourceError("SOURCE_NOT_CONFIGURED", retryable=False)
            else:
                try:
                    result = self.source.list_columns(uid)
                except SourceError as exc:
                    fetch_error = exc
                else:
                    payload = {
                        "adapter_version": getattr(self.source, "version", ""),
                        "items": [_summary_to_dict(s) for s in result.items],
                    }
                    if not dry_run:
                        cache.http.write_list(uid, payload)
                        state.list_snapshots[uid] = payload["items"]
                    return result

        cached = cache.http.read_list(uid)
        items: list[ColumnSummary] | None = None
        if cached and isinstance(cached.get("items"), list):
            items = [_summary_from_dict(i) for i in cached["items"] if isinstance(i, dict)]
        elif isinstance(state.list_snapshots.get(uid), list):
            items = [
                _summary_from_dict(i) for i in state.list_snapshots[uid] if isinstance(i, dict)
            ]
        if items is not None:
            if online_bilibili and fetch_error is not None:
                self._add_issue(
                    scope="uid",
                    code="SOURCE_LIST_DEGRADED",
                    retryable=fetch_error.retryable,
                    author_uid=uid,
                )
            return ListResult(uid=uid, items=items, from_cache=True)
        if fetch_error is not None:
            raise fetch_error
        raise SourceError(
            "SOURCE_LIST_UNAVAILABLE",
            retryable=True,
        )

    def _preserve_uid_articles(
        self,
        uid: str,
        prev_articles: dict[tuple[str, str], dict[str, Any]],
        published: dict[tuple[str, str], ProcessedArticle],
        state: State,
    ) -> None:
        snap = state.list_snapshots.get(uid, [])
        snap_by_id = {str(i.get("article_id")): i for i in snap if isinstance(i, dict)}
        for (a_uid, aid), detail in sorted(prev_articles.items()):
            if a_uid != uid:
                continue
            summary = snap_by_id.get(aid, {})
            published[(uid, aid)] = _prior_article_to_processed(
                detail,
                author_name=str(summary.get("author_name", "") or ""),
                summary=str(summary.get("summary", "") or ""),
            )

    def _process_article(
        self,
        *,
        uid: str,
        summary: ColumnSummary,
        state: State,
        prev_articles: dict[tuple[str, str], dict[str, Any]],
        cache: CacheLayer,
        originals: OriginalStore,
        options: UpdateOptions,
        online_bilibili: bool,
        online_any: bool,
    ) -> tuple[ProcessedArticle | None, dict[str, Any] | None]:
        aid = summary.article_id
        prior_detail = prev_articles.get((uid, aid))
        cached_http = cache.http.read_detail(uid, aid)
        column: SourceColumn | None = None
        used_degraded_fetch = False

        if online_bilibili:
            cache_fresh = (
                isinstance(cached_http, dict)
                and cached_http.get("adapter_version") == getattr(self.source, "version", "")
                and summary.fingerprint
                and cached_http.get("summary_fingerprint") == summary.fingerprint
                and isinstance(cached_http.get("column"), dict)
            )
            if cache_fresh:
                column = _column_from_dict(cached_http["column"])
            else:
                fetch_exc: SourceError | None = None
                if self.source is None:
                    fetch_exc = SourceError("SOURCE_NOT_CONFIGURED", retryable=False)
                else:
                    try:
                        column = self.source.fetch_column(uid, aid, summary)
                    except SourceError as exc:
                        fetch_exc = exc
                if column is not None:
                    if not options.dry_run:
                        cache.http.write_detail(
                            uid,
                            aid,
                            {
                                "adapter_version": getattr(self.source, "version", ""),
                                "summary_fingerprint": summary.fingerprint,
                                "column": _column_to_dict(column),
                            },
                        )
                else:
                    if isinstance(cached_http, dict) and isinstance(
                        cached_http.get("column"), dict
                    ):
                        column = _column_from_dict(cached_http["column"])
                        used_degraded_fetch = True
                    elif prior_detail is not None:
                        self._add_issue(
                            scope="article",
                            code="DETAIL_FETCH_DEGRADED",
                            retryable=bool(fetch_exc.retryable) if fetch_exc else True,
                            author_uid=uid,
                            article_id=aid,
                        )
                        state_entry = state.columns.get(state.column_key(uid, aid))
                        return (
                            _prior_article_to_processed(
                                prior_detail,
                                author_name=summary.author_name,
                                summary=summary.summary,
                            ),
                            dict(state_entry) if state_entry else None,
                        )
                    else:
                        code = fetch_exc.code if fetch_exc else "ARTICLE_FETCH_FAILED"
                        retryable = fetch_exc.retryable if fetch_exc else True
                        self._add_issue(
                            scope="article",
                            code=code,
                            retryable=retryable,
                            author_uid=uid,
                            article_id=aid,
                        )
                        return None, None
        else:
            if isinstance(cached_http, dict) and isinstance(cached_http.get("column"), dict):
                column = _column_from_dict(cached_http["column"])
            elif prior_detail is not None:
                state_entry = state.columns.get(state.column_key(uid, aid))
                return (
                    _prior_article_to_processed(
                        prior_detail, author_name=summary.author_name, summary=summary.summary
                    ),
                    dict(state_entry) if state_entry else None,
                )
            else:
                self._add_issue(
                    scope="article",
                    code="DETAIL_UNAVAILABLE",
                    retryable=True,
                    author_uid=uid,
                    article_id=aid,
                )
                return None, None

        if used_degraded_fetch:
            self._add_issue(
                scope="article",
                code="DETAIL_FETCH_DEGRADED",
                retryable=True,
                author_uid=uid,
                article_id=aid,
            )

        assert column is not None
        prior_images_by_url: dict[str, dict[str, Any]] = {}
        if prior_detail:
            for pimg in prior_detail.get("images", []) or []:
                if isinstance(pimg, dict) and pimg.get("original_url"):
                    prior_images_by_url[str(pimg["original_url"])] = pimg

        processed_images: list[ProcessedImage] = []
        used_ids: set[str] = set()
        for src_img in sorted(column.images, key=lambda i: i.ordinal):
            prior_img = prior_images_by_url.get(src_img.url)
            processed = self._process_image(
                uid=uid,
                aid=aid,
                src_img=src_img,
                ordinal=len(processed_images),
                prior_image=prior_img,
                cache=cache,
                originals=originals,
                options=options,
                online_bilibili=online_bilibili,
                online_any=online_any,
            )
            if processed is None:
                continue
            base_id = processed.image_id
            counter = 2
            while processed.image_id in used_ids:
                processed.image_id = f"{base_id}_{counter}"
                counter += 1
            used_ids.add(processed.image_id)
            processed.ordinal = len(processed_images)
            processed_images.append(processed)

        workflow_count = sum(1 for img in processed_images if img.has_workflow)
        author_name = column.author_name or summary.author_name
        if workflow_count == 0:
            if prior_detail and int(prior_detail.get("workflow_image_count", 0) or 0) > 0:
                self._add_issue(
                    scope="article",
                    code="ARTICLE_UPDATE_DEGRADED",
                    retryable=True,
                    author_uid=uid,
                    article_id=aid,
                )
                state_entry = state.columns.get(state.column_key(uid, aid))
                return (
                    _prior_article_to_processed(
                        prior_detail, author_name=author_name, summary=column.summary
                    ),
                    dict(state_entry) if state_entry else None,
                )
            self._excluded += 1
            entry = {
                "status": "excluded",
                "source_hash": column.source_fingerprint,
                "title": column.title,
                "url": column.url,
                "published_at": column.published_at,
                "updated_at": column.updated_at,
                "image_count": len(column.images),
                "valid_image_count": 0,
            }
            return None, entry

        article = ProcessedArticle(
            author_uid=uid,
            author_name=author_name,
            article_id=aid,
            title=column.title,
            url=column.url,
            published_at=column.published_at,
            updated_at=column.updated_at,
            images=processed_images,
            summary=column.summary,
        )
        entry = {
            "status": "published",
            "source_hash": column.source_fingerprint,
            "title": column.title,
            "url": column.url,
            "published_at": column.published_at,
            "updated_at": column.updated_at,
            "image_count": len(processed_images),
            "valid_image_count": workflow_count,
        }
        return article, entry

    def _process_image(
        self,
        *,
        uid: str,
        aid: str,
        src_img: SourceImage,
        ordinal: int,
        prior_image: dict[str, Any] | None,
        cache: CacheLayer,
        originals: OriginalStore,
        options: UpdateOptions,
        online_bilibili: bool,
        online_any: bool,
    ) -> ProcessedImage | None:
        url = src_img.url
        original_path: Path | None = None
        original_bytes: bytes | None = None
        sha: str | None = None
        fetch_failed_code: str | None = None
        fetch_retryable = True

        existing = originals.get_existing(url)
        if existing is not None:
            original_path, sha = existing
        elif online_bilibili:
            if self.source is not None:
                try:
                    data = self.source.fetch_image(url)
                except SourceError as exc:
                    fetch_failed_code = exc.code
                    fetch_retryable = exc.retryable
                except Exception:
                    fetch_failed_code = "IMAGE_FETCH_FAILED"
                else:
                    if options.dry_run:
                        original_bytes = data
                        sha = sha256_bytes(data)
                    else:
                        original_path, sha = originals.store_bytes(url, data)
            else:
                fetch_failed_code = "SOURCE_NOT_CONFIGURED"
        else:
            fetch_failed_code = "IMAGE_UNAVAILABLE"

        if sha is None:
            if prior_image is not None:
                if online_bilibili:
                    self._add_issue(
                        scope="image",
                        code="IMAGE_FETCH_DEGRADED",
                        retryable=True,
                        author_uid=uid,
                        article_id=aid,
                        image_id=str(prior_image.get("image_id", "")),
                    )
                img = _prior_image_to_processed(prior_image, ordinal)
                return img
            provisional_id = f"img_unknown_{ordinal:03d}"
            self._add_issue(
                scope="image",
                code=fetch_failed_code or "IMAGE_FETCH_FAILED",
                retryable=fetch_retryable,
                author_uid=uid,
                article_id=aid,
                image_id=provisional_id,
            )
            self._images_failed += 1
            return None

        image_id = f"img_{sha[:12]}"
        parse_entry = None if "metadata" in options.force else cache.metadata.get(sha)
        if parse_entry is None:
            parse_source: Path | bytes = (
                original_path if original_path is not None else (original_bytes or b"")
            )
            parse_entry = self._parse_original(parse_source)
            cache.metadata.put(sha, parse_entry)

        width = parse_entry.get("width")
        height = parse_entry.get("height")
        if width is None or height is None:
            width = width or src_img.width
            height = height or src_img.height

        parse_status = str(parse_entry.get("parse_status", "no_workflow"))
        warnings = [str(w) for w in parse_entry.get("warnings", [])]
        if parse_status == "malformed_json":
            self._add_issue(
                scope="image",
                code="METADATA_PARSE_FAILED",
                retryable=True,
                author_uid=uid,
                article_id=aid,
                image_id=image_id,
            )
            self._images_failed += 1
        elif parse_status == "corrupt":
            self._add_issue(
                scope="image",
                code="CORRUPT_IMAGE",
                retryable=True,
                author_uid=uid,
                article_id=aid,
                image_id=image_id,
            )
            self._images_failed += 1
        elif parse_status == "unsupported":
            self._add_issue(
                scope="image",
                code="UNSUPPORTED_IMAGE_FORMAT",
                retryable=False,
                author_uid=uid,
                article_id=aid,
                image_id=image_id,
            )
            self._images_failed += 1

        derivatives = self._ensure_derivatives(
            image_id=image_id,
            sha=sha,
            original_path=original_path,
            original_bytes=original_bytes,
            width=width,
            height=height,
            cache=cache,
            options=options,
            uid=uid,
            aid=aid,
        )

        return ProcessedImage(
            image_id=image_id,
            ordinal=ordinal,
            original_url=url,
            width=width,
            height=height,
            has_workflow=parse_status == "ok" and bool(parse_entry.get("prompt_entries")),
            parse_status=parse_status,
            derivatives=derivatives,
            prompt_entries=[dict(p) for p in parse_entry.get("prompt_entries", [])],
            raw_usages=[dict(u) for u in parse_entry.get("lora_usages", [])],
            base_models=[dict(b) for b in parse_entry.get("base_models", [])],
            parse_warnings=warnings,
        )

    def _parse_original(self, source: Path | bytes) -> dict[str, Any]:
        meta = extract_image_metadata(source)
        width, height = _collect_image_size(source)
        warnings: list[str] = []
        prompt_entries: list[dict[str, Any]] = []
        lora_usages: list[dict[str, Any]] = []
        base_models: list[dict[str, Any]] = []
        if meta.status == "ok":
            graph = normalize_workflow(meta.prompt, meta.workflow)
            prompts = extract_prompts(graph)
            loras = extract_loras(graph)
            prompt_entries = [
                {"role": p.role, "text": p.text, "source_node_id": p.source_node_id}
                for p in prompts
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
                warnings.append(warning.get("code", "GRAPH_WARNING"))
            for warning in meta.warnings:
                warnings.append(warning.get("code", "METADATA_WARNING"))
            if prompt_entries:
                parse_status = "ok"
            else:
                parse_status = "no_prompt_entries"
                warnings.append("NO_PROMPT_ENTRIES")
        elif meta.status == "malformed":
            parse_status = "malformed_json"
            warnings.append("MALFORMED_PROMPT_JSON")
        elif meta.status == "unsupported":
            parse_status = "unsupported"
            warnings.append("UNSUPPORTED_IMAGE_FORMAT")
        elif meta.status == "corrupt":
            parse_status = "corrupt"
            warnings.append("CORRUPT_IMAGE")
        else:
            parse_status = "no_workflow"
            for warning in meta.warnings:
                warnings.append(warning.get("code", "METADATA_WARNING"))
        # de-duplicate warnings preserving order
        seen: set[str] = set()
        unique_warnings = []
        for w in warnings:
            if w not in seen:
                seen.add(w)
                unique_warnings.append(w)
        return {
            "parse_status": parse_status,
            "width": width,
            "height": height,
            "warnings": unique_warnings,
            "prompt_entries": prompt_entries,
            "lora_usages": lora_usages,
            "base_models": base_models,
        }

    def _ensure_derivatives(
        self,
        *,
        image_id: str,
        sha: str,
        original_path: Path | None,
        original_bytes: bytes | None,
        width: int | None,
        height: int | None,
        cache: CacheLayer,
        options: UpdateOptions,
        uid: str,
        aid: str,
    ) -> dict[str, Any] | None:
        cfg = self.config.media
        key = derivative_cache_key(
            sha, cfg.thumbnail_max_width, cfg.preview_max_width, cfg.webp_quality
        )
        if original_path is None and original_bytes is None:
            return None
        if width is None or height is None:
            width, height = _collect_image_size(
                original_path if original_path is not None else (original_bytes or b"")
            )
        if not width or not height:
            return None
        cached = cache.media.get(image_id)
        if (
            "media" not in options.force
            and isinstance(cached, dict)
            and cached.get("key") == key
            and isinstance(cached.get("thumbnail"), dict)
            and isinstance(cached.get("preview"), dict)
        ):
            thumb_path = self.paths.media_dir / cached["thumbnail"]["path"][len("media/") :]
            prev_path = self.paths.media_dir / cached["preview"]["path"][len("media/") :]
            if thumb_path.exists() and prev_path.exists():
                return {"thumbnail": cached["thumbnail"], "preview": cached["preview"]}

        self._media_would_render.add(image_id)
        if options.dry_run:
            thumb_w = min(width, cfg.thumbnail_max_width)
            thumb_h = max(1, round(height * thumb_w / width))
            prev_w = min(width, cfg.preview_max_width)
            prev_h = max(1, round(height * prev_w / width))
            return {
                "thumbnail": {
                    "path": f"media/thumb/{image_id}.webp",
                    "width": thumb_w,
                    "height": thumb_h,
                },
                "preview": {
                    "path": f"media/preview/{image_id}.webp",
                    "width": prev_w,
                    "height": prev_h,
                },
            }
        try:
            if original_path is not None:
                rendered = render_derivatives(
                    original_path,
                    image_id=image_id,
                    thumb_dir=self.paths.thumb_dir,
                    preview_dir=self.paths.preview_dir,
                    thumbnail_max_width=cfg.thumbnail_max_width,
                    preview_max_width=cfg.preview_max_width,
                    webp_quality=cfg.webp_quality,
                )
            else:
                assert original_bytes is not None
                rendered = self._render_bytes_derivatives(original_bytes, image_id=image_id)
        except MediaError:
            self._add_issue(
                scope="image",
                code="MEDIA_RENDER_FAILED",
                retryable=True,
                author_uid=uid,
                article_id=aid,
                image_id=image_id,
            )
            return None
        for rel_path in (rendered.thumbnail.path, rendered.preview.path):
            self._rendered_media.append(self.paths.media_dir / rel_path[len("media/") :])
        derivatives = {
            "thumbnail": {
                "path": rendered.thumbnail.path,
                "width": rendered.thumbnail.width,
                "height": rendered.thumbnail.height,
            },
            "preview": {
                "path": rendered.preview.path,
                "width": rendered.preview.width,
                "height": rendered.preview.height,
            },
        }
        cache.media.put(
            image_id,
            {
                "key": key,
                "thumbnail": derivatives["thumbnail"],
                "preview": derivatives["preview"],
            },
        )
        return derivatives

    def _render_bytes_derivatives(self, data: bytes, *, image_id: str):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "original.img"
            original.write_bytes(data)
            return render_derivatives(
                original,
                image_id=image_id,
                thumb_dir=self.paths.thumb_dir,
                preview_dir=self.paths.preview_dir,
                thumbnail_max_width=self.config.media.thumbnail_max_width,
                preview_max_width=self.config.media.preview_max_width,
                webp_quality=self.config.media.webp_quality,
            )

    # ------------------------------------------------------------- final assembly
    def _build_detail(self, art: ProcessedArticle) -> ArticleDetail:
        images: list[ImageEntry] = []
        for img in art.images:
            prompt_entries: list[PromptEntryModel] = []
            for p in img.prompt_entries:
                prompt_entries.append(
                    PromptEntryModel(
                        role=p.get("role", "positive"),
                        text=str(p.get("text", "")),
                        source_node_id=str(p.get("source_node_id", "")),
                    )
                )
            lora_usages: list[LoraUsageModel] = []
            for u in img.raw_usages:
                if isinstance(u, LoraUsageModel):
                    lora_usages.append(u)
                elif isinstance(u, dict):
                    lora_usages.append(LoraUsageModel.model_validate(u))
            base_models = [
                BaseModelEntry(kind=str(b.get("kind", "")), name=str(b.get("name", "")))
                for b in img.base_models
            ]
            derivatives = None
            if img.derivatives:
                thumb = img.derivatives.get("thumbnail")
                preview = img.derivatives.get("preview")
                derivatives = Derivatives(
                    thumbnail=DerivativeInfo.model_validate(thumb) if thumb else None,
                    preview=DerivativeInfo.model_validate(preview) if preview else None,
                )
            images.append(
                ImageEntry(
                    image_id=img.image_id,
                    ordinal=img.ordinal,
                    original_url=img.original_url,
                    width=img.width,
                    height=img.height,
                    has_workflow=img.has_workflow,
                    parse_status=img.parse_status,
                    derivatives=derivatives,
                    prompt_entries=prompt_entries,
                    lora_usages=lora_usages,
                    base_models=base_models,
                )
            )
        images.sort(key=lambda i: i.ordinal)
        for i, image in enumerate(images):
            image.ordinal = i
        return ArticleDetail(
            article_id=art.article_id,
            author_uid=art.author_uid,
            title=art.title,
            url=art.url,
            published_at=art.published_at,
            updated_at=art.updated_at,
            cover_image_id=images[0].image_id if images else None,
            workflow_image_count=sum(1 for i in images if i.has_workflow),
            image_count=len(images),
            images=images,
        )

    def _build_search_docs(
        self,
        articles: list[ProcessedArticle],
        authors: list[Author],
        locale: str,
    ) -> list[SearchDocument]:
        author_names = {a.uid: a.name for a in authors}
        docs: list[SearchDocument] = []
        for art in articles:
            detail = self._build_detail(art)
            markers: list[str] = []
            base_names: list[str] = []
            prompt_chunks: list[str] = []
            for image in detail.images:
                for usage in image.lora_usages:
                    rec = self.state_marker_lookup.get(usage.model_key)
                    if rec and rec not in markers:
                        markers.append(rec)
                for b in image.base_models:
                    if b.name not in base_names:
                        base_names.append(b.name)
                for p in image.prompt_entries:
                    if p.text:
                        prompt_chunks.append(p.text[:400])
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
            if detail.images:
                cover = next(
                    (i for i in detail.images if i.image_id == detail.cover_image_id),
                    detail.images[0],
                )
                if cover.derivatives and cover.derivatives.thumbnail:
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

    def _collect_referenced_media(self, files: dict[str, str]) -> set[str]:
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

    def _cleanup_failed_media(self, prev_articles: dict[tuple[str, str], dict[str, Any]]) -> None:
        """Remove derivatives rendered during a failed run unless prior data references them."""
        referenced: set[str] = set()
        for detail in prev_articles.values():
            for image in detail.get("images", []) or []:
                deriv = image.get("derivatives") if isinstance(image, dict) else None
                if not isinstance(deriv, dict):
                    continue
                for kind in ("thumbnail", "preview"):
                    info = deriv.get(kind)
                    if isinstance(info, dict) and isinstance(info.get("path"), str):
                        referenced.add(info["path"])
        for path in self._rendered_media:
            try:
                rel = "media/" + path.relative_to(self.paths.media_dir).as_posix()
            except ValueError:
                continue
            if rel not in referenced and path.exists():
                path.unlink(missing_ok=True)
        for directory in (
            self.paths.thumb_dir,
            self.paths.preview_dir,
            self.paths.media_dir,
            self.paths.media_dir.parent,
        ):
            try:
                directory.rmdir()
            except OSError:
                pass

    # state marker lookup is attached by _build_all before building search docs
    state_marker_lookup: dict[str, str] = {}
