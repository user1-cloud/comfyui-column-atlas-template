from __future__ import annotations

import json
import os
import time
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from comfyui_column_atlas import SCHEMA_VERSION
from comfyui_column_atlas.pipeline.cache import read_json, write_json_atomic

LOCK_STALE_SECONDS = 2 * 60 * 60


@dataclass
class State:
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def columns(self) -> dict[str, dict[str, Any]]:
        value = self.raw.setdefault("columns", {})
        return value if isinstance(value, dict) else self.raw.setdefault("columns", {})

    @columns.setter
    def columns(self, value: dict[str, dict[str, Any]]) -> None:
        self.raw["columns"] = value

    @property
    def models(self) -> dict[str, dict[str, Any]]:
        value = self.raw.setdefault("models", {})
        return value if isinstance(value, dict) else self.raw.setdefault("models", {})

    @models.setter
    def models(self, value: dict[str, dict[str, Any]]) -> None:
        self.raw["models"] = value

    @property
    def aliases(self) -> dict[str, str]:
        value = self.raw.setdefault("model_aliases", {})
        return value if isinstance(value, dict) else self.raw.setdefault("model_aliases", {})

    @aliases.setter
    def aliases(self, value: dict[str, str]) -> None:
        self.raw["model_aliases"] = value

    @property
    def list_snapshots(self) -> dict[str, list[dict[str, Any]]]:
        value = self.raw.setdefault("list_snapshots", {})
        return value if isinstance(value, dict) else self.raw.setdefault("list_snapshots", {})

    @property
    def adapter_versions(self) -> dict[str, Any]:
        value = self.raw.setdefault("adapter_versions", {})
        return value if isinstance(value, dict) else self.raw.setdefault("adapter_versions", {})

    @adapter_versions.setter
    def adapter_versions(self, value: dict[str, Any]) -> None:
        self.raw["adapter_versions"] = value

    def column_key(self, uid: str, article_id: str) -> str:
        return f"{uid}:{article_id}"


def default_state() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "adapter_versions": {},
        "columns": {},
        "list_snapshots": {},
        "models": {},
        "model_aliases": {},
    }


def load_state(state_dir: Path) -> State:
    path = state_dir / "state.json"
    raw = read_json(path)
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        raw = default_state()
    else:
        for key, value in default_state().items():
            raw.setdefault(key, value)
    return State(raw=raw)


def state_payload(state: State, adapter_versions: dict[str, Any]) -> dict[str, Any]:
    """Return a deterministic (sorted-key) public-safe state document."""
    payload = {
        "schema_version": SCHEMA_VERSION,
        "adapter_versions": dict(sorted(adapter_versions.items())),
        "columns": {k: state.columns[k] for k in sorted(state.columns)},
        "list_snapshots": {k: state.list_snapshots[k] for k in sorted(state.list_snapshots)},
        "model_aliases": {k: state.aliases[k] for k in sorted(state.aliases)},
        "models": {k: state.models[k] for k in sorted(state.models)},
    }
    return payload


def save_state(state_dir: Path, state: State, adapter_versions: dict[str, Any]) -> None:
    write_json_atomic(state_dir / "state.json", state_payload(state, adapter_versions))


class StateLock(AbstractContextManager["StateLock"]):
    """Small cross-process lock stored in the private cache directory."""

    def __init__(self, cache_dir: Path) -> None:
        self.path = cache_dir / "atlas.lock"
        self.acquired = False

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                age = time.time() - self.path.stat().st_mtime
                if age > LOCK_STALE_SECONDS:
                    self.path.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise RuntimeError(
                "another atlas update is already running (lock file exists)"
            ) from exc
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "started_at": int(time.time())}, fh)
        self.acquired = True

    def release(self) -> None:
        if self.acquired:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
            self.acquired = False

    def __enter__(self) -> StateLock:
        self.acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()
