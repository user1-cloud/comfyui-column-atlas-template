"""Import a pre-downloaded local Bilibili archive (清单.json + 专栏 folders).

This is the offline entry point of the collector layer: it registers column
metadata and copies original images into the private originals store. It never
parses workflow metadata.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from comfyui_column_atlas.collector.common import (
    CollectedImage,
    CollectorReport,
    upsert_column,
)
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import OriginalStore

_BEIJING = timezone(timedelta(hours=8))


def _iso_beijing(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(text[:19] if "%H" in fmt else text[:10], fmt)
            return dt.replace(tzinfo=_BEIJING).isoformat()
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_BEIJING)
        return dt.isoformat()
    except ValueError:
        return None


def _safe_rel_path(root: Path, folder: str, filename: str) -> Path | None:
    if not folder or not filename:
        return None
    candidate = (root / folder / filename).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def collect_archive(
    *,
    root: str | Path,
    store: ColumnStore,
    originals: OriginalStore,
    report: CollectorReport | None = None,
) -> CollectorReport:
    report = report or CollectorReport()
    root_path = Path(root).resolve()
    manifest_path = root_path / "清单.json"
    if not manifest_path.is_file():
        report.errors.append(f"archive manifest not found: {manifest_path.name}")
        return report
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        report.errors.append(f"archive manifest unreadable: {exc.__class__.__name__}")
        return report
    if not isinstance(manifest, dict):
        report.errors.append("archive manifest is not an object")
        return report

    up_raw: Any = manifest.get("up")
    up: dict[str, Any] = up_raw if isinstance(up_raw, dict) else {}
    uid = str(up.get("mid") or "")
    author_name = str(up.get("name") or "")
    if not uid:
        report.errors.append("archive manifest has no up.mid")
        return report

    articles = [a for a in manifest.get("articles", []) if isinstance(a, dict)]
    images_by_cvid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in manifest.get("images", []):
        if not isinstance(item, dict):
            continue
        if str(item.get("kind") or "") != "正文图":
            continue
        cvid = str(item.get("cvid") or "")
        if cvid:
            images_by_cvid[cvid].append(item)
    for cvid in images_by_cvid:
        images_by_cvid[cvid].sort(key=lambda i: int(i.get("index") or 0))

    for article in articles:
        cvid = str(article.get("cvid") or "")
        if not cvid:
            continue
        collected: list[CollectedImage] = []
        for item in images_by_cvid.get(cvid, []):
            url = str(item.get("url") or "")
            if not url:
                continue
            width = item.get("width") if item.get("width") is not None else item.get("api_width")
            height = (
                item.get("height") if item.get("height") is not None else item.get("api_height")
            )
            sha: str | None = None
            path = _safe_rel_path(
                root_path, str(item.get("folder") or ""), str(item.get("filename") or "")
            )
            if bool(item.get("download_ok", True)) and path is not None and path.is_file():
                _stored, sha = originals.register_existing_path(url, path)
            else:
                report.errors.append(
                    f"archive image missing: {article.get('folder')}/{item.get('filename')}"
                )
            collected.append(
                CollectedImage(
                    url=url,
                    width=int(width) if isinstance(width, (int, float)) else None,
                    height=int(height) if isinstance(height, (int, float)) else None,
                    sha256=sha,
                )
            )
        published = _iso_beijing(article.get("publish_time"))
        ref = f"{uid}/{cvid}"
        try:
            status = upsert_column(
                store=store,
                uid=uid,
                author_name=author_name,
                article_id=cvid,
                title=str(article.get("title") or f"cv{cvid}"),
                url=str(article.get("url") or f"https://www.bilibili.com/read/cv{cvid}"),
                published_at=published,
                updated_at=published,
                images=collected,
                opus_id=str(article.get("opus_id") or "") or None,
            )
        except Exception as exc:  # keep other columns importable
            report.errors.append(f"{ref}: {exc.__class__.__name__}")
            continue
        if status == "added":
            report.added.append(ref)
        elif status == "updated":
            report.updated.append(ref)
        else:
            report.unchanged.append(ref)

    originals.save()
    return report
