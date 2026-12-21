"""Local one-press pipeline: collect Bilibili columns -> parse images -> publish site data.

Triggered manually by the maintainer on their own computer (``atlas sync``).
It is never run by GitHub Actions or any scheduler in the repository. Each step
also stays separately callable:
    atlas collect  (layer 3)
    atlas parse    (layer 2)
    atlas publish  (layer 1)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from comfyui_column_atlas.collector.bilibili import collect_bilibili
from comfyui_column_atlas.config.models import AppConfig
from comfyui_column_atlas.config.paths import ResolvedPaths
from comfyui_column_atlas.parser.fill import fill_column
from comfyui_column_atlas.site.publish import PublishOptions, publish_site
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import OriginalStore, read_json, write_json_atomic


@dataclass
class SyncResult:
    collect: dict[str, Any] = field(default_factory=dict)
    parse: list[dict[str, Any]] = field(default_factory=list)
    publish: dict[str, Any] | None = None
    error: str | None = None
    exit_code: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "collect": self.collect,
            "parse": self.parse,
            "publish": self.publish,
            "error": self.error,
            "exit_code": self.exit_code,
        }


def _parse_state_path(paths: ResolvedPaths) -> Path:
    return paths.cache_dir / "parser_state.json"


def load_parse_state(paths: ResolvedPaths) -> dict[str, list[str]]:
    raw = read_json(_parse_state_path(paths))
    if not isinstance(raw, dict) or not isinstance(raw.get("columns"), dict):
        return {}
    return {str(k): [str(u) for u in v] for k, v in raw["columns"].items() if isinstance(v, list)}


def save_parse_state(paths: ResolvedPaths, state: dict[str, list[str]]) -> None:
    write_json_atomic(
        _parse_state_path(paths),
        {"columns": {k: state[k] for k in sorted(state)}},
    )


def pending_columns(
    store: ColumnStore,
    paths: ResolvedPaths,
    *,
    changed: list[str] | None = None,
    force: bool = False,
) -> list[tuple[str, str]]:
    if force:
        return store.list_column_refs()
    state = load_parse_state(paths)
    changed_set = set(changed or [])
    pending: list[tuple[str, str]] = []
    for uid, article_id in store.list_column_refs():
        ref = f"{uid}/{article_id}"
        detail = store.load_column(uid, article_id)
        if detail is None:
            continue
        urls = [image.original_url for image in sorted(detail.images, key=lambda i: i.ordinal)]
        if ref in changed_set or state.get(ref) != urls:
            pending.append((uid, article_id))
    return pending


def run_sync(
    *,
    config: AppConfig,
    paths: ResolvedPaths,
    site_dir: Path,
    env: Mapping[str, str] | None = None,
    uids: list[str] | None = None,
    cookie: str | None = None,
    refresh: bool = False,
    force_parse: bool = False,
    force_media: bool = False,
    publish: bool = True,
) -> SyncResult:
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    result = SyncResult()

    report = collect_bilibili(
        config=config.sources.bilibili,
        paths=paths,
        store=store,
        originals=originals,
        uids=uids,
        cookie=cookie,
        refresh=refresh,
    )
    result.collect = report.to_dict()

    state = load_parse_state(paths)
    targets = pending_columns(store, paths, changed=report.changed, force=force_parse)
    for uid, article_id in targets:
        detail = store.load_column(uid, article_id)
        try:
            outcome = fill_column(
                store=store,
                uid=uid,
                article_id=article_id,
                config=config,
                paths=paths,
            )
        except Exception as exc:
            result.parse.append(
                {"uid": uid, "article_id": article_id, "error": f"{exc.__class__.__name__}: {exc}"}
            )
            continue
        entry = outcome.to_dict()
        result.parse.append(entry)
        if detail is not None:
            state[f"{uid}/{article_id}"] = [
                image.original_url for image in sorted(detail.images, key=lambda i: i.ordinal)
            ]
    save_parse_state(paths, state)

    if publish:
        pub = publish_site(
            config=config,
            paths=paths,
            site_dir=site_dir,
            env=env,
            options=PublishOptions(render_media=True, force_media=force_media),
        )
        result.publish = pub.report
        if pub.error:
            result.error = pub.error
        result.exit_code = pub.exit_code

    return result
