"""Private cache storage and atomic file helpers.

Cache and originals live only in ignored local directories. Nothing in this
module is ever published as-is.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from comfyui_column_atlas.models.hashing import sha256_bytes


def read_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(tmp, path)


def stable_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def write_text_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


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
    """Remove generated preview files left over from earlier runs (never originals).

    Also cleans the legacy ``thumb/`` directory that older versions rendered
    alongside ``preview/``; the site now keeps a single WebP per image.
    """
    removed: list[str] = []
    for sub in ("preview", "thumb"):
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


def _sniff_extension(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".img"


class MetadataCache:
    """Cached parse result keyed by image content hash + parser version."""

    def __init__(self, cache_dir: Path, parser_version: str) -> None:
        self.path = cache_dir / "metadata_cache.json"
        self.parser_version = parser_version
        raw = read_json(self.path)
        self.entries: dict[str, dict[str, Any]] = {}
        if isinstance(raw, dict):
            if raw.get("parser_version") == parser_version and isinstance(raw.get("entries"), dict):
                self.entries = raw["entries"]

    def key(self, image_sha256: str) -> str:
        return f"{self.parser_version}:{image_sha256}"

    def get(self, image_sha256: str) -> dict[str, Any] | None:
        entry = self.entries.get(self.key(image_sha256))
        return entry if isinstance(entry, dict) else None

    def put(self, image_sha256: str, result: dict[str, Any]) -> None:
        self.entries[self.key(image_sha256)] = result

    def save(self) -> None:
        write_json_atomic(
            self.path, {"parser_version": self.parser_version, "entries": self.entries}
        )


class OriginalStore:
    """Originals live only in the ignored originals directory, indexed by URL."""

    def __init__(self, cache_dir: Path, originals_dir: Path) -> None:
        self.path = cache_dir / "originals_index.json"
        self.originals_dir = originals_dir
        raw = read_json(self.path)
        self.index: dict[str, dict[str, str]] = raw if isinstance(raw, dict) else {}

    def _resolve_filename(self, filename: str) -> Path | None:
        if not isinstance(filename, str) or not filename:
            return None
        if "\\" in filename or filename.startswith("/") or ".." in filename:
            return None
        parts = [p for p in filename.split("/") if p]
        if len(parts) > 2 or any(p in ("", ".", "..") for p in parts):
            return None
        path = self.originals_dir / filename
        try:
            path.resolve().relative_to(self.originals_dir.resolve())
        except ValueError:
            return None
        if path.exists() and path.is_file():
            return path
        return None

    def get_existing(self, url: str) -> tuple[Path, str] | None:
        entry = self.index.get(url)
        if not isinstance(entry, dict):
            return None
        sha = entry.get("sha256")
        filename = entry.get("filename")
        if not isinstance(sha, str):
            return None
        path = self._resolve_filename(filename)  # type: ignore[arg-type]
        if path is None:
            return None
        return path, sha

    def store_bytes(self, url: str, data: bytes) -> tuple[Path, str]:
        sha = sha256_bytes(data)
        ext = _sniff_extension(data)
        filename = f"{sha[:2]}/{sha}{ext}"
        path = self.originals_dir / filename
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
            tmp.write_bytes(data)
            os.replace(tmp, path)
        if url:
            self.index[url] = {"sha256": sha, "filename": filename}
        return path, sha

    def register_existing_path(
        self, url: str, path: Path, sha: str | None = None
    ) -> tuple[Path, str]:
        data = path.read_bytes()
        actual_sha = sha or sha256_bytes(data)
        ext = path.suffix.lower() or _sniff_extension(data)
        filename = f"{actual_sha[:2]}/{actual_sha}{ext}"
        dest = self.originals_dir / filename
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        if url:
            self.index[url] = {"sha256": actual_sha, "filename": filename}
        return dest, actual_sha

    def save(self) -> None:
        write_json_atomic(self.path, self.index)


class MediaCache:
    def __init__(self, cache_dir: Path) -> None:
        self.path = cache_dir / "media_cache.json"
        raw = read_json(self.path)
        self.entries: dict[str, dict[str, Any]] = raw if isinstance(raw, dict) else {}

    def get(self, image_id: str) -> dict[str, Any] | None:
        entry = self.entries.get(image_id)
        return entry if isinstance(entry, dict) else None

    def put(self, image_id: str, entry: dict[str, Any]) -> None:
        self.entries[image_id] = entry

    def save(self) -> None:
        write_json_atomic(self.path, self.entries)
