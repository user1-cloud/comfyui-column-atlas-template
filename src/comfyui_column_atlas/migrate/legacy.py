from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from comfyui_column_atlas.config.paths import ResolvedPaths, ensure_dirs
from comfyui_column_atlas.media.derivatives import MediaError, render_derivatives
from comfyui_column_atlas.metadata.images import extract_image_metadata
from comfyui_column_atlas.metadata.loras import (
    extract_loras,
    marker_from_filename,
    normalize_marker,
)
from comfyui_column_atlas.metadata.prompts import extract_prompts
from comfyui_column_atlas.metadata.workflow import normalize_workflow
from comfyui_column_atlas.models.hashing import sha256_bytes
from comfyui_column_atlas.pipeline.errors import dedupe_sort_issues
from comfyui_column_atlas.pipeline.export import (
    diff_output,
    prune_orphan_media,
    stable_json,
    write_output_atomic,
)
from comfyui_column_atlas.pipeline.state import load_state, save_state
from comfyui_column_atlas.schema.v1 import (
    ArticleDetail,
    ArticlesIndexFile,
    ArticleSummary,
    Author,
    AuthorsFile,
    BaseModelEntry,
    DerivativeInfo,
    Derivatives,
    ImageEntry,
    Issue,
    LoraUsageModel,
    LoraUsageRecord,
    Manifest,
    ManifestFiles,
    ManifestSite,
    ModelRecord,
    ModelsIndexFile,
    PromptEntryModel,
    Report,
    ReportCounts,
    SearchDocument,
    SearchFile,
)
from comfyui_column_atlas.schema.validate import validate_files

HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass
class LegacyLoadResult:
    articles: list[dict[str, Any]] = field(default_factory=list)
    models: list[dict[str, Any]] = field(default_factory=list)
    source_files: list[str] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)


