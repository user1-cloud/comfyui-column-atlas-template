from __future__ import annotations

import html as html_lib
from typing import Any

from comfyui_column_atlas.sources.base import ColumnSummary, ListResult, SourceColumn, SourceError
from comfyui_column_atlas.sources.bilibili.client import (
    BilibiliClient,
    decode_js_string,
    parse_article_html_images,
)
from comfyui_column_atlas.sources.bilibili.normalize import (
    ARTICLE_URL,
    build_source_column,
    extract_page_metadata,
    normalize_list_item,
    normalize_viewinfo,
)

ADAPTER_VERSION = "bilibili-1"
MAX_PAGES = 50


class BilibiliSource:
    version = ADAPTER_VERSION

    def __init__(self, client: BilibiliClient, *, page_size: int = 30) -> None:
        self.client = client
        self.page_size = page_size

    def list_columns(self, uid: str) -> ListResult:
        items: list[ColumnSummary] = []
        seen: set[str] = set()
        total: int | None = None
        for page in range(1, MAX_PAGES + 1):
            payload = self.client.get_json(
                "/x/space/article",
                {
                    "mid": str(uid),
                    "pn": page,
                    "ps": self.page_size,
                    "sort": "publish_time",
                },
            )
            self._raise_for_payload(payload)
            data = payload.get("data")
            if not isinstance(data, dict):
                raise SourceError("SOURCE_BAD_JSON", retryable=True)
            raw_items = data.get("articles") or data.get("list") or []
            if not isinstance(raw_items, list):
                raise SourceError("SOURCE_BAD_JSON", retryable=True)
            if isinstance(data.get("count"), int):
                total = data["count"]
            added = 0
            for raw in raw_items:
                if not isinstance(raw, dict):
                    continue
                summary = normalize_list_item(uid, raw)
                if summary is None or summary.article_id in seen:
                    continue
                seen.add(summary.article_id)
                items.append(summary)
                added += 1
            if not raw_items or added == 0:
                break
            if total is not None and len(items) >= total:
                break
            if len(raw_items) < self.page_size:
                break
        return ListResult(uid=str(uid), items=items, from_cache=False)

    def fetch_column(
        self,
        uid: str,
        article_id: str,
        summary: ColumnSummary | None = None,
    ) -> SourceColumn:
        payload = self.client.get_json("/x/article/viewinfo", {"id": str(article_id)})
        self._raise_for_payload(payload)
        meta, candidates = normalize_viewinfo(str(uid), str(article_id), payload, fallback=summary)

        # The viewinfo endpoint only lists uploaded images; the rendered page
        # carries the actual body order. Failure to load the page is non-fatal.
        html_images: list[tuple[str, int | None, int | None]] = []
        try:
            page = self.client.get_html(f"/read/cv{article_id}")
            html_images = parse_article_html_images(page)
            page_meta = extract_page_metadata(page, str(article_id))
            if page_meta.get("title") and not (summary and summary.title):
                meta["title"] = page_meta["title"]
        except SourceError:
            html_images = []

        if html_images:
            candidates = html_images
        column = build_source_column(str(uid), str(article_id), meta, candidates)
        if not column.author_name and summary:
            column.author_name = summary.author_name
        return column

    def fetch_image(self, url: str) -> bytes:
        return self.client.get_bytes(url, referer="https://www.bilibili.com/")

    @staticmethod
    def _raise_for_payload(payload: dict[str, Any]) -> None:
        code = payload.get("code", 0)
        if code in (0, "0", None):
            return
        try:
            code_int = int(code)
        except (TypeError, ValueError):
            code_int = -1
        if code_int in (-404, 62002, 62004):
            raise SourceError("SOURCE_NOT_FOUND", retryable=False)
        if code_int in (-403, -101, 62000, 62012):
            raise SourceError("SOURCE_FORBIDDEN", retryable=False)
        if code_int == -412:
            raise SourceError("SOURCE_RISK_CONTROLLED", retryable=True)
        raise SourceError("SOURCE_API_ERROR", retryable=True)


__all__ = [
    "ADAPTER_VERSION",
    "ARTICLE_URL",
    "BilibiliSource",
    "decode_js_string",
    "html_lib",
]
