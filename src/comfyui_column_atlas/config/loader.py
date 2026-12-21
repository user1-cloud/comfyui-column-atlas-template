from __future__ import annotations

import copy
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from comfyui_column_atlas.config.models import AppConfig

_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
PATH_KEYS = ("output_dir", "media_dir", "state_dir", "cache_dir", "originals_dir", "logs_dir")


@dataclass
class LoadedConfig:
    config: AppConfig
    config_path: Path
    local_config_path: Path | None
    site_dir: Path
    warnings: list[str] = field(default_factory=list)


def _expand_str(text: str, env: Mapping[str, str], warnings: list[str]) -> str:
    def repl(match: re.Match[str]) -> str:
        name, default = match.group(1), match.group(2)
        if name in env:
            return str(env[name])
        if default is not None:
            return default
        warnings.append(f"environment variable {name} is not set; using empty value")
        return ""

    return _ENV_RE.sub(repl, text)


def expand_env(value: Any, env: Mapping[str, str], warnings: list[str]) -> Any:
    if isinstance(value, str):
        return _expand_str(value, env, warnings)
    if isinstance(value, list):
        return [expand_env(v, env, warnings) for v in value]
    if isinstance(value, dict):
        return {k: expand_env(v, env, warnings) for k, v in value.items()}
    return value


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _read_yaml(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"config file must contain a mapping: {path.name}")
    return raw


def _abs_path(value: str, base: Path) -> str:
    p = Path(value)
    if not p.is_absolute():
        p = base / p
    return str(p.resolve())


def _absolutize_layer(layer: dict[str, Any], base: Path) -> dict[str, Any]:
    out = copy.deepcopy(layer)
    paths = out.get("paths")
    if isinstance(paths, dict):
        for key in PATH_KEYS:
            if isinstance(paths.get(key), str) and paths[key].strip():
                paths[key] = _abs_path(paths[key], base)
    sources = out.get("sources")
    if isinstance(sources, dict):
        local = sources.get("local")
        if isinstance(local, dict) and isinstance(local.get("root"), str) and local["root"].strip():
            local["root"] = _abs_path(local["root"], base)
    models = out.get("models")
    if isinstance(models, dict):
        if isinstance(models.get("comfyui_root"), str) and models["comfyui_root"].strip():
            models["comfyui_root"] = _abs_path(models["comfyui_root"], base)
        dirs = models.get("lora_dirs")
        if isinstance(dirs, list):
            resolved: list[str] = []
            for item in dirs:
                if isinstance(item, str) and item.strip():
                    resolved.append(_abs_path(item, base))
            models["lora_dirs"] = resolved
    return out


def _env_overrides(env: Mapping[str, str], cwd: Path) -> dict[str, Any]:
    layer: dict[str, Any] = {}
    paths: dict[str, Any] = {}
    for key, var in {
        "output_dir": "ATLAS_OUTPUT_DIR",
        "media_dir": "ATLAS_MEDIA_DIR",
        "state_dir": "ATLAS_STATE_DIR",
        "cache_dir": "ATLAS_CACHE_DIR",
        "originals_dir": "ATLAS_ORIGINALS_DIR",
        "logs_dir": "ATLAS_LOGS_DIR",
    }.items():
        if env.get(var):
            paths[key] = _abs_path(env[var], cwd)
    if paths:
        layer["paths"] = paths

    models: dict[str, Any] = {}
    if env.get("ATLAS_COMFYUI_ROOT"):
        models["comfyui_root"] = _abs_path(env["ATLAS_COMFYUI_ROOT"], cwd)
    if env.get("ATLAS_LORA_DIRS"):
        raw = env["ATLAS_LORA_DIRS"]
        parts = [p for p in raw.replace(";", os.pathsep).split(os.pathsep) if p.strip()]
        models["lora_dirs"] = [_abs_path(p, cwd) for p in parts]
    if env.get("ATLAS_CIVITAI_BASE_URL"):
        models["civitai_base_url"] = env["ATLAS_CIVITAI_BASE_URL"].strip()
    if models:
        layer["models"] = models

    if env.get("ATLAS_UIDS"):
        uids = [u.strip() for u in env["ATLAS_UIDS"].split(",") if u.strip()]
        layer["sources"] = {"bilibili": {"uids": uids}}
    if env.get("ATLAS_LOCAL_ROOT"):
        layer.setdefault("sources", {})["local"] = {"root": _abs_path(env["ATLAS_LOCAL_ROOT"], cwd)}
    site: dict[str, Any] = {}
    if env.get("ATLAS_BASE"):
        site["base"] = env["ATLAS_BASE"]
    if site:
        layer["site"] = site
    if env.get("ATLAS_STRICT_MODE"):
        layer["update"] = {"strict_mode": env["ATLAS_STRICT_MODE"].lower() in {"1", "true", "yes"}}
    return layer


def _cli_layer(overrides: Mapping[str, Any] | None, cwd: Path) -> dict[str, Any]:
    if not overrides:
        return {}
    layer = copy.deepcopy({k: v for k, v in overrides.items() if v is not None})
    return _absolutize_layer(layer, cwd)


