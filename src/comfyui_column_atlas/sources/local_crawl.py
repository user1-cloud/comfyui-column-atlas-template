from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from comfyui_column_atlas.sources.base import (
    ColumnSummary,
    ListResult,
    SourceColumn,
    SourceError,
    SourceImage,
)

_BEIJING = timezone(timedelta(hours=8))
_IMAGE_LINE_RE = re.compile(r"^!\[[^\]]*\]\([^)]*\)\s*$")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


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


def _extract_summary(root: Path, folder: str) -> str:
    if not folder:
        return ""
    md_path = root / folder / "专栏.md"
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return ""
    if "## 正文" in text:
        text = text.split("## 正文", 1)[1]
    lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _IMAGE_LINE_RE.match(line) or line.startswith(("#", "- ", "> ")):
            continue
        line = _MD_LINK_RE.sub(r"\1", line)
        line = line.replace("**", "").replace("__", "").strip()
        if line:
            lines.append(line)
    summary = " ".join(lines).strip()
    return summary[:400]


def _safe_rel_path(root: Path, folder: str, filename: str) -> Path | None:
    if not folder or not filename:
        return None
    candidate = (root / folder / filename).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


class LocalCrawlSource:
    """Read a pre-crawled local folder (清单.json + article folders) without any network access."""

    version = "local-crawl-1"
    is_local = True
    source_id = "local"

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        manifest_path = self.root / "清单.json"
        if not manifest_path.is_file():
            raise SourceError(
                "LOCAL_MANIFEST_NOT_FOUND",
                f"本地清单不存在: {manifest_path}",
                retryable=False,
            )
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise SourceError(
                "LOCAL_MANIFEST_INVALID",
                f"无法读取本地清单: {exc}",
                retryable=False,
            ) from exc
        if not isinstance(manifest, dict):
            raise SourceError("LOCAL_MANIFEST_INVALID", "本地清单格式无效", retryable=False)

        up_raw: Any = manifest.get("up")
        up: dict[str, Any] = up_raw if isinstance(up_raw, dict) else {}
        self.author_name = str(up.get("name") or "")
        self.uid = str(up.get("mid") or "")
        self.uids = [self.uid] if self.uid else []

        raw_articles: Any = manifest.get("articles")
        raw_images: Any = manifest.get("images")
        self._articles: list[dict[str, Any]] = (
            [a for a in raw_articles if isinstance(a, dict)]
            if isinstance(raw_articles, list)
            else []
        )
        self._images_by_cvid: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._file_by_url: dict[str, Path] = {}
        for item in raw_images if isinstance(raw_images, list) else []:
            if not isinstance(item, dict):
                continue
            if not item.get("download_ok", True):
                continue
            cvid = str(item.get("cvid") or "")
            if cvid:
                self._images_by_cvid[cvid].append(item)
            url = str(item.get("url") or "")
            path = _safe_rel_path(
                self.root, str(item.get("folder") or ""), str(item.get("filename") or "")
            )
            if url and path is not None:
                self._file_by_url[url] = path

        for cvid in self._images_by_cvid:
            self._images_by_cvid[cvid].sort(
                key=lambda i: (str(i.get("kind") or "") != "正文图", int(i.get("index") or 0))
            )

    def _body_images(self, cvid: str) -> list[dict[str, Any]]:
        return [
            i for i in self._images_by_cvid.get(cvid, []) if str(i.get("kind") or "") == "正文图"
        ]

    def _fingerprint(self, article: dict[str, Any]) -> str:
        cvid = str(article.get("cvid") or "")
        body = [
            {
                "url": i.get("url"),
                "filename": i.get("filename"),
                "sha1": i.get("sha1"),
            }
            for i in self._body_images(cvid)
        ]
        payload = {
            "cvid": cvid,
            "title": article.get("title"),
            "url": article.get("url"),
            "publish_time": article.get("publish_time"),
            "images": body,
        }
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

    def _summary_for(self, article: dict[str, Any]) -> ColumnSummary:
        cvid = str(article.get("cvid") or "")
        folder = str(article.get("folder") or "")
        published = _iso_beijing(article.get("publish_time"))
        return ColumnSummary(
            author_uid=self.uid,
            article_id=cvid,
            title=str(article.get("title") or f"cv{cvid}"),
            url=str(article.get("url") or f"https://www.bilibili.com/read/cv{cvid}"),
            published_at=published,
            updated_at=published,
            summary=_extract_summary(self.root, folder),
            cover_url=None,
            fingerprint=self._fingerprint(article),
            author_name=self.author_name,
        )

    def list_columns(self, uid: str) -> ListResult:
        if self.uid and uid and str(uid) != self.uid:
            return ListResult(uid=str(uid), items=[], from_cache=False)
        items = [self._summary_for(a) for a in self._articles if str(a.get("cvid") or "")]
        return ListResult(uid=self.uid or str(uid), items=items, from_cache=False)

    def fetch_column(
        self, uid: str, article_id: str, summary: ColumnSummary | None = None
    ) -> SourceColumn:
        article = next(
            (a for a in self._articles if str(a.get("cvid") or "") == str(article_id)), None
        )
        if article is None:
            raise SourceError(
                "LOCAL_ARTICLE_NOT_FOUND",
                f"本地数据中没有专栏 cv{article_id}",
                retryable=False,
            )
        s = summary or self._summary_for(article)
        images: list[SourceImage] = []
        for ordinal, item in enumerate(self._body_images(str(article_id))):
            url = str(item.get("url") or "")
            if not url:
                continue
            width = item.get("width") or item.get("api_width")
            height = item.get("height") or item.get("api_height")
            images.append(
                SourceImage(
                    url=url,
                    ordinal=ordinal,
                    width=int(width) if isinstance(width, (int, float)) else None,
                    height=int(height) if isinstance(height, (int, float)) else None,
                )
            )
        return SourceColumn(
            author_uid=self.uid,
            author_name=self.author_name,
            article_id=str(article_id),
            title=s.title,
            url=s.url,
            published_at=s.published_at,
            updated_at=s.updated_at,
            cover_url=None,
            images=images,
            source_fingerprint=s.fingerprint,
            summary=s.summary,
        )

    def fetch_image(self, url: str) -> bytes:
        path = self._file_by_url.get(url)
        if path is None:
            raise SourceError(
                "LOCAL_IMAGE_NOT_FOUND",
                f"本地图片不存在: {url[:120]}",
                retryable=False,
            )
        try:
            return path.read_bytes()
        except OSError as exc:
            raise SourceError(
                "LOCAL_IMAGE_READ_FAILED",
                f"无法读取本地图片: {path.name}: {exc}",
                retryable=False,
            ) from exc
