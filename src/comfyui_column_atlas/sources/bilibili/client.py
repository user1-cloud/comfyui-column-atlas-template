from __future__ import annotations

import html
import json
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

import httpx

from comfyui_column_atlas.sources.base import SourceError

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 comfyui-column-atlas/1.0"
)
SENSITIVE_QUERY_KEYS = ("token", "access_key", "sign", "cookie", "sessdata")


@dataclass
class HttpResponse:
    status_code: int
    content: bytes
    url: str

    def json(self) -> Any:
        return json.loads(self.content.decode("utf-8"))


class BilibiliClient:
    """Small synchronous HTTP client with rate limiting, retries and credentials injection."""

    def __init__(
        self,
        *,
        api_base: str = "https://api.bilibili.com",
        web_base: str = "https://www.bilibili.com",
        cookie: str | None = None,
        timeout_s: float = 20.0,
        max_retries: int = 3,
        request_interval_ms: int = 1200,
        transport: httpx.BaseTransport | None = None,
        sleep: Any = time.sleep,
        clock: Any = time.monotonic,
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self.web_base = web_base.rstrip("/")
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.interval_s = request_interval_ms / 1000.0
        self._sleep = sleep
        self._clock = clock
        self._last_request_at: float | None = None
        self._cookie = cookie.strip() if cookie else None
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
        }
        if self._cookie:
            headers["Cookie"] = self._cookie
        self._client = httpx.Client(
            headers=headers,
            timeout=timeout_s,
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> BilibiliClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _throttle(self) -> None:
        if self._last_request_at is not None and self.interval_s > 0:
            elapsed = self._clock() - self._last_request_at
            if elapsed < self.interval_s:
                self._sleep(self.interval_s - elapsed)
        self._last_request_at = self._clock()

    def _request(
        self, url: str, params: dict[str, Any] | None = None, *, accept_json: bool = True
    ) -> HttpResponse:
        last_error: SourceError | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                response = self._client.get(url, params=params)
            except httpx.TimeoutException:
                last_error = SourceError("SOURCE_TIMEOUT", retryable=True)
            except httpx.HTTPError:
                last_error = SourceError("SOURCE_NETWORK_ERROR", retryable=True)
            else:
                if response.status_code == 200:
                    return HttpResponse(response.status_code, response.content, str(response.url))
                retryable = response.status_code in (429,) or response.status_code >= 500
                if response.status_code in (401, 403):
                    code = "SOURCE_FORBIDDEN"
                elif response.status_code == 412:
                    code = "SOURCE_RISK_CONTROLLED"
                elif response.status_code == 404:
                    code = "SOURCE_NOT_FOUND"
                elif response.status_code == 429:
                    code = "SOURCE_RATE_LIMITED"
                else:
                    code = "SOURCE_HTTP_ERROR"
                last_error = SourceError(
                    code, retryable=retryable, http_status=response.status_code
                )
                if not retryable:
                    raise last_error
            if attempt < self.max_retries:
                self._sleep(min(2.0**attempt, 8.0))
        raise last_error or SourceError("SOURCE_NETWORK_ERROR")

    def get_json(self, path_or_url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = path_or_url if path_or_url.startswith("http") else f"{self.api_base}{path_or_url}"
        response = self._request(url, params)
        try:
            payload = response.json()
        except (ValueError, UnicodeDecodeError) as exc:
            raise SourceError("SOURCE_BAD_JSON", retryable=True) from exc
        if not isinstance(payload, dict):
            raise SourceError("SOURCE_BAD_JSON", retryable=True)
        return payload

    def get_html(self, path_or_url: str) -> str:
        url = (
            path_or_url
            if path_or_url.startswith("http")
            else urljoin(self.web_base + "/", path_or_url.lstrip("/"))
        )
        response = self._request(url, None)
        return response.content.decode("utf-8", errors="replace")

    def get_bytes(self, url: str, *, referer: str | None = None) -> bytes:
        response = self._request_asset(url, referer=referer)
        return response.content

    def _request_asset(self, url: str, *, referer: str | None = None) -> HttpResponse:
        last_error: SourceError | None = None
        headers = {"Accept": "image/avif,image/webp,image/png,image/jpeg,image/*,*/*;q=0.8"}
        if referer:
            headers["Referer"] = referer
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                response = self._client.get(url, headers=headers)
            except httpx.TimeoutException:
                last_error = SourceError("IMAGE_TIMEOUT", retryable=True)
            except httpx.HTTPError:
                last_error = SourceError("IMAGE_NETWORK_ERROR", retryable=True)
            else:
                if response.status_code == 200 and response.content:
                    return HttpResponse(response.status_code, response.content, str(response.url))
                retryable = response.status_code == 429 or response.status_code >= 500
                code = (
                    "IMAGE_FORBIDDEN" if response.status_code in (401, 403) else "IMAGE_HTTP_ERROR"
                )
                last_error = SourceError(
                    code, retryable=retryable, http_status=response.status_code
                )
                if not retryable:
                    raise last_error
            if attempt < self.max_retries:
                self._sleep(min(2.0**attempt, 8.0))
        raise last_error or SourceError("IMAGE_NETWORK_ERROR")


def decode_js_string(raw: str) -> str:
    try:
        return json.loads(f'"{raw}"')
    except ValueError:
        return raw


def parse_article_html_images(html_text: str) -> list[tuple[str, int | None, int | None]]:
    """Extract body images (url, width, height) from a Bilibili read page in document order."""
    img_pattern = re.compile(r"<img\b([^>]*)>", re.IGNORECASE | re.DOTALL)
    attr_pattern = re.compile(r"""([a-zA-Z_:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""")
    images: list[tuple[str, int | None, int | None]] = []
    seen: set[str] = set()
    for match in img_pattern.finditer(html_text):
        attrs: dict[str, str] = {}
        for a in attr_pattern.finditer(match.group(1)):
            attrs[a.group(1).lower()] = html.unescape(a.group(2) or a.group(3) or a.group(4) or "")
        src = attrs.get("data-src") or attrs.get("data-original") or attrs.get("src") or ""
        src = src.strip()
        if not src or src.startswith("data:"):
            continue
        if src.startswith("//"):
            src = "https:" + src
        if not src.startswith("http"):
            continue
        if any(token in src for token in ("emoji", "static/", "favicon", "avatar")):
            continue
        if src in seen:
            continue
        seen.add(src)

        def _int(value: str | None) -> int | None:
            try:
                n = int(str(value))
                return n if n > 0 else None
            except (TypeError, ValueError):
                return None

        images.append((src, _int(attrs.get("width")), _int(attrs.get("height"))))
    return images
