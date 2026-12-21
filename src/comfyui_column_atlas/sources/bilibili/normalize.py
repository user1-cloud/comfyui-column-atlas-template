from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urljoin

from comfyui_column_atlas.sources.base import ColumnSummary, SourceColumn, SourceImage
from comfyui_column_atlas.sources.bilibili.client import (
    HttpResponse,
    decode_js_string,
)

TZ_SHANGHAI = timezone(timedelta(hours=8))
ARTICLE_URL = "https://www.bilibili.com/read/cv{article_id}"


def format_timestamp(value: Any) -> str | None:
    if value is None or value == "":
        return None
    try:
        ts = int(value)
    except (TypeError, ValueError):
        text = str(value).strip()
        return text or None
    if ts <= 0:
        return None
    return datetime.fromtimestamp(ts, tz=TZ_SHANGHAI).isoformat()


def _first(mapping: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return default


def normalize_image_urls(raw: Any) -> list[str]:
    result: list[str] = []
    if isinstance(raw, str):
        raw_list: list[Any] = [raw]
    elif isinstance(raw, list):
        raw_list = raw
    else:
        return result
    for item in raw_list:
        url = ""
        if isinstance(item, str):
            url = item
        elif isinstance(item, dict):
            url = str(_first(item, "url", "img_src", "src", "image_url", default=""))
        url = url.strip()
        if not url:
            continue
        if url.startswith("//"):
            url = "https:" + url
        if url not in result:
            result.append(url)
    return result


def list_item_fingerprint(item: dict[str, Any]) -> str:
    signal = {
        "id": _first(item, "id", "cvid", "cv_id", "article_id"),
        "title": _first(item, "title", default=""),
        "publish_time": _first(item, "publish_time", "ctime", default=0),
        "mtime": _first(item, "mtime", "update_time", default=0),
        "image_urls": normalize_image_urls(_first(item, "image_urls", "images", default=[])),
        "summary": str(_first(item, "summary", default=""))[:200],
    }
    encoded = json.dumps(signal, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def normalize_list_item(uid: str, item: dict[str, Any]) -> ColumnSummary | None:
    article_id = _first(item, "id", "cvid", "cv_id", "article_id")
    if article_id is None:
        return None
    article_id = str(article_id)
    title = str(_first(item, "title", default="")).strip() or f"cv{article_id}"
    author = item.get("author") if isinstance(item.get("author"), dict) else {}
    author_name = str(_first(item, "author_name", default="") or author.get("name", "") or "")
    cover = ""
    cover_urls = normalize_image_urls(_first(item, "banner_url", "cover", "image_urls", default=[]))
    if cover_urls:
        cover = cover_urls[0]
    url = str(_first(item, "url", default="")) or ARTICLE_URL.format(article_id=article_id)
    return ColumnSummary(
        author_uid=str(uid),
        article_id=article_id,
        title=title,
        url=url,
        published_at=format_timestamp(_first(item, "publish_time", "ctime", "pub_time")),
        updated_at=format_timestamp(_first(item, "mtime", "update_time")),
        summary=str(_first(item, "summary", default="") or ""),
        cover_url=cover or None,
        fingerprint=list_item_fingerprint(item),
        author_name=author_name,
    )


def normalize_viewinfo(
    uid: str,
    article_id: str,
    payload: dict[str, Any],
    *,
    fallback: ColumnSummary | None = None,
) -> tuple[dict[str, Any], list[tuple[str, int | None, int | None]]]:
    """Normalize viewinfo payload; returns (metadata dict, image candidates)."""
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    assert isinstance(data, dict)
    title = str(_first(data, "title", default="") or (fallback.title if fallback else "")).strip()
    author_field = data.get("author")
    if isinstance(author_field, dict):
        author_name = str(author_field.get("name") or "").strip()
    else:
        author_name = str(_first(data, "author_name", default="") or "").strip()
    if not author_name and isinstance(author_field, str):
        author_name = author_field.strip()
    if not author_name and fallback:
        author_name = fallback.author_name
    image_urls = normalize_image_urls(_first(data, "image_urls", "origin_image_urls", default=[]))
    banner = normalize_image_urls(_first(data, "banner_url", default=[]))
    cover_url = banner[0] if banner else (image_urls[0] if image_urls else None)
    metadata = {
        "title": title or (fallback.title if fallback else f"cv{article_id}"),
        "author_name": author_name,
        "published_at": format_timestamp(_first(data, "publish_time", "ctime"))
        or (fallback.published_at if fallback else None),
        "updated_at": format_timestamp(_first(data, "mtime", "update_time"))
        or (fallback.updated_at if fallback else None),
        "cover_url": cover_url,
        "summary": str(
            _first(data, "summary", "desc", default="") or (fallback.summary if fallback else "")
        ),
        "url": ARTICLE_URL.format(article_id=article_id),
    }
    candidates: list[tuple[str, int | None, int | None]] = [
        (u, None, None)
        for u in (_first(data, "image_urls", "origin_image_urls", default=[]) or [])
        if isinstance(u, str)
    ]
    normalized: list[tuple[str, int | None, int | None]] = []
    for url, w, h in candidates:
        if url.startswith("//"):
            url = "https:" + url
        if url and url not in [x[0] for x in normalized]:
            normalized.append((url, w, h))
    return metadata, normalized


def extract_initial_state(html_text: str) -> dict[str, Any]:
    import re

    match = re.search(
        r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\})\s*;\s*\(function", html_text, re.DOTALL
    )
    if not match:
        match = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\})\s*;", html_text, re.DOTALL)
    if not match:
        return {}
    raw = decode_js_string(match.group(1).replace("\\u002F", "/"))
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def extract_page_metadata(html_text: str, article_id: str) -> dict[str, str]:
    import re

    meta: dict[str, str] = {}
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html_text, re.IGNORECASE | re.DOTALL)
    if title_match:
        import html as html_lib

        title = html_lib.unescape(title_match.group(1))
        title = re.sub(r"\s*[-_]\s*哔哩哔哩.*$", "", title).strip()
        if title:
            meta["title"] = title
    import html as html_lib

    for prop, key in (("og:title", "og_title"), ("og:image", "og_image")):
        m = re.search(
            rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+content=["\']([^"\']+)["\']',
            html_text,
            re.IGNORECASE,
        )
        if m:
            meta[key] = html_lib.unescape(m.group(1))
    return meta


def build_source_column(
    uid: str,
    article_id: str,
    meta: dict[str, Any],
    image_candidates: list[tuple[str, int | None, int | None]],
) -> SourceColumn:
    images: list[SourceImage] = []
    seen: set[str] = set()
    for url, w, h in image_candidates:
        if url in seen:
            continue
        seen.add(url)
        images.append(SourceImage(url=url, ordinal=len(images), width=w, height=h))
    fingerprint_payload = {
        "uid": str(uid),
        "article_id": str(article_id),
        "title": meta.get("title") or "",
        "published_at": meta.get("published_at") or "",
        "updated_at": meta.get("updated_at") or "",
        "cover_url": meta.get("cover_url") or "",
        "images": [img.url for img in images],
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return SourceColumn(
        author_uid=str(uid),
        author_name=str(meta.get("author_name") or ""),
        article_id=str(article_id),
        title=str(meta.get("title") or f"cv{article_id}"),
        url=str(meta.get("url") or ARTICLE_URL.format(article_id=article_id)),
        published_at=meta.get("published_at"),
        updated_at=meta.get("updated_at"),
        cover_url=meta.get("cover_url"),
        images=images,
        source_fingerprint=fingerprint,
        summary=str(meta.get("summary") or ""),
    )


def parse_viewinfo_response(response: HttpResponse) -> dict[str, Any]:
    return response.json()


def resolve_image_url(base: str, url: str) -> str:
    if url.startswith("//"):
        return "https:" + url
    return urljoin(base, url)