def load_config(
    config_path: str | Path,
    *,
    local_config_path: str | Path | None = None,
    overrides: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    cwd: str | Path | None = None,
) -> LoadedConfig:
    env_map = os.environ if env is None else env
    cwd_path = Path.cwd() if cwd is None else Path(cwd)
    cfg_path = Path(config_path)
    if not cfg_path.is_absolute():
        cfg_path = (cwd_path / cfg_path).resolve()
    if not cfg_path.exists():
        raise FileNotFoundError(f"config file not found: {cfg_path.name}")
    site_dir = cfg_path.parent
    warnings: list[str] = []

    local_path: Path | None = None
    if local_config_path is not None:
        candidate = Path(local_config_path)
        if not candidate.is_absolute():
            candidate = (cwd_path / candidate).resolve()
        if candidate.exists():
            local_path = candidate
        elif str(local_config_path) not in {"atlas.local.yaml"}:
            raise FileNotFoundError(f"local config not found: {candidate.name}")
    else:
        default_local = site_dir / "atlas.local.yaml"
        if default_local.exists():
            local_path = default_local

    # Layer 1: template defaults (relative to site dir).
    defaults: dict[str, Any] = {}

    # Layer 2: public atlas.yaml.
    public_layer = _absolutize_layer(expand_env(_read_yaml(cfg_path), env_map, warnings), site_dir)

    merged = deep_merge(defaults, public_layer)

    # Layer 2.5: optional public site.config.yaml (site name/base/locales).
    site_config_path = cfg_path.parent / "site.config.yaml"
    if site_config_path.exists():
        site_layer_raw = expand_env(_read_yaml(site_config_path), env_map, warnings)
        site_block = site_layer_raw.get("site")
        if isinstance(site_block, dict):
            merged = deep_merge(merged, {"site": site_block})

    # Layer 3: private atlas.local.yaml.
    if local_path is not None:
        local_layer = _absolutize_layer(
            expand_env(_read_yaml(local_path), env_map, warnings), local_path.parent
        )
        merged = deep_merge(merged, local_layer)

    # Layer 4: environment variables.
    merged = deep_merge(merged, _env_overrides(env_map, cwd_path))

    # Layer 5: CLI arguments.
    merged = deep_merge(merged, _cli_layer(overrides, cwd_path))

    # Defaults for path values not provided anywhere.
    config = AppConfig.model_validate(merged)
    if not public_layer.get("paths"):
        # Defaults are relative to the site directory.
        default_paths = {
            "output_dir": str((site_dir / "data").resolve()),
            "media_dir": str((site_dir / "public" / "media").resolve()),
            "state_dir": str((site_dir / "state").resolve()),
            "cache_dir": str((site_dir / ".cache").resolve()),
            "originals_dir": str((site_dir / ".originals").resolve()),
            "logs_dir": str((site_dir / "logs").resolve()),
        }
        updated = config.model_dump()
        for key, value in default_paths.items():
            if key not in merged.get("paths", {}):
                updated["paths"][key] = value
        config = AppConfig.model_validate(updated)
    else:
        # Fill any individually missing path keys relative to the site directory.
        updated = config.model_dump()
        defaults = {
            "output_dir": "data",
            "media_dir": "public/media",
            "state_dir": "state",
            "cache_dir": ".cache",
            "originals_dir": ".originals",
            "logs_dir": "logs",
        }
        for key, rel in defaults.items():
            if key not in merged.get("paths", {}):
                updated["paths"][key] = str((site_dir / rel).resolve())
        config = AppConfig.model_validate(updated)

    return LoadedConfig(
        config=config,
        config_path=cfg_path,
        local_config_path=local_path,
        site_dir=site_dir,
        warnings=warnings,
    )


def config_overrides_from_cli(
    *,
    uids: list[str] | None = None,
    comfyui_root: str | None = None,
    lora_dirs: list[str] | None = None,
    output_dir: str | None = None,
    cache_dir: str | None = None,
    strict_mode: bool | None = None,
    base: str | None = None,
) -> dict[str, Any]:
    """Build a nested override layer using only explicitly supplied CLI values."""
    layer: dict[str, Any] = {}
    if uids:
        layer.setdefault("sources", {}).setdefault("bilibili", {})["uids"] = list(uids)
    models: dict[str, Any] = {}
    if comfyui_root is not None:
        models["comfyui_root"] = comfyui_root
    if lora_dirs:
        models["lora_dirs"] = list(lora_dirs)
    if models:
        layer["models"] = models
    paths: dict[str, Any] = {}
    if output_dir is not None:
        paths["output_dir"] = output_dir
    if cache_dir is not None:
        paths["cache_dir"] = cache_dir
    if paths:
        layer["paths"] = paths
    if strict_mode is not None:
        layer["update"] = {"strict_mode": strict_mode}
    if base is not None:
        layer["site"] = {"base": base}
    return layer
