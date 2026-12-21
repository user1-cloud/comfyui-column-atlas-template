from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

CHUNK_SIZE = 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


class HashCache:
    """SHA256 cache keyed by absolute path; only lives in the ignored private cache dir."""

    def __init__(self, cache_path: Path) -> None:
        self.cache_path = cache_path
        self.data: dict[str, dict[str, Any]] = {}
        if cache_path.exists():
            try:
                loaded = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data = loaded
            except (OSError, ValueError):
                self.data = {}

    def save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            self.cache_path,
            json.dumps(self.data, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        )

    @staticmethod
    def _stat_id(path: Path) -> dict[str, int]:
        st = path.stat()
        return {
            "size": int(st.st_size),
            "mtime_ns": int(st.st_mtime_ns),
            "ino": int(getattr(st, "st_ino", 0)),
        }

    def sha256_file(self, path: Path, *, force: bool = False) -> str:
        key = str(path.resolve())
        stat_id = self._stat_id(path)
        entry = self.data.get(key)
        if not force and isinstance(entry, dict):
            if all(entry.get(k) == v for k, v in stat_id.items()) and isinstance(
                entry.get("sha256"), str
            ):
                return entry["sha256"]
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(CHUNK_SIZE)
                if not chunk:
                    break
                digest.update(chunk)
        sha = digest.hexdigest()
        self.data[key] = {**stat_id, "sha256": sha}
        return sha
