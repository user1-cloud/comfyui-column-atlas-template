"""Parser-side model resolution: map LoRA markers to local files and SHA-256 keys.

This state lives only in the private cache directory so later parses keep stable
model information even when the ComfyUI directory is not reachable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from comfyui_column_atlas.config.models import AppConfig
from comfyui_column_atlas.config.paths import ResolvedPaths, resolve_lora_dirs
from comfyui_column_atlas.metadata.loras import normalize_marker
from comfyui_column_atlas.models.discover import DiscoveryResult, discover_local_loras
from comfyui_column_atlas.models.hashing import HashCache
from comfyui_column_atlas.schema.v2 import LoraUsageModel
from comfyui_column_atlas.storage import read_json, write_json_atomic

TEMP_KEY_PREFIX = "lora_name_"
SHA_KEY_PREFIX = "lora_sha256_"


def name_model_key(normalized_marker: str) -> str:
    return f"{TEMP_KEY_PREFIX}{normalized_marker}"


def sha_model_key(sha256: str) -> str:
    return f"{SHA_KEY_PREFIX}{sha256.lower()}"


@dataclass
class ModelResolver:
    config: AppConfig
    paths: ResolvedPaths
    force_hash: bool = False
    cache_path: Path | None = None
    diagnostics: list[dict[str, str]] = field(default_factory=list)
    _cache: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    _discovery: DiscoveryResult | None = field(default=None, repr=False)
    _hash_cache: HashCache | None = field(default=None, repr=False)
    _dirty: bool = field(default=False, repr=False)

    def __post_init__(self) -> None:
        if self.cache_path is None:
            self.cache_path = self.paths.cache_dir / "parser_models.json"
        raw = read_json(self.cache_path)
        if isinstance(raw, dict) and isinstance(raw.get("models"), dict):
            self._cache = {str(k): dict(v) for k, v in raw["models"].items() if isinstance(v, dict)}

    def _ensure_discovery(self) -> tuple[list[Path], DiscoveryResult | None]:
        if self._discovery is not None:
            return resolve_lora_dirs(self.config).dirs, self._discovery
        resolution = resolve_lora_dirs(self.config)
        for issue in resolution.issues:
            self.diagnostics.append(dict(issue))
        self._discovery = discover_local_loras(resolution.dirs)
        if self._discovery.scan_available:
            for issue in self._discovery.issues:
                self.diagnostics.append(dict(issue))
        self._hash_cache = HashCache(self.paths.cache_dir / "hash_cache.json")
        return resolution.dirs, self._discovery

    def save(self) -> None:
        if self._hash_cache is not None:
            self._hash_cache.save()
        if self._dirty and self.cache_path is not None:
            write_json_atomic(
                self.cache_path,
                {"models": {k: self._cache[k] for k in sorted(self._cache)}},
            )
            self._dirty = False

    def _override_filename(self, normalized_marker: str) -> str | None:
        for key, filename in self.config.models.name_overrides.items():
            if normalize_marker(key) == normalized_marker:
                return filename.replace("\\", "/").split("/")[-1]
        return None

    def _resolve_record(self, marker: str, normalized_marker: str) -> dict[str, Any]:
        _, discovery = self._ensure_discovery()
        prior = self._cache.get(normalized_marker)
        record: dict[str, Any] = {
            "marker": marker,
            "model_key": name_model_key(normalized_marker),
            "filename": None,
            "sha256": None,
        }
        if discovery is not None and discovery.scan_available:
            candidates = list(discovery.by_marker.get(normalized_marker, []))
            override = self._override_filename(normalized_marker)
            if override:
                candidates = [c for c in candidates if c.filename.lower() == override.lower()]
                if not candidates:
                    self.diagnostics.append(
                        {"scope": "config", "code": "LOCAL_MODEL_OVERRIDE_MISSING"}
                    )
            if candidates and self._hash_cache is not None:
                hashed = [
                    (c, self._hash_cache.sha256_file(c.full_path, force=self.force_hash))
                    for c in candidates
                ]
                distinct = {h for _, h in hashed}
                chosen: tuple[Any, str] | None = None
                if len(distinct) == 1:
                    preferred = prior.get("filename") if prior else None
                    matches = [item for item in hashed if item[0].filename == preferred]
                    chosen = (matches or hashed)[0]
                else:
                    prior_sha = prior.get("sha256") if prior else None
                    if isinstance(prior_sha, str):
                        matches = [item for item in hashed if item[1] == prior_sha]
                        if matches:
                            chosen = matches[0]
                if chosen is not None:
                    record.update(
                        model_key=sha_model_key(chosen[1]),
                        filename=chosen[0].filename,
                        sha256=chosen[1],
                    )
                else:
                    self.diagnostics.append(
                        {
                            "scope": "model",
                            "code": "LOCAL_MODEL_NAME_CONFLICT",
                            "marker": marker,
                        }
                    )
            if record["sha256"] is None and prior and isinstance(prior.get("sha256"), str):
                record.update(
                    model_key=str(prior.get("model_key") or sha_model_key(str(prior["sha256"]))),
                    filename=prior.get("filename"),
                    sha256=prior.get("sha256"),
                )
        elif prior:
            # No local scan configured: keep previously resolved identity if any.
            record.update(
                model_key=str(prior.get("model_key") or record["model_key"]),
                filename=prior.get("filename"),
                sha256=prior.get("sha256"),
            )
        return record

    def resolve_usages(self, raw_usages: list[dict[str, Any]]) -> list[LoraUsageModel]:
        usages: list[LoraUsageModel] = []
        for raw in raw_usages:
            marker = str(raw.get("marker", "") or "")
            normalized = str(raw.get("normalized_marker") or normalize_marker(marker))
            if not normalized:
                continue
            record = self._resolve_record(marker, normalized)
            if self._cache.get(normalized) != record:
                self._cache[normalized] = record
                self._dirty = True
            usages.append(
                LoraUsageModel(
                    model_key=record["model_key"],
                    marker=record["marker"],
                    filename=record.get("filename"),
                    sha256=record.get("sha256"),
                    enabled=True,
                    stack_order=int(raw.get("stack_order", 0) or 0),
                    strength_model=raw.get("strength_model"),
                    strength_clip=raw.get("strength_clip"),
                    source_node_id=str(raw.get("source_node_id", "") or ""),
                )
            )
        return usages
