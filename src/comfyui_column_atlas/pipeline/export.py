from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def stable_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


@dataclass
class ExportResult:
    changed: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    written: list[str] = field(default_factory=list)


def diff_output(output_dir: Path, files: dict[str, str]) -> ExportResult:
    result = ExportResult()
    existing: set[str] = set()
    if output_dir.exists():
        for path in output_dir.rglob("*"):
            if path.is_file():
                existing.add(str(path.relative_to(output_dir)).replace("\\", "/"))
    for rel in sorted(files):
        target = output_dir / rel
        if not target.exists():
            result.changed.append(rel)
        else:
            try:
                if target.read_text(encoding="utf-8") != files[rel]:
                    result.changed.append(rel)
            except OSError:
                result.changed.append(rel)
    result.deleted = sorted(existing - set(files))
    return result


def write_output_atomic(output_dir: Path, files: dict[str, str]) -> ExportResult:
    """Write every file into a staging directory, then swap it into place atomically."""
    result = diff_output(output_dir, files)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = output_dir.parent / f".{output_dir.name}.staging-{os.getpid()}"
    backup = output_dir.parent / f".{output_dir.name}.backup-{os.getpid()}"
    if staging.exists():
        shutil.rmtree(staging)
    if backup.exists():
        shutil.rmtree(backup)
    for rel in sorted(files):
        target = staging / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(files[rel])
    moved_old = False
    try:
        if output_dir.exists():
            os.replace(output_dir, backup)
            moved_old = True
        os.replace(staging, output_dir)
    except Exception:
        if moved_old and backup.exists() and not output_dir.exists():
            os.replace(backup, output_dir)
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True)
    result.written = list(result.changed)
    return result


def prune_orphan_media(
    media_dir: Path, referenced_paths: set[str], *, dry_run: bool = False
) -> list[str]:
    """Remove thumb/preview files left over from earlier runs (never originals)."""
    removed: list[str] = []
    for sub in ("thumb", "preview"):
        directory = media_dir / sub
        if not directory.exists():
            continue
        for path in sorted(directory.iterdir()):
            if not path.is_file():
                continue
            rel = f"media/{sub}/{path.name}"
            if rel not in referenced_paths:
                removed.append(rel)
                if not dry_run:
                    path.unlink(missing_ok=True)
    return removed


def write_text_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)
