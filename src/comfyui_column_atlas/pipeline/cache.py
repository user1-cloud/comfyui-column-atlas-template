from __future__ import annotations

import json
import os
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


def _sniff_extension(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".img"


class HttpCache:
    """Private raw HTTP cache (ignored directory)."""

    def __init__(self, cache_dir: Path) -> None:
        self.root = cache_dir / "http"

    def _list_path(self, uid: str) -> Path:
        return self.root / "list" / f"{uid}.json"

    def _detail_path(self, uid: str, article_id: str) -> Path:
        return self.root / "detail" / f"{uid}_{article_id}.json"

    def read_list(self, uid: str) -> dict[str, Any] | None:
        data = read_json(self._list_path(uid))
        return data if isinstance(data, dict) else None

    def write_list(self, uid: str, payload: dict[str, Any]) -> None:
        write_json_atomic(self._list_path(uid), payload)

    def read_detail(self, uid: str, article_id: str) -> dict[str, Any] | None:
        data = read_json(self._detail_path(uid, article_id))
        return data if isinstance(data, dict) else None

    def write_detail(self, uid: str, article_id: str, payload: dict[str, Any]) -> None:
        write_json_atomic(self._detail_path(uid, article_id), payload)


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

    def get_existing(self, url: str) -> tuple[Path, str] | None:
        entry = self.index.get(url)
        if not isinstance(entry, dict):
            return None
        sha = entry.get("sha256")
        filename = entry.get("filename")
        if not isinstance(sha, str) or not isinstance(filename, str) or not filename:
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
            return path, sha
        return None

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


class CacheLayer:
    def __init__(self, cache_dir: Path, parser_version: str) -> None:
        self.http = HttpCache(cache_dir)
        self.metadata = MetadataCache(cache_dir, parser_version)
        self.media = MediaCache(cache_dir)
        self.cache_dir = cache_dir

    def save(self) -> None:
        self.metadata.save()
        self.media.save()