def _first(mapping: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value not in (None, ""):
            return value
    return default


def _article_id_of(item: dict[str, Any]) -> str | None:
    value = _first(item, "article_id", "cv_id", "cvid", "aid", "id")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _looks_like_article(item: dict[str, Any]) -> bool:
    return any(k in item for k in ("title", "images", "image_urls", "article_id", "cv_id", "cvid"))


def _extract_articles(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict) and _looks_like_article(item)]
    if isinstance(payload, dict):
        for key in ("articles", "items", "columns", "list", "records"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        data = payload.get("data")
        if isinstance(data, (list, dict)):
            nested = _extract_articles(data)
            if nested:
                return nested
        if _looks_like_article(payload):
            return [payload]
    return []


def _extract_models(payload: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        models = payload.get("models")
        if isinstance(models, list):
            result.extend(m for m in models if isinstance(m, dict))
        elif isinstance(models, dict):
            for key, value in models.items():
                if isinstance(value, dict):
                    result.append({"marker": key, **value})
        if isinstance(payload.get("data"), dict):
            result.extend(_extract_models(payload["data"]))
    return result


def _decode_json_columns(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, str) and value.strip()[:1] in ("{", "["):
            try:
                out[key] = json.loads(value)
            except ValueError:
                out[key] = value
        else:
            out[key] = value
    return out


def _load_sqlite(path: Path, load: LegacyLoadResult) -> None:
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        load.issues.append({"scope": "migration", "code": "LEGACY_SQLITE_UNREADABLE"})
        return
    try:
        conn.row_factory = sqlite3.Row
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
        ]
        rows_by_table: dict[str, list[dict[str, Any]]] = {}
        for table in tables:
            safe = table.replace('"', '""')
            try:
                rows_by_table[table] = [
                    _decode_json_columns(dict(r))
                    for r in conn.execute(f'SELECT * FROM "{safe}" ORDER BY rowid')
                ]
            except sqlite3.Error:
                rows_by_table[table] = []
        article_tables = [
            t
            for t in tables
            if ("article" in t.lower() or "column" in t.lower()) and "image" not in t.lower()
        ]
        image_tables = [t for t in tables if "image" in t.lower()]
        lora_tables = [t for t in tables if "lora" in t.lower() and "model" not in t.lower()]
        model_tables = [t for t in tables if t.lower() in ("models", "lora_models", "model_info")]

        for model_table in model_tables:
            for row in rows_by_table.get(model_table, []):
                load.models.append(row)

        loras_by_article: dict[str, list[dict[str, Any]]] = {}
        for lora_table in lora_tables:
            for row in rows_by_table.get(lora_table, []):
                aid = _first(row, "article_id", "cv_id", "cvid", "aid", "column_id")
                if aid is not None:
                    loras_by_article.setdefault(str(aid), []).append(row)

        images_by_article: dict[str, list[dict[str, Any]]] = {}
        for image_table in image_tables:
            for row in rows_by_table.get(image_table, []):
                aid = _first(row, "article_id", "cv_id", "cvid", "aid", "column_id")
                if aid is None:
                    continue
                images_by_article.setdefault(str(aid), []).append(row)

        for article_table in article_tables:
            for row in rows_by_table.get(article_table, []):
                aid = _article_id_of(row)
                if aid is None:
                    continue
                if "images" not in row and images_by_article.get(aid):
                    row["images"] = images_by_article[aid]
                if "loras" not in row and loras_by_article.get(aid):
                    row["loras"] = loras_by_article[aid]
                load.articles.append(row)
    finally:
        conn.close()


def load_legacy(source_dir: Path) -> LegacyLoadResult:
    load = LegacyLoadResult()
    source_dir = source_dir.resolve()
    if not source_dir.exists() or not source_dir.is_dir():
        raise FileNotFoundError(f"legacy source directory not found: {source_dir}")
    for path in sorted(source_dir.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        rel = str(path.relative_to(source_dir)).replace("\\", "/")
        if suffix == ".json":
            load.source_files.append(rel)
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                load.issues.append({"scope": "migration", "code": "LEGACY_JSON_UNREADABLE"})
                continue
            load.articles.extend(_extract_articles(payload))
            load.models.extend(_extract_models(payload))
        elif suffix in (".db", ".sqlite", ".sqlite3"):
            load.source_files.append(rel)
            _load_sqlite(path, load)
    return load


def _normalize_strength(value: Any, default: float | None = 1.0) -> float | None:
    if isinstance(value, bool) or value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _legacy_prompt_entries(image: dict[str, Any]) -> list[dict[str, Any]]:
    raw_entries = image.get("prompt_entries")
    entries: list[dict[str, Any]] = []
    if isinstance(raw_entries, list) and raw_entries:
        for entry in raw_entries:
            if isinstance(entry, dict):
                role = str(entry.get("role", "positive"))
                text = str(entry.get("text", entry.get("prompt", "")) or "")
                entries.append(
                    {
                        "role": role if role in ("positive", "negative") else "positive",
                        "text": text,
                        "source_node_id": str(entry.get("source_node_id", "") or ""),
                    }
                )
        if entries:
            return entries
    prompt_obj = image.get("prompt") if isinstance(image.get("prompt"), dict) else {}
    positive = _first(
        image,
        "positive",
        "positive_prompt",
        default=prompt_obj.get("positive", ""),
    )
    negative = _first(
        image,
        "negative",
        "negative_prompt",
        default=prompt_obj.get("negative", ""),
    )
    if not positive and isinstance(image.get("prompt"), str):
        positive = image.get("prompt")
    if positive not in (None, ""):
        entries.append(
            {
                "role": "positive",
                "text": str(positive),
                "source_node_id": str(image.get("positive_node_id", "") or ""),
            }
        )
    if negative not in (None, ""):
        entries.append(
            {
                "role": "negative",
                "text": str(negative),
                "source_node_id": str(image.get("negative_node_id", "") or ""),
            }
        )
    return entries


def _legacy_lora_rows(image: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    raw = image.get("lora_usages") or image.get("loras") or image.get("models")
    if isinstance(raw, dict):
        raw = [{"name": k, **(v if isinstance(v, dict) else {"weight": v})} for k, v in raw.items()]
    if not isinstance(raw, list):
        return rows
    for index, item in enumerate(raw):
        if isinstance(item, str):
            rows.append({"name": item, "stack_order": index})
        elif isinstance(item, dict):
            rows.append({**item, "stack_order": item.get("stack_order", index)})
    return rows


def _parse_local_image(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    sha = sha256_bytes(data)
    meta = extract_image_metadata(data)
    width = height = None
    try:
        import io

        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(data)) as img:
            width, height = ImageOps.exif_transpose(img).size
    except Exception:
        pass
    prompt_entries: list[dict[str, Any]] = []
    lora_usages: list[dict[str, Any]] = []
    base_models: list[dict[str, Any]] = []
    parse_status = "no_workflow"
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
        parse_status = "ok" if prompts else "no_prompt_entries"
    elif meta.status == "malformed":
        parse_status = "malformed_json"
    elif meta.status == "unsupported":
        parse_status = "unsupported"
    elif meta.status == "corrupt":
        parse_status = "corrupt"
    return {
        "sha256": sha,
        "width": width,
        "height": height,
        "parse_status": parse_status,
        "prompt_entries": prompt_entries,
        "lora_usages": lora_usages,
        "base_models": base_models,
    }


def _resolve_local_source_image(path_value: str, source_dir: Path) -> Path | None:
    if not path_value:
        return None
    candidate = Path(path_value)
    if candidate.is_absolute():
        return None
    resolved = (source_dir / candidate).resolve()
    if not resolved.is_relative_to(source_dir) or not resolved.is_file():
        return None
    return resolved


@dataclass
class LegacyMigrateOutcome:
    report: dict[str, Any]
    exit_code: int = 0
    changed_files: list[str] = field(default_factory=list)
    dry_run: bool = False


def migrate_legacy(
    *,
    source_dir: Path,
    site_dir: Path,
    paths: ResolvedPaths,
    site_config: Any,
    forbidden_strings: list[str] | None = None,
    dry_run: bool = False,
) -> LegacyMigrateOutcome:
    load = load_legacy(source_dir)
    state = load_state(paths.state_dir)
    if not dry_run:
        ensure_dirs(paths)

    legacy_model_meta: dict[str, dict[str, Any]] = {}
    key_to_marker: dict[str, str] = {}
    for raw in load.models:
        marker_raw = _first(raw, "marker", "name", "model_name", "filename", "lora_name")
        if marker_raw is None:
            continue
        marker = marker_from_filename(str(marker_raw))
        norm = normalize_marker(marker)
        sha = raw.get("sha256")
        if isinstance(sha, str) and HEX64_RE.match(sha.lower()):
            sha = sha.lower()
        else:
            sha = None
        info = {
            "marker": marker,
            "sha256": sha,
            "local_filename": Path(str(raw.get("local_filename") or raw.get("filename") or "")).name
            or None,
            "local_status": raw.get("local_status") or ("present" if sha else "not_checked"),
            "civitai_status": raw.get("civitai_status") or "not_checked",
            "civitai": raw.get("civitai") if isinstance(raw.get("civitai"), dict) else None,
        }
        if info["local_status"] not in ("present", "missing", "not_checked"):
            info["local_status"] = "not_checked"
        if info["civitai_status"] not in (
            "exact",
            "derived",
            "unmatched",
            "not_checked",
            "query_failed",
        ):
            info["civitai_status"] = "not_checked"
        legacy_model_meta[norm] = info
        if sha:
            key_to_marker[f"lora_sha256_{sha}"] = marker
        key_to_marker[f"lora_name_{norm}"] = marker
        key_to_marker[str(raw.get("model_key"))] = (
            marker if raw.get("model_key") else key_to_marker.get("", "")
        )

    issues: list[dict[str, Any]] = []
    for item in load.issues:
        issues.append(Issue.model_validate({**item, "retryable": False}).model_dump())

    # Existing public data (for idempotent merge)
    from comfyui_column_atlas.pipeline.update import load_prior_articles

    existing_articles = load_prior_articles(paths.output_dir)
    merged_articles: dict[tuple[str, str], ArticleDetail] = {}
    for (uid, aid), detail_raw in existing_articles.items():
        try:
            merged_articles[(uid, aid)] = ArticleDetail.model_validate(detail_raw)
        except Exception:
            continue

    existing_models: dict[str, dict[str, Any]] = {}
    models_index_path = paths.output_dir / "models.index.json"
    if models_index_path.exists():
        try:
            existing_obj = json.loads(models_index_path.read_text(encoding="utf-8"))
            for rec in existing_obj.get("models", []):
                if isinstance(rec, dict) and rec.get("model_key"):
                    existing_models[str(rec["model_key"])] = rec
        except (OSError, ValueError):
            pass

    state_model_by_key = {
        rec.get("model_key"): (norm, rec)
        for norm, rec in state.models.items()
        if isinstance(rec, dict)
    }

    authors_legacy: dict[str, str] = {}
    imported = unchanged = excluded = 0
    images_total = 0
    migrated_keys: set[tuple[str, str]] = set()
    new_model_usage_keys: dict[str, str] = {}

    def model_key_for(marker: str, sha: str | None) -> tuple[str, str]:
        norm = normalize_marker(marker)
        if sha and HEX64_RE.match(sha.lower()):
            key = f"lora_sha256_{sha.lower()}"
            new_model_usage_keys[key] = marker
            return key, norm
        meta = legacy_model_meta.get(norm, {})
        meta_sha = meta.get("sha256")
        if isinstance(meta_sha, str) and HEX64_RE.match(meta_sha):
            key = f"lora_sha256_{meta_sha}"
            new_model_usage_keys[key] = marker
            return key, norm
        key = f"lora_name_{norm}"
        new_model_usage_keys[key] = marker
        return key, norm

    for raw in load.articles:
        aid = _article_id_of(raw)
        if not aid:
            continue
        uid_val = _first(raw, "author_uid", "uid", "mid", "author_id")
        if uid_val is None:
            issues.append(
                {"scope": "migration", "code": "LEGACY_ARTICLE_MISSING_UID", "retryable": False}
            )
            continue
        uid = str(uid_val)
        author_field = raw.get("author")
        if isinstance(author_field, dict):
            author_name_default = str(author_field.get("name") or "")
        elif isinstance(author_field, str) and author_field:
            author_name_default = author_field
        else:
            author_name_default = ""
        author_name = str(
            _first(raw, "author_name", default=author_name_default) or author_name_default
        )
        if author_name:
            authors_legacy[uid] = author_name
        title = str(_first(raw, "title", "name", default=f"cv{aid}") or f"cv{aid}")
        url = str(_first(raw, "url", default=f"https://www.bilibili.com/read/cv{aid}"))
        published_at = _first(raw, "published_at", "publish_time", "ctime", "pub_date")
        updated_at = _first(raw, "updated_at", "mtime", "update_time")
        if isinstance(published_at, (int, float)) and published_at > 0:
            from comfyui_column_atlas.sources.bilibili.normalize import format_timestamp

            published_at = format_timestamp(published_at)
        if isinstance(updated_at, (int, float)) and updated_at > 0:
            from comfyui_column_atlas.sources.bilibili.normalize import format_timestamp

            updated_at = format_timestamp(updated_at)

        raw_images = raw.get("images") or raw.get("imgs") or raw.get("image_list") or []
        if isinstance(raw_images, dict):
            raw_images = [raw_images[k] for k in sorted(raw_images, key=lambda x: str(x))]
        if not raw_images:
            raw_images = [
                {"original_url": u} for u in (raw.get("image_urls") or []) if isinstance(u, str)
            ]
        article_loras = raw.get("loras") if isinstance(raw.get("loras"), list) else None

        processed_images: list[ImageEntry] = []
        article_lora_applied = False
        for index, img_raw in enumerate(raw_images):
            if not isinstance(img_raw, dict):
                if isinstance(img_raw, str):
                    img_raw = {"original_url": img_raw}
                else:
                    continue
            source_url = str(
                _first(img_raw, "original_url", "url", "image_url", "img_src", "src", default="")
            )
            local_value = _first(img_raw, "local_path", "file", "path", default="")
            local_path = _resolve_local_source_image(str(local_value), source_dir)
            sha = str(_first(img_raw, "sha256", default="")) or None
            parsed: dict[str, Any] | None = None
            if local_path is not None and ("metadata" not in img_raw) or local_path is not None:
                parsed = _parse_local_image(local_path)
                sha = parsed["sha256"]

            prompt_entries = _legacy_prompt_entries(img_raw)
            usage_rows = _legacy_lora_rows(img_raw)
            if not usage_rows and article_loras and not article_lora_applied:
                usage_rows = _legacy_lora_rows({"loras": article_loras})
                if usage_rows and (prompt_entries or (parsed and parsed["prompt_entries"])):
                    article_lora_applied = True
                else:
                    usage_rows = []

            parse_status = str(
                _first(img_raw, "parse_status", default=(parsed or {}).get("parse_status", ""))
            )
            if parsed and parsed["prompt_entries"] and not prompt_entries:
                prompt_entries = parsed["prompt_entries"]
            if not parse_status:
                if prompt_entries:
                    parse_status = "ok"
                elif _first(img_raw, "has_workflow") is False:
                    parse_status = "no_workflow"
                else:
                    parse_status = "no_workflow"
            has_workflow = parse_status == "ok" and bool(prompt_entries)

            base_models: list[dict[str, Any]] = []
            raw_bases = img_raw.get("base_models") or (parsed or {}).get("base_models") or []
            if isinstance(raw_bases, list):
                for b in raw_bases:
                    if isinstance(b, dict) and b.get("name"):
                        base_models.append(
                            {"kind": str(b.get("kind", "checkpoint")), "name": str(b["name"])}
                        )
                    elif isinstance(b, str) and b:
                        base_models.append({"kind": "checkpoint", "name": b})

            if sha:
                image_id = f"img_{sha[:12]}"
            else:
                image_id = str(
                    _first(img_raw, "image_id", default=f"img_{uid}_{aid}_{index + 1:03d}")
                )
            existing_ids = {i.image_id for i in processed_images}
            base_id = image_id
            suffix = 2
            while image_id in existing_ids:
                image_id = f"{base_id}_{suffix}"
                suffix += 1

            width = _first(img_raw, "width", default=(parsed or {}).get("width"))
            height = _first(img_raw, "height", default=(parsed or {}).get("height"))
            derivatives = None
            if parsed is not None and local_path is not None and not dry_run:
                try:
                    rendered = render_derivatives(
                        local_path,
                        image_id=image_id,
                        thumb_dir=paths.thumb_dir,
                        preview_dir=paths.preview_dir,
                        thumbnail_max_width=site_config.media.thumbnail_max_width,
                        preview_max_width=site_config.media.preview_max_width,
                        webp_quality=site_config.media.webp_quality,
                    )
                    derivatives = Derivatives(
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
                    width = width or rendered.preview.width
                    height = height or rendered.preview.height
                except MediaError:
                    derivatives = None
            elif isinstance(img_raw.get("derivatives"), dict):
                raw_deriv = img_raw["derivatives"]
                try:
                    deriv = Derivatives.model_validate(raw_deriv)
                    # Only keep legacy derivative paths that actually exist in the new media dir.
                    ok = True
                    for info in (deriv.thumbnail, deriv.preview):
                        if info is not None:
                            actual = paths.media_dir / info.path[len("media/") :]
                            if not actual.exists():
                                ok = False
                    derivatives = deriv if ok else None
                except Exception:
                    derivatives = None

            lora_usages: list[LoraUsageModel] = []
            if has_workflow:
                if not usage_rows and parsed:
                    usage_rows = parsed["lora_usages"]
                for order, row in enumerate(usage_rows):
                    if row.get("enabled") is False:
                        continue
                    marker_raw = _first(row, "marker", "lora_name", "name", "filename", "model")
                    sha_raw = row.get("sha256")
                    if marker_raw is None and row.get("model_key"):
                        existing_key = str(row.get("model_key"))
                        marker_raw = key_to_marker.get(existing_key) or (
                            state_model_by_key.get(existing_key, (None, {}))[1].get("marker")
                        )
                        if marker_raw is None and existing_key.startswith("lora_sha256_"):
                            marker_raw = existing_key
                    if marker_raw is None:
                        continue
                    marker = marker_from_filename(str(marker_raw))
                    if not marker:
                        continue
                    key, _norm = model_key_for(marker, str(sha_raw) if sha_raw else None)
                    sm = _normalize_strength(
                        _first(row, "strength_model", "weight", "strength"), 1.0
                    )
                    sc_raw = _first(row, "strength_clip", default=row.get("strengthTwo"))
                    sc = _normalize_strength(sc_raw, None) if sc_raw is not None else sm
                    lora_usages.append(
                        LoraUsageModel(
                            model_key=key,
                            enabled=True,
                            stack_order=int(row.get("stack_order", order) or order),
                            strength_model=sm,
                            strength_clip=sc,
                            source_node_id=str(row.get("source_node_id", "") or ""),
                        )
                    )

            processed_images.append(
                ImageEntry(
                    image_id=image_id,
                    ordinal=len(processed_images),
                    original_url=source_url,
                    width=int(width) if isinstance(width, (int, float)) else None,
                    height=int(height) if isinstance(height, (int, float)) else None,
                    has_workflow=has_workflow,
                    parse_status=parse_status,
                    derivatives=derivatives,
                    prompt_entries=[
                        PromptEntryModel(
                            role=p["role"], text=p["text"], source_node_id=p["source_node_id"]
                        )
                        for p in prompt_entries
                    ]
                    if has_workflow
                    else [],
                    lora_usages=lora_usages if has_workflow else [],
                    base_models=[BaseModelEntry.model_validate(b) for b in base_models]
                    if has_workflow
                    else [],
                )
            )

        workflow_count = sum(1 for i in processed_images if i.has_workflow)
        key = (uid, aid)
        if workflow_count == 0:
            excluded += 1
            if key in merged_articles:
                del merged_articles[key]
            continue
        detail = ArticleDetail(
            article_id=aid,
            author_uid=uid,
            title=title,
            url=url,
            published_at=str(published_at) if published_at else None,
            updated_at=str(updated_at) if updated_at else None,
            cover_image_id=processed_images[0].image_id if processed_images else None,
            workflow_image_count=workflow_count,
            image_count=len(processed_images),
            images=processed_images,
        )
        detail_dict = detail.model_dump(mode="json")
        previous = existing_articles.get(key)
        if previous == detail_dict:
            unchanged += 1
        else:
            imported += 1
        merged_articles[key] = detail
        migrated_keys.add(key)
        images_total += len(processed_images)

    # Build models from merged articles
    models: dict[str, ModelRecord] = {}
    for key, raw in existing_models.items():
        try:
            models[key] = ModelRecord.model_validate(raw)
        except Exception:
            continue
    all_usage_keys: dict[str, str] = {}
    # Collect new legacy model metadata into model records
    for key, marker in new_model_usage_keys.items():
        norm = normalize_marker(marker)
        meta = legacy_model_meta.get(norm, {})
        existing_state = (
            state.models.get(norm, {}) if isinstance(state.models.get(norm), dict) else {}
        )
        sha = key[len("lora_sha256_") :] if key.startswith("lora_sha256_") else None
        if key in models:
            continue
        info = meta.get("civitai") if isinstance(meta.get("civitai"), dict) else None
        civitai_status = meta.get("civitai_status", "not_checked")
        if civitai_status not in ("exact", "derived", "unmatched", "not_checked", "query_failed"):
            civitai_status = "not_checked"
        local_status = meta.get("local_status", existing_state.get("local_status", "not_checked"))
        if local_status not in ("present", "missing", "not_checked"):
            local_status = "not_checked"
        local_filename = meta.get("local_filename") or existing_state.get("local_filename")
        if local_filename:
            local_filename = Path(str(local_filename)).name
        models[key] = ModelRecord(
            model_key=key,
            marker=str(meta.get("marker") or marker),
            local_filename=local_filename if local_status != "missing" else None,
            sha256=sha or existing_state.get("sha256"),
            local_status=local_status,
            civitai_status=civitai_status,
            civitai=info,
        )
        state.models[norm] = {
            "marker": str(meta.get("marker") or marker),
            "model_key": key,
            "sha256": models[key].sha256,
            "local_filename": models[key].local_filename,
            "local_status": local_status,
            "civitai_status": civitai_status,
            "civitai": info,
            "civitai_checked_at": existing_state.get("civitai_checked_at"),
        }

    # Rebuild usage lists deterministically from merged articles
    usages_by_model: dict[str, list[LoraUsageRecord]] = {}
    for uid, aid in sorted(merged_articles, key=lambda k: (k[0], k[1])):
        detail = merged_articles[(uid, aid)]
        for image in detail.images:
            for usage in image.lora_usages:
                all_usage_keys[usage.model_key] = usage.model_key
                if usage.model_key not in models:
                    state_entry = state_model_by_key.get(usage.model_key, (None, {}))[1]
                    marker = str(state_entry.get("marker") or usage.model_key)
                    models[usage.model_key] = ModelRecord(
                        model_key=usage.model_key,
                        marker=marker,
                        sha256=usage.model_key[len("lora_sha256_") :]
                        if usage.model_key.startswith("lora_sha256_")
                        else None,
                        local_status="not_checked",
                    )
                usages_by_model.setdefault(usage.model_key, []).append(
                    LoraUsageRecord(
                        author_uid=uid,
                        article_id=aid,
                        image_id=image.image_id,
                        strength_model=usage.strength_model,
                        strength_clip=usage.strength_clip,
                    )
                )
    for key, rec in models.items():
        rec.usages = usages_by_model.get(key, [])
    model_list = sorted(
        models.values(),
        key=lambda m: (normalize_marker(m.marker), m.model_key),
    )

    # Build public files
    ordered_keys = sorted(
        merged_articles,
        key=lambda k: (
            k[0],
            merged_articles[k].published_at or "",
            (0, int(k[1]), k[1]) if k[1].isdigit() else (1, 0, k[1]),
        ),
    )
    ordered_details = [merged_articles[k] for k in ordered_keys]
    authors_map: dict[str, str] = {}
    for detail in merged_articles.values():
        name = authors_legacy.get(detail.author_uid)
        if name:
            authors_map[detail.author_uid] = name
    existing_authors: dict[str, str] = {}
    authors_path = paths.output_dir / "authors.json"
    if authors_path.exists():
        try:
            for a in json.loads(authors_path.read_text(encoding="utf-8")).get("authors", []):
                existing_authors[str(a.get("uid"))] = str(a.get("name"))
        except (OSError, ValueError):
            pass
    for uid, name in existing_authors.items():
        authors_map.setdefault(uid, name)
    authors = [
        Author(
            uid=uid,
            name=authors_map.get(uid) or f"UID {uid}",
            profile_url=f"https://space.bilibili.com/{uid}",
            avatar_url=None,
        )
        for uid in sorted({d.author_uid for d in ordered_details})
    ]
    author_counts: dict[str, int] = {}
    for d in ordered_details:
        author_counts[d.author_uid] = author_counts.get(d.author_uid, 0) + 1
    author_names = {a.uid: a.name for a in authors}

    files: dict[str, str] = {}
    summaries: list[ArticleSummary] = []
    model_markers = {m.model_key: m.marker for m in model_list}
    for detail in ordered_details:
        files[f"articles/{detail.author_uid}/{detail.article_id}.json"] = stable_json(
            detail.model_dump(mode="json")
        )
        cover = next(
            (i for i in detail.images if i.image_id == detail.cover_image_id),
            detail.images[0] if detail.images else None,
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
                workflow_image_count=detail.workflow_image_count,
                image_count=detail.image_count,
                thumbnail=cover.derivatives.thumbnail if cover and cover.derivatives else None,
                preview=cover.derivatives.preview if cover and cover.derivatives else None,
            )
        )
    counts = ReportCounts(
        articles_published=len(ordered_details),
        articles_excluded_without_workflow=excluded,
        images_total=sum(a.image_count for a in summaries),
        images_failed=0,
        models_total=len(model_list),
        models_not_checked=sum(1 for m in model_list if m.local_status == "not_checked"),
    )
    report = Report(
        status="complete" if not issues else "partial",
        counts=counts,
        issues=[Issue.model_validate(i) for i in dedupe_sort_issues(issues)],
    )
    manifest = Manifest(
        site=ManifestSite(
            default_locale=site_config.site.default_locale,
            locales=list(site_config.site.locales),
            base=site_config.site.base,
            title=site_config.site.title,
            description=site_config.site.description,
        ),
        counts=counts,
        files=ManifestFiles(
            search={loc: f"search/{loc}.json" for loc in site_config.site.locales},
            article_files=sorted(
                f"articles/{d.author_uid}/{d.article_id}.json" for d in ordered_details
            ),
        ),
    )
    files["manifest.json"] = stable_json(manifest.model_dump(mode="json"))
    files["authors.json"] = stable_json(AuthorsFile(authors=authors).model_dump(mode="json"))
    files["articles.index.json"] = stable_json(
        ArticlesIndexFile(articles=summaries).model_dump(mode="json")
    )
    files["models.index.json"] = stable_json(
        ModelsIndexFile(models=model_list).model_dump(mode="json")
    )
    files["report.json"] = stable_json(report.model_dump(mode="json"))
    for locale in site_config.site.locales:
        docs: list[SearchDocument] = []
        for detail in ordered_details:
            markers: list[str] = []
            prompts: list[str] = []
            base_names: list[str] = []
            for image in detail.images:
                for usage in image.lora_usages:
                    marker = model_markers.get(usage.model_key)
                    if marker and marker not in markers:
                        markers.append(marker)
                for p in image.prompt_entries:
                    if p.text:
                        prompts.append(p.text[:400])
                for b in image.base_models:
                    if b.name not in base_names:
                        base_names.append(b.name)
            cover = next((i for i in detail.images if i.image_id == detail.cover_image_id), None)
            thumb = (
                cover.derivatives.thumbnail.path
                if cover and cover.derivatives and cover.derivatives.thumbnail
                else None
            )
            text = " ".join(
                part
                for part in [
                    detail.title,
                    author_names.get(detail.author_uid, ""),
                    " ".join(markers),
                    " ".join(base_names),
                    " ".join(prompts)[:1200],
                ]
                if part
            )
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
                    thumbnail_path=thumb,
                )
            )
        files[f"search/{locale}.json"] = stable_json(
            SearchFile(locale=locale, documents=docs).model_dump(mode="json")
        )

    validation = validate_files(files, media_root=paths.media_dir, check_media=not dry_run)
    if not validation.ok:
        return LegacyMigrateOutcome(
            report={
                "status": "failed",
                "error": "validation failed",
                "errors": validation.errors[:10],
                "counts": counts.model_dump(mode="json"),
            },
            exit_code=2,
            dry_run=dry_run,
        )

    diff = diff_output(paths.output_dir, files)
    referenced: set[str] = set()
    for detail in ordered_details:
        for img in detail.images:
            if img.derivatives:
                for info in (img.derivatives.thumbnail, img.derivatives.preview):
                    if info is not None:
                        referenced.add(info.path)
    if not dry_run:
        write_output_atomic(paths.output_dir, files)
        prune_orphan_media(paths.media_dir, referenced)
        for uid, aid in migrated_keys:
            detail = merged_articles[(uid, aid)]
            key = state.column_key(uid, aid)
            if key not in state.columns:
                state.columns[key] = {
                    "status": "published",
                    "source_hash": "legacy",
                    "title": detail.title,
                    "url": detail.url,
                    "published_at": detail.published_at,
                    "updated_at": detail.updated_at,
                    "image_count": detail.image_count,
                    "valid_image_count": detail.workflow_image_count,
                }
        state.adapter_versions["legacy"] = "1"
        save_state(paths.state_dir, state, state.adapter_versions)

    migration_report = {
        "status": "dry-run" if dry_run else "ok",
        "source_files": len(load.source_files),
        "articles_imported": imported,
        "articles_unchanged": unchanged,
        "articles_excluded_without_workflow": excluded,
        "images_total": images_total,
        "models_total": len(model_list),
        "changed_files": diff.changed,
        "deleted_files": diff.deleted,
    }
    return LegacyMigrateOutcome(
        report=migration_report,
        exit_code=0,
        changed_files=diff.changed,
        dry_run=dry_run,
    )
