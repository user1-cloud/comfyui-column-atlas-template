from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from comfyui_column_atlas.metadata.loras import normalize_marker
from comfyui_column_atlas.models.discover import DiscoveryResult, LocalLoraFile
from comfyui_column_atlas.models.hashing import HashCache
from comfyui_column_atlas.schema.v1 import LoraUsageRecord, ModelRecord

TEMP_KEY_PREFIX = "lora_name_"
SHA_KEY_PREFIX = "lora_sha256_"


def temp_model_key(normalized_marker: str) -> str:
    return f"{TEMP_KEY_PREFIX}{normalized_marker}"


def sha_model_key(sha256: str) -> str:
    return f"{SHA_KEY_PREFIX}{sha256.lower()}"


@dataclass
class UsageInput:
    marker: str
    normalized_marker: str
    author_uid: str
    article_id: str
    image_id: str
    image_ordinal: int
    stack_order: int
    strength_model: float | None
    strength_clip: float | None


@dataclass
class ModelMatchContext:
    scan_available: bool
    discovery: DiscoveryResult
    hash_cache: HashCache
    force_hash: bool
    name_overrides: dict[str, str] = field(default_factory=dict)


@dataclass
class ModelResolution:
    models: list[ModelRecord]
    state_models: dict[str, dict[str, Any]]
    aliases: dict[str, str]
    issues: list[dict[str, Any]]
    counts: dict[str, int]


def _pick_override(overrides: dict[str, str], normalized_marker: str) -> str | None:
    for key, filename in overrides.items():
        if normalize_marker(key) == normalized_marker:
            return filename.replace("\\", "/").split("/")[-1]
    return None


def resolve_models(
    usages: list[UsageInput],
    prev_state_models: dict[str, dict[str, Any]],
    prev_aliases: dict[str, str],
    ctx: ModelMatchContext,
) -> ModelResolution:
    grouped: dict[str, list[UsageInput]] = {}
    for usage in usages:
        grouped.setdefault(usage.normalized_marker, []).append(usage)

    issues: list[dict[str, Any]] = []
    state_models: dict[str, dict[str, Any]] = {}
    aliases: dict[str, str] = dict(prev_aliases)
    records: list[tuple[str, ModelRecord]] = []
    file_hash_cache: dict[str, str] = {}

    def sha_for(file: LocalLoraFile) -> str:
        path_key = str(file.full_path)
        if path_key not in file_hash_cache:
            file_hash_cache[path_key] = ctx.hash_cache.sha256_file(
                file.full_path, force=ctx.force_hash
            )
        return file_hash_cache[path_key]

    for norm in sorted(grouped):
        marker_usages = sorted(
            grouped[norm],
            key=lambda u: (u.author_uid, u.article_id, u.image_ordinal, u.stack_order, u.image_id),
        )
        marker = marker_usages[0].marker
        prior = prev_state_models.get(norm)

        local_status = "not_checked"
        sha: str | None = None
        local_filename: str | None = None

        if ctx.scan_available:
            candidates = list(ctx.discovery.by_marker.get(norm, []))
            override = _pick_override(ctx.name_overrides, norm)
            if override:
                candidates = [c for c in candidates if c.filename.lower() == override.lower()]
                if not candidates:
                    issues.append({"scope": "config", "code": "LOCAL_MODEL_OVERRIDE_MISSING"})
            if not candidates:
                local_status = "missing"
            else:
                hashed = [(c, sha_for(c)) for c in candidates]
                distinct = {h for _, h in hashed}
                chosen: tuple[LocalLoraFile, str] | None = None
                if len(distinct) == 1:
                    preferred = prior.get("local_filename") if prior else None
                    matches = [item for item in hashed if item[0].filename == preferred]
                    chosen = (matches or hashed)[0]
                else:
                    prior_sha = prior.get("sha256") if prior else None
                    if isinstance(prior_sha, str):
                        matches = [item for item in hashed if item[1] == prior_sha]
                        if matches:
                            chosen = matches[0]
                if chosen is not None:
                    local_status = "present"
                    local_filename = chosen[0].filename
                    sha = chosen[1]
                else:
                    local_status = "not_checked"
                    issues.append(
                        {
                            "scope": "model",
                            "code": "LOCAL_MODEL_NAME_CONFLICT",
                            "model_key": temp_model_key(norm),
                            "retryable": False,
                        }
                    )
        else:
            # CI / no ComfyUI: keep previously committed local state, never mark missing.
            if prior:
                prev_status = prior.get("local_status")
                if prev_status in ("present", "missing", "not_checked"):
                    local_status = prev_status
                local_filename = prior.get("local_filename") if local_status != "missing" else None
                prev_sha = prior.get("sha256")
                if local_status == "present" and isinstance(prev_sha, str):
                    sha = prev_sha
            else:
                local_status = "not_checked"

        temp_key = temp_model_key(norm)
        model_key = sha_model_key(sha) if sha else temp_key
        if sha:
            aliases[temp_key] = model_key
        elif temp_key in aliases and not prev_state_models.get(norm):
            # stale alias without a backing hash must not survive
            aliases.pop(temp_key, None)

        usage_records = [
            LoraUsageRecord(
                author_uid=u.author_uid,
                article_id=u.article_id,
                image_id=u.image_id,
                strength_model=u.strength_model,
                strength_clip=u.strength_clip,
            )
            for u in marker_usages
        ]
        record = ModelRecord(
            model_key=model_key,
            marker=marker,
            local_filename=local_filename,
            sha256=sha,
            local_status=local_status,  # type: ignore[arg-type]
            usages=usage_records,
        )
        records.append((norm, record))
        state_models[norm] = {
            "marker": marker,
            "model_key": model_key,
            "sha256": sha,
            "local_filename": local_filename,
            "local_status": local_status,
        }

    records.sort(key=lambda item: (item[0], item[1].model_key))
    models = [record for _, record in records]
    counts = {
        "models_total": len(models),
        "models_not_checked": sum(1 for m in models if m.local_status == "not_checked"),
    }
    return ModelResolution(
        models=models,
        state_models=state_models,
        aliases=dict(sorted(aliases.items())),
        issues=issues,
        counts=counts,
    )


__all__ = [
    "ModelMatchContext",
    "ModelResolution",
    "UsageInput",
    "resolve_models",
    "sha_model_key",
    "temp_model_key",
]
