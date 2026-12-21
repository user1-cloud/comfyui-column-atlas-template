from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from comfyui_column_atlas.metadata.loras import marker_from_filename, normalize_marker

LORA_EXTENSIONS = {".safetensors", ".ckpt", ".pt", ".pth", ".bin"}


@dataclass
class LocalLoraFile:
    full_path: Path
    filename: str
    marker: str
    normalized_marker: str
    size: int
    mtime_ns: int


@dataclass
class DiscoveryResult:
    scan_available: bool
    files: list[LocalLoraFile] = field(default_factory=list)
    by_marker: dict[str, list[LocalLoraFile]] = field(default_factory=dict)
    issues: list[dict[str, str]] = field(default_factory=list)


def discover_local_loras(dirs: list[Path]) -> DiscoveryResult:
    """Recursively scan only the configured LoRA directories (never a whole disk)."""
    if not dirs:
        return DiscoveryResult(scan_available=False)
    files: list[LocalLoraFile] = []
    issues: list[dict[str, str]] = []
    for directory in dirs:
        if not directory.exists() or not directory.is_dir():
            continue
        for root, dirnames, filenames in os.walk(directory, followlinks=False):
            dirnames.sort()
            for filename in sorted(filenames):
                path = Path(root) / filename
                if path.suffix.lower() not in LORA_EXTENSIONS:
                    continue
                try:
                    st = path.stat()
                except OSError:
                    continue
                marker = marker_from_filename(filename)
                if not marker:
                    continue
                files.append(
                    LocalLoraFile(
                        full_path=path,
                        filename=filename,
                        marker=marker,
                        normalized_marker=normalize_marker(marker),
                        size=int(st.st_size),
                        mtime_ns=int(st.st_mtime_ns),
                    )
                )
    files.sort(key=lambda f: (f.normalized_marker, f.filename, str(f.full_path).casefold()))
    by_marker: dict[str, list[LocalLoraFile]] = {}
    for f in files:
        by_marker.setdefault(f.normalized_marker, []).append(f)
    if not files:
        issues.append({"scope": "config", "code": "LOCAL_MODELS_EMPTY"})
    return DiscoveryResult(scan_available=True, files=files, by_marker=by_marker, issues=issues)
