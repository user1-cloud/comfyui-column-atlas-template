from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from comfyui_column_atlas.config.models import AppConfig


@dataclass
class ResolvedPaths:
    output_dir: Path
    media_dir: Path
    state_dir: Path
    cache_dir: Path
    originals_dir: Path
    logs_dir: Path

    @property
    def thumb_dir(self) -> Path:
        return self.media_dir / "thumb"

    @property
    def preview_dir(self) -> Path:
        return self.media_dir / "preview"


def resolve_paths(config: AppConfig) -> ResolvedPaths:
    p = config.paths
    return ResolvedPaths(
        output_dir=Path(p.output_dir),
        media_dir=Path(p.media_dir),
        state_dir=Path(p.state_dir),
        cache_dir=Path(p.cache_dir),
        originals_dir=Path(p.originals_dir),
        logs_dir=Path(p.logs_dir),
    )


def ensure_dirs(paths: ResolvedPaths, *, dry_run: bool = False) -> None:
    if dry_run:
        return
    for directory in (
        paths.output_dir,
        paths.media_dir,
        paths.thumb_dir,
        paths.preview_dir,
        paths.state_dir,
        paths.cache_dir,
        paths.originals_dir,
        paths.logs_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)


@dataclass
class LoraDirResolution:
    status: str  # ok | not_configured | missing | unreadable | empty
    dirs: list[Path] = field(default_factory=list)
    issues: list[dict[str, str]] = field(default_factory=list)


def _readable_dir(path: Path) -> tuple[bool, str | None]:
    if not path.exists():
        return False, "missing"
    if not path.is_dir():
        return False, "missing"
    try:
        with os.scandir(path) as it:
            next(it, None)
        return True, None
    except PermissionError:
        return False, "unreadable"
    except OSError:
        return False, "unreadable"


def resolve_lora_dirs(config: AppConfig) -> LoraDirResolution:
    """Resolve LoRA directories without recursively scanning the whole disk."""
    result = LoraDirResolution(status="not_configured")
    explicit = [Path(d) for d in config.models.lora_dirs]
    candidates: list[tuple[Path, str]] = []

    if explicit:
        candidates.extend((d, "explicit") for d in explicit)
    elif config.models.comfyui_root:
        root = Path(config.models.comfyui_root)
        if not root.exists() or not root.is_dir():
            result.issues.append({"code": "COMFYUI_ROOT_NOT_FOUND", "scope": "config"})
            result.status = "missing"
            return result
        for name in ("loras", "Lora", "lora"):
            candidates.append((root / "models" / name, "comfyui_root"))

    if not candidates:
        return result

    saw_existing = False
    saw_unreadable = False
    for directory, _origin in candidates:
        ok, reason = _readable_dir(directory)
        if ok:
            saw_existing = True
            if directory not in result.dirs:
                result.dirs.append(directory)
        elif reason == "unreadable":
            saw_unreadable = True
            result.issues.append({"code": "LORA_DIR_UNREADABLE", "scope": "config"})
        else:
            # Explicit non-existent dirs are reported; candidate lookup under
            # comfyui_root simply means that layout is not used.
            if _origin == "explicit":
                result.issues.append({"code": "LORA_DIR_NOT_FOUND", "scope": "config"})

    if result.dirs:
        result.status = "ok"
    elif saw_unreadable:
        result.status = "unreadable"
    elif saw_existing:
        result.status = "empty"
    else:
        result.status = "missing"
    return result
