"""Bilibili collector: list columns of an account, download originals, update the DB.

Uses public endpoints (WBI-signed space article list + article view API), with an
optional cookie from the configured environment variable when available.
"""

from __future__ import annotations

import hashlib
import re
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from functools import reduce
from pathlib import Path
from typing import Any

import httpx

from comfyui_column_atlas.collector.common import (
    CollectedImage,
    CollectorReport,
    upsert_column,
)
from comfyui_column_atlas.config.models import BilibiliConfig
from comfyui_column_atlas.config.paths import ResolvedPaths
from comfyui_column_atlas.metadata.images import looks_like_workflow_bytes
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import OriginalStore, read_json, write_json_atomic

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
)
TZ_SHANGHAI = timezone(timedelta(hours=8))

# How many leading bytes are inspected when deciding whether an image is
# likely to carry ComfyUI workflow metadata (PNG text chunks / EXIF / WebP
# metadata all live near the beginning of the file).
IMAGE_PROBE_BYTES = 256 * 1024

MIXIN_KEY_ENC_TAB = [
    46,
    47,
    18,
    2,
    53,
    8,
    23,
    32,
    15,
    50,
    10,
    31,
    58,
    3,
    45,
    35,
    27,
    43,
    5,
    49,
    33,
    9,
    42,
    19,
    29,
    28,
    14,
    39,
    12,
    38,
    41,
    13,
    37,
    48,
    7,
    16,
    24,
    55,
    40,
    61,
    26,
    17,
    0,
    1,
    60,
    51,
    30,
    4,
    22,
    25,
    54,
    21,
    56,
    59,
    6,
    63,
    57,
    62,
    11,
    36,
    20,
    34,
    44,
    52,
]


class CollectorError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


def _mixin_key(orig: str) -> str:
    return reduce(lambda s, i: s + orig[i], MIXIN_KEY_ENC_TAB, "")[:32]


def sign_wbi(
    params: dict[str, Any], img_key: str, sub_key: str, *, wts: int | None = None
) -> dict[str, Any]:
    mixin_key = _mixin_key(img_key + sub_key)
    signed = dict(params)
    signed["wts"] = int(time.time()) if wts is None else wts
    signed = dict(sorted(signed.items()))
    signed = {k: "".join(ch for ch in str(v) if ch not in "!'()*") for k, v in signed.items()}
    query = urllib.parse.urlencode(signed)
    signed["w_rid"] = hashlib.md5((query + mixin_key).encode()).hexdigest()
    return signed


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


def _clean_url(url: str) -> str:
    value = str(url or "").strip()
    if value.startswith("//"):
        value = "https:" + value
    value = value.split("@", 1)[0]
    if value.startswith("http://"):
        value = "https://" + value[len("http://") :]
    return value


class BilibiliApi:
    def __init__(
        self,
        *,
        config: BilibiliConfig,
        cookie: str | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Any = time.sleep,
        clock: Any = time.monotonic,
    ) -> None:
        self.config = config
        self.api_base = config.api_base.rstrip("/")
        self.web_base = config.web_base.rstrip("/")
        self.interval_s = config.request_interval_ms / 1000.0
        self.max_retries = config.max_retries
        self._sleep = sleep
        self._clock = clock
        self._last_at: float | None = None
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Origin": "https://space.bilibili.com",
            "Referer": "https://www.bilibili.com/",
        }
        if cookie and cookie.strip():
            headers["Cookie"] = cookie.strip()
        self._client = httpx.Client(
            headers=headers,
            timeout=config.timeout_s,
            follow_redirects=True,
            transport=transport,
        )
        self._wbi: tuple[str, str] | None = None
        self._warmed_up = False

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> BilibiliApi:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _throttle(self) -> None:
        if self._last_at is not None and self.interval_s > 0:
            elapsed = self._clock() - self._last_at
            if elapsed < self.interval_s:
                self._sleep(self.interval_s - elapsed)
        self._last_at = self._clock()

    def _get(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        last_error = CollectorError("NETWORK_ERROR")
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                response = self._client.get(url, params=params, headers=headers)
            except httpx.TimeoutException:
                last_error = CollectorError("TIMEOUT")
            except httpx.HTTPError:
                last_error = CollectorError("NETWORK_ERROR")
            else:
                if response.status_code == 200:
                    return response
                code = "RISK_CONTROLLED" if response.status_code == 412 else "HTTP_ERROR"
                last_error = CollectorError(f"{code}_{response.status_code}")
                if response.status_code not in (412, 429) and response.status_code < 500:
                    raise last_error
            if attempt < self.max_retries:
                self._sleep(min(2.0**attempt, 8.0))
        raise last_error

    def warmup(self) -> None:
        if self._warmed_up:
            return
        self._warmed_up = True
        for url in (self.web_base + "/", f"{self.api_base}/x/frontend/finger/spi"):
            try:
                self._get(url)
            except (CollectorError, httpx.HTTPError):
                continue

    def refresh_session(self) -> None:
        """Drop anonymous cookies and WBI keys, then obtain fresh ones."""
        try:
            self._client.cookies.clear()
        except Exception:
            pass
        self._warmed_up = False
        self._wbi = None
        self.warmup()

    def get_json(self, path_or_url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = path_or_url if path_or_url.startswith("http") else f"{self.api_base}{path_or_url}"
        response = self._get(url, params)
        try:
            payload = response.json()
        except ValueError as exc:
            raise CollectorError("BAD_JSON") from exc
        if not isinstance(payload, dict):
            raise CollectorError("BAD_JSON")
        return payload

    def wbi_keys(self) -> tuple[str, str]:
        if self._wbi is not None:
            return self._wbi
        payload = self.get_json("/x/web-interface/nav")
        wbi = (payload.get("data") or {}).get("wbi_img") or {}
        try:
            img_key = str(wbi["img_url"]).rsplit("/", 1)[1].split(".")[0]
            sub_key = str(wbi["sub_url"]).rsplit("/", 1)[1].split(".")[0]
        except (KeyError, IndexError) as exc:
            raise CollectorError("WBI_KEYS_UNAVAILABLE") from exc
        self._wbi = (img_key, sub_key)
        return self._wbi

    def wbi_get_json(
        self, path: str, params: dict[str, Any], *, referer: str | None = None
    ) -> dict[str, Any]:
        img_key, sub_key = self.wbi_keys()
        signed = sign_wbi(params, img_key, sub_key)
        headers = {"Referer": referer} if referer else None
        return (
            self.get_json(path, signed)
            if headers is None
            else self._get_json_with_headers(f"{self.api_base}{path}", signed, headers)
        )

    def _get_json_with_headers(
        self, url: str, params: dict[str, Any], headers: dict[str, str]
    ) -> dict[str, Any]:
        response = self._get(url, params, headers=headers)
        try:
            payload = response.json()
        except ValueError as exc:
            raise CollectorError("BAD_JSON") from exc
        if not isinstance(payload, dict):
            raise CollectorError("BAD_JSON")
        return payload

    def get_bytes(self, url: str) -> bytes:
        headers = {
            "Accept": "image/avif,image/webp,image/png,image/jpeg,image/*,*/*;q=0.8",
            "Referer": "https://www.bilibili.com/",
        }
        response = self._get(url, headers=headers)
        if not response.content:
            raise CollectorError("EMPTY_IMAGE")
        return response.content

    def peek_bytes(self, url: str, limit: int = IMAGE_PROBE_BYTES) -> bytes:
        """Download only the first ``limit`` bytes of an image (for cheap workflow sniffing)."""
        headers = {
            "Accept": "image/avif,image/webp,image/png,image/jpeg,image/*,*/*;q=0.8",
            "Referer": "https://www.bilibili.com/",
            "Range": f"bytes=0-{limit - 1}",
        }
        last_error = CollectorError("NETWORK_ERROR")
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                with self._client.stream("GET", url, headers=headers) as response:
                    status = response.status_code
                    if status not in (200, 206):
                        code = "RISK_CONTROLLED" if status == 412 else "HTTP_ERROR"
                        if status not in (412, 429) and status < 500:
                            raise CollectorError(f"{code}_{status}")
                        last_error = CollectorError(f"{code}_{status}")
                    else:
                        chunks: list[bytes] = []
                        remaining = limit
                        for chunk in response.iter_bytes():
                            if not chunk:
                                continue
                            chunks.append(chunk)
                            remaining -= len(chunk)
                            if remaining <= 0:
                                break
                        data = b"".join(chunks)
                        if not data:
                            raise CollectorError("EMPTY_IMAGE")
                        return data[:limit]
            except httpx.TimeoutException:
                last_error = CollectorError("TIMEOUT")
            except httpx.HTTPError:
                last_error = CollectorError("NETWORK_ERROR")
            if attempt < self.max_retries:
                self._sleep(min(2.0**attempt, 8.0))
        raise last_error


def _raise_api_error(payload: dict[str, Any]) -> None:
    code = payload.get("code", 0)
    try:
        code_int = int(code)
    except (TypeError, ValueError):
        code_int = -1
    if code_int == 0:
        return
    if code_int in (-404, 62002, 62004):
        raise CollectorError("NOT_FOUND")
    if code_int in (-403, -101, 62000, 62012):
        raise CollectorError("FORBIDDEN")
    if code_int == -412:
        raise CollectorError("RISK_CONTROLLED")
    raise CollectorError(f"API_ERROR_{code_int}")


def parse_article_detail(
    cvid: str, payload: dict[str, Any], list_item: dict[str, Any] | None = None
) -> dict[str, Any]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    item = list_item or {}
    author = data.get("author") if isinstance(data.get("author"), dict) else {}
    if not author and isinstance(item.get("author"), dict):
        author = item["author"]
    title = str(data.get("title") or item.get("title") or f"cv{cvid}").strip()
    author_name = str(author.get("name") or "").strip()
    published = format_timestamp(
        data.get("publish_time")
        or data.get("ctime")
        or item.get("publish_time")
        or item.get("ctime")
    )
    updated = format_timestamp(data.get("mtime") or item.get("mtime")) or published

    images: list[dict[str, Any]] = []
    seen: set[str] = set()
    opus = data.get("opus") if isinstance(data.get("opus"), dict) else {}
    content = opus.get("content") if isinstance(opus.get("content"), dict) else {}
    for para in content.get("paragraphs") or []:
        if not isinstance(para, dict) or para.get("para_type") != 2:
            continue
        pic_block = para.get("pic") if isinstance(para.get("pic"), dict) else {}
        for pic in pic_block.get("pics") or []:
            if not isinstance(pic, dict):
                continue
            url = _clean_url(str(pic.get("url") or ""))
            if not url or url in seen:
                continue
            seen.add(url)
            images.append(
                {
                    "url": url,
                    "width": pic.get("width")
                    if isinstance(pic.get("width"), (int, float))
                    else None,
                    "height": pic.get("height")
                    if isinstance(pic.get("height"), (int, float))
                    else None,
                }
            )
    if not images:
        for raw in data.get("origin_image_urls") or data.get("image_urls") or []:
            url = _clean_url(raw if isinstance(raw, str) else "")
            if url and url not in seen:
                seen.add(url)
                images.append({"url": url, "width": None, "height": None})
    opus_id_raw = opus.get("opus_id") or data.get("dyn_id_str")
    return {
        "title": title,
        "author_name": author_name,
        "published_at": published,
        "updated_at": updated,
        "url": f"https://www.bilibili.com/read/cv{cvid}",
        "opus_id": str(opus_id_raw) if opus_id_raw else None,
        "images": images,
    }


def _strip_bili_suffix(title: str) -> str:
    return re.sub(r"\s*[-_]\s*哔哩哔哩.*$", "", title or "").strip()


def parse_dynamic_item(
    item: dict[str, Any], *, opus_payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Normalize one Bilibili space dynamic (any type) into column metadata."""
    dyn_id = str(item.get("id_str") or "")
    dyn_type = str(item.get("type") or "")
    modules = item.get("modules") if isinstance(item.get("modules"), dict) else {}
    author = modules.get("module_author") if isinstance(modules.get("module_author"), dict) else {}
    dyn = modules.get("module_dynamic") if isinstance(modules.get("module_dynamic"), dict) else {}
    major = dyn.get("major") if isinstance(dyn.get("major"), dict) else {}
    major_type = str(major.get("type") or "")

    if opus_payload is not None and (
        dyn_type in ("DYNAMIC_TYPE_DRAW", "DYNAMIC_TYPE_ARTICLE") or major_type == "MAJOR_TYPE_OPUS"
    ):
        return parse_opus_detail(dyn_id, opus_payload, item)

    desc_block = dyn.get("desc") if isinstance(dyn.get("desc"), dict) else {}
    desc = str(desc_block.get("text") or "").strip()
    images: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add_image(url: Any, width: Any = None, height: Any = None) -> None:
        cleaned = _clean_url(str(url or ""))
        if not cleaned or cleaned in seen:
            return
        seen.add(cleaned)
        images.append(
            {
                "url": cleaned,
                "width": width if isinstance(width, (int, float)) else None,
                "height": height if isinstance(height, (int, float)) else None,
            }
        )

    title = ""
    url = f"https://t.bilibili.com/{dyn_id}"
    if major_type == "MAJOR_TYPE_OPUS":
        opus = major.get("opus") if isinstance(major.get("opus"), dict) else {}
        title = str(opus.get("title") or "").strip()
        for pic in opus.get("pics") or []:
            if isinstance(pic, dict):
                add_image(pic.get("url"), pic.get("width"), pic.get("height"))
        jump = _clean_url(str(opus.get("jump_url") or ""))
        if jump:
            url = jump
    elif major_type == "MAJOR_TYPE_ARCHIVE":
        archive = major.get("archive") if isinstance(major.get("archive"), dict) else {}
        title = str(archive.get("title") or "").strip()
        add_image(archive.get("cover"))
        jump = _clean_url(str(archive.get("jump_url") or ""))
        if not jump and archive.get("bvid"):
            jump = f"https://www.bilibili.com/video/{archive['bvid']}"
        if jump:
            url = jump
    elif major_type == "MAJOR_TYPE_DRAW":
        draw = major.get("draw") if isinstance(major.get("draw"), dict) else {}
        for pic in draw.get("items") or []:
            if isinstance(pic, dict):
                add_image(pic.get("src") or pic.get("url"), pic.get("width"), pic.get("height"))
    elif major_type == "MAJOR_TYPE_COMMON":
        common = major.get("common") if isinstance(major.get("common"), dict) else {}
        title = str(common.get("title") or "").strip()
        add_image(common.get("cover"))
    elif dyn_type == "DYNAMIC_TYPE_FORWARD":
        orig = item.get("orig") if isinstance(item.get("orig"), dict) else {}
        orig_modules = orig.get("modules") if isinstance(orig.get("modules"), dict) else {}
        orig_dyn = (
            orig_modules.get("module_dynamic")
            if isinstance(orig_modules.get("module_dynamic"), dict)
            else {}
        )
        orig_major = orig_dyn.get("major") if isinstance(orig_dyn.get("major"), dict) else {}
        orig_major_type = str(orig_major.get("type") or "")
        orig_desc_block = orig_dyn.get("desc") if isinstance(orig_dyn.get("desc"), dict) else {}
        orig_desc = str(orig_desc_block.get("text") or "").strip()
        orig_title = ""
        if orig_major_type == "MAJOR_TYPE_ARCHIVE":
            archive = (
                orig_major.get("archive") if isinstance(orig_major.get("archive"), dict) else {}
            )
            orig_title = str(archive.get("title") or "").strip()
            add_image(archive.get("cover"))
        elif orig_major_type == "MAJOR_TYPE_OPUS":
            opus = orig_major.get("opus") if isinstance(orig_major.get("opus"), dict) else {}
            orig_title = str(opus.get("title") or "").strip()
            for pic in opus.get("pics") or []:
                if isinstance(pic, dict):
                    add_image(pic.get("url"), pic.get("width"), pic.get("height"))
        elif orig_major_type == "MAJOR_TYPE_DRAW":
            draw = orig_major.get("draw") if isinstance(orig_major.get("draw"), dict) else {}
            for pic in draw.get("items") or []:
                if isinstance(pic, dict):
                    add_image(pic.get("src") or pic.get("url"), pic.get("width"), pic.get("height"))
        elif orig_major_type == "MAJOR_TYPE_COMMON":
            common = orig_major.get("common") if isinstance(orig_major.get("common"), dict) else {}
            orig_title = str(common.get("title") or "").strip()
            add_image(common.get("cover"))
        if not orig_title:
            orig_title = orig_desc.splitlines()[0].strip()[:80] if orig_desc else ""
        if desc and desc != "转发动态":
            title = desc
        else:
            title = orig_title

    if not title and desc:
        title = desc.splitlines()[0].strip()[:80]
    if not title:
        title = f"动态 {dyn_id}"
    published = format_timestamp(author.get("pub_ts"))
    return {
        "title": title,
        "author_name": str(author.get("name") or "").strip(),
        "author_uid": str(author.get("mid") or "").strip(),
        "published_at": published,
        "updated_at": published,
        "url": url,
        "opus_id": None,
        "images": images,
    }


def parse_opus_detail(
    opus_id: str, payload: dict[str, Any], feed_item: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Normalize a pure Bilibili opus (图文动态) detail response."""
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    item = data.get("item") if isinstance(data.get("item"), dict) else {}
    basic = item.get("basic") if isinstance(item.get("basic"), dict) else {}
    modules = item.get("modules") if isinstance(item.get("modules"), list) else []

    def _module(module_type: str) -> dict[str, Any]:
        for module in modules:
            if isinstance(module, dict) and module.get("module_type") == module_type:
                return module
        return {}

    author = _module("MODULE_TYPE_AUTHOR").get("module_author")
    author = author if isinstance(author, dict) else {}
    title_mod = _module("MODULE_TYPE_TITLE").get("module_title")
    title = ""
    if isinstance(title_mod, dict):
        title = str(title_mod.get("text") or title_mod.get("title") or "").strip()
    elif isinstance(title_mod, str):
        title = title_mod.strip()
    if not title:
        title = _strip_bili_suffix(str(basic.get("title") or ""))
    if (not title or re.fullmatch(r".+的动态", title)) and feed_item:
        title = str(feed_item.get("content") or "").strip()
    if not title:
        title = f"opus{opus_id}"

    content_mod = _module("MODULE_TYPE_CONTENT").get("module_content")
    content_mod = content_mod if isinstance(content_mod, dict) else {}
    images: list[dict[str, Any]] = []
    seen: set[str] = set()
    for para in content_mod.get("paragraphs") or []:
        if not isinstance(para, dict) or para.get("para_type") != 2:
            continue
        pic_block = para.get("pic") if isinstance(para.get("pic"), dict) else {}
        for pic in pic_block.get("pics") or []:
            if not isinstance(pic, dict):
                continue
            url = _clean_url(str(pic.get("url") or ""))
            if not url or url in seen:
                continue
            seen.add(url)
            images.append(
                {
                    "url": url,
                    "width": pic.get("width")
                    if isinstance(pic.get("width"), (int, float))
                    else None,
                    "height": pic.get("height")
                    if isinstance(pic.get("height"), (int, float))
                    else None,
                }
            )
    if not images and feed_item:
        cover = feed_item.get("cover") if isinstance(feed_item.get("cover"), dict) else {}
        url = _clean_url(str(cover.get("url") or ""))
        if url:
            w = cover.get("width")
            h = cover.get("height")
            images.append(
                {
                    "url": url,
                    "width": w if isinstance(w, (int, float)) else None,
                    "height": h if isinstance(h, (int, float)) else None,
                }
            )
    published = format_timestamp(author.get("pub_ts"))
    return {
        "title": title,
        "author_name": str(author.get("name") or "").strip(),
        "author_uid": str(author.get("mid") or "").strip(),
        "published_at": published,
        "updated_at": published,
        "url": f"https://www.bilibili.com/opus/{opus_id}",
        "opus_id": str(opus_id),
        "images": images,
    }


class BilibiliCollector:
    def __init__(
        self,
        *,
        config: BilibiliConfig,
        paths: ResolvedPaths,
        store: ColumnStore,
        originals: OriginalStore,
        report: CollectorReport | None = None,
        api: BilibiliApi | None = None,
        cookie: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self.paths = paths
        self.store = store
        self.originals = originals
        self.report = report or CollectorReport()
        self.api = api or BilibiliApi(config=config, cookie=cookie, transport=transport)
        self._owns_api = api is None
        self.bili_cache = paths.cache_dir / "bilibili"

    def _list_cache_path(self, uid: str) -> Path:
        return self.bili_cache / "list" / f"{uid}.json"

    def _raw_path(self, cvid: str) -> Path:
        return self.bili_cache / "raw" / f"cv{cvid}.json"

    def _opus_list_path(self, uid: str) -> Path:
        return self.bili_cache / "opus_list" / f"{uid}.json"

    def _dynamic_list_path(self, uid: str) -> Path:
        return self.bili_cache / "dynamic_list" / f"{uid}.json"

    def _opus_raw_path(self, opus_id: str) -> Path:
        return self.bili_cache / "opus" / f"{opus_id}.json"

    def _api_json_retry(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        attempts = max(5, (self.config.max_retries + 1) * 2)
        last_error: CollectorError | None = None
        for attempt in range(attempts):
            try:
                payload = self.api.get_json(path, params)
                _raise_api_error(payload)
                return payload
            except CollectorError as exc:
                last_error = exc
                transient = exc.code == "RISK_CONTROLLED" or exc.code.startswith("API_ERROR_")
                if not transient or attempt >= attempts - 1:
                    break
                if attempt % 2 == 1:
                    self.api.refresh_session()
                self.api._sleep(min(3 + attempt * 2, 10))
        raise last_error or CollectorError("API_ERROR")

    def fetch_dynamic_list(self, uid: str) -> list[dict[str, Any]]:
        """List every space dynamic (video, opus, article, forward, text, ...)."""
        cache_path = self._dynamic_list_path(uid)
        cached_raw = read_json(cache_path)
        seen: dict[str, dict[str, Any]] = (
            {str(i.get("id_str")): i for i in cached_raw if isinstance(i, dict) and i.get("id_str")}
            if isinstance(cached_raw, list)
            else {}
        )
        try:
            self.api.warmup()
            got: dict[str, dict[str, Any]] = {}
            offset = ""
            referer = f"https://space.bilibili.com/{uid}/dynamic"
            for page in range(1, 30):
                items: list[dict[str, Any]] = []
                data: dict[str, Any] = {}
                last_error: CollectorError | None = None
                for attempt in range(6):
                    try:
                        # Bilibili' space dynamic feed answers an empty code-0 page
                        # when rate-limited; rotate the anonymous session and retry.
                        self.api.refresh_session()
                        try:
                            self.api._get(referer)
                        except CollectorError:
                            pass
                        self.api._sleep(min(1.2 + attempt * 0.7, 3.0))
                        payload = self.api.wbi_get_json(
                            "/x/polymer/web-dynamic/v1/feed/space",
                            {
                                "host_mid": str(uid),
                                "offset": offset,
                                "features": "itemOpusStyle",
                            },
                            referer=referer,
                        )
                        _raise_api_error(payload)
                    except CollectorError as exc:
                        last_error = exc
                        self.api._sleep(min(2 + attempt * 2, 8))
                        continue
                    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
                    raw_items = data.get("items") or []
                    items = [it for it in raw_items if isinstance(it, dict) and it.get("id_str")]
                    if items:
                        break
                    self.api._sleep(2)
                if not items:
                    if page == 1 and last_error is not None and not seen:
                        raise last_error
                    # An empty result past the first page also happens at the
                    # natural end of the feed (or under soft rate limiting);
                    # keep the cached list and stop quietly.
                    break
                for it in items:
                    got[str(it["id_str"])] = it
                next_offset = data.get("offset")
                if not data.get("has_more") or not next_offset:
                    break
                if str(next_offset) == str(offset):
                    break
                offset = str(next_offset)
                self.api._sleep(0.8)
            if got:
                seen.update(got)
                write_json_atomic(cache_path, list(seen.values()))
        except CollectorError as exc:
            self.report.errors.append(f"dynamic list {uid}: {exc.code} (using cached list if any)")
            if not seen:
                return []
        return list(seen.values())

    def fetch_video_list(self, uid: str) -> list[dict[str, Any]]:
        """List all uploads of an account (fills older videos absent from the dynamics feed)."""
        try:
            self.api.warmup()
            got: list[dict[str, Any]] = []
            seen: set[str] = set()
            total: int | None = None
            for page in range(1, 20):
                payload: dict[str, Any] | None = None
                for attempt in range(4):
                    try:
                        payload = self.api.wbi_get_json(
                            "/x/space/wbi/arc/search",
                            {
                                "mid": str(uid),
                                "ps": self.config.page_size,
                                "pn": page,
                                "order": "pubdate",
                            },
                            referer=f"https://space.bilibili.com/{uid}/video",
                        )
                        _raise_api_error(payload)
                        break
                    except CollectorError as exc:
                        transient = exc.code == "RISK_CONTROLLED" or exc.code.startswith(
                            "API_ERROR_"
                        )
                        if not transient or attempt == 3:
                            raise
                        if attempt % 2 == 1:
                            self.api.refresh_session()
                        self.api._sleep(min(4 + attempt * 2, 16))
                if payload is None:
                    break
                data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
                page_info = data.get("page") if isinstance(data.get("page"), dict) else {}
                if isinstance(page_info.get("count"), int):
                    total = page_info["count"]
                vlist = (
                    ((data.get("list") or {}).get("vlist") or [])
                    if isinstance(data.get("list"), dict)
                    else []
                )
                added = 0
                for item in vlist:
                    if (
                        isinstance(item, dict)
                        and item.get("bvid")
                        and str(item["bvid"]) not in seen
                    ):
                        seen.add(str(item["bvid"]))
                        got.append(item)
                        added += 1
                if not vlist or added == 0:
                    break
                if total is not None and len(got) >= total:
                    break
                if len(vlist) < self.config.page_size:
                    break
            return got
        except CollectorError as exc:
            self.report.errors.append(f"video list {uid}: {exc.code}")
            return []

    def fetch_opus_list(self, uid: str) -> list[dict[str, Any]]:
        """List every opus (图文动态) of an account; cv-backed opus are included."""
        cache_path = self._opus_list_path(uid)
        cached_raw = read_json(cache_path)
        seen: dict[str, dict[str, Any]] = (
            {
                str(i.get("opus_id")): i
                for i in cached_raw
                if isinstance(i, dict) and i.get("opus_id")
            }
            if isinstance(cached_raw, list)
            else {}
        )
        try:
            self.api.warmup()
            got: dict[str, dict[str, Any]] = {}
            offset = ""
            for page in range(1, 20):
                payload = self._api_json_retry(
                    "/x/polymer/web-dynamic/v1/opus/feed/space",
                    {
                        "host_mid": str(uid),
                        "page": page,
                        "offset": offset,
                        "timezone_offset": -480,
                    },
                )
                data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
                items = data.get("items") or []
                for it in items:
                    if isinstance(it, dict) and it.get("opus_id"):
                        got[str(it["opus_id"])] = it
                next_offset = data.get("offset")
                if not items or not data.get("has_more") or not next_offset:
                    break
                if str(next_offset) == str(offset):
                    break
                offset = str(next_offset)
                self.api._sleep(0.5)
            if got:
                seen.update(got)
                write_json_atomic(cache_path, list(seen.values()))
        except CollectorError as exc:
            self.report.errors.append(f"opus list {uid}: {exc.code} (using cached list if any)")
            if not seen:
                return []
        return list(seen.values())

    def fetch_opus_raw(self, opus_id: str, *, refresh: bool = False) -> dict[str, Any]:
        path = self._opus_raw_path(opus_id)
        cached = read_json(path)
        cached_ok = (
            isinstance(cached, dict)
            and isinstance(cached.get("data"), dict)
            and isinstance(cached["data"].get("item"), dict)
        )
        if cached_ok and not refresh:
            return cached  # type: ignore[return-value]
        try:
            payload = self._api_json_retry(
                "/x/polymer/web-dynamic/v1/opus/detail",
                {"id": str(opus_id), "timezone_offset": -480},
            )
        except CollectorError as exc:
            if cached_ok:
                self.report.errors.append(f"opus {opus_id}: {exc.code} (using cached detail)")
                return cached  # type: ignore[return-value]
            raise
        write_json_atomic(path, payload)
        return payload

    def fetch_article_list(self, uid: str) -> list[dict[str, Any]]:
        cached_raw = read_json(self._list_cache_path(uid))
        cached: list[dict[str, Any]] = cached_raw if isinstance(cached_raw, list) else []
        seen: dict[str, dict[str, Any]] = {
            str(a.get("id")): a for a in cached if isinstance(a, dict) and a.get("id") is not None
        }
        try:
            self.api.warmup()
            got: dict[str, dict[str, Any]] = {}
            total: int | None = None
            for page in range(1, 20):
                payload: dict[str, Any] | None = None
                for attempt in range(4):
                    try:
                        payload = self.api.wbi_get_json(
                            "/x/space/wbi/article",
                            {
                                "mid": str(uid),
                                "pn": page,
                                "ps": self.config.page_size,
                                "sort": "publish_time",
                            },
                            referer=f"https://space.bilibili.com/{uid}/article",
                        )
                        _raise_api_error(payload)
                        break
                    except CollectorError as exc:
                        transient = exc.code == "RISK_CONTROLLED" or exc.code.startswith(
                            "API_ERROR_"
                        )
                        if not transient or attempt == 3:
                            raise
                        if attempt % 2 == 1:
                            self.api.refresh_session()
                        self.api._sleep(min(4 + attempt * 2, 16))
                if payload is None:
                    break
                data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
                items = data.get("articles") or []
                if isinstance(data.get("count"), int):
                    total = data["count"]
                if not items:
                    break
                for item in items:
                    if isinstance(item, dict) and item.get("id") is not None:
                        got[str(item["id"])] = item
                if total is not None and len(got) >= total:
                    break
                if len(items) < self.config.page_size:
                    break
            if got:
                seen.update(got)
                write_json_atomic(
                    self._list_cache_path(uid),
                    sorted(seen.values(), key=lambda a: int(a.get("publish_time") or 0)),
                )
        except CollectorError as exc:
            self.report.errors.append(f"list {uid}: {exc.code} (using cached list if any)")
            if not seen:
                return []
        return sorted(
            seen.values(),
            key=lambda a: (int(a.get("publish_time") or 0), int(a.get("id") or 0)),
        )

    def fetch_article_raw(
        self, cvid: str, list_item: dict[str, Any], *, refresh: bool = False
    ) -> dict[str, Any]:
        path = self._raw_path(cvid)
        cached = read_json(path)
        cached_data = (
            cached.get("data")
            if isinstance(cached, dict) and isinstance(cached.get("data"), dict)
            else None
        )
        expected_mtime = list_item.get("mtime")
        cache_matches = isinstance(cached_data, dict) and (
            expected_mtime is None or str(cached_data.get("mtime") or "") == str(expected_mtime)
        )
        if cached_data is not None and cache_matches and not refresh:
            return cached  # type: ignore[return-value]
        # Bilibili may answer with risk-control codes (-352/-509) under load.
        # Rotate the anonymous session and back off like a patient browser.
        attempts = max(5, (self.config.max_retries + 1) * 2)
        last_error: CollectorError | None = None
        for attempt in range(attempts):
            try:
                payload = self.api.get_json("/x/article/view", {"id": str(cvid)})
                _raise_api_error(payload)
            except CollectorError as exc:
                last_error = exc
                transient = exc.code == "RISK_CONTROLLED" or exc.code.startswith("API_ERROR_")
                if not transient or attempt >= attempts - 1:
                    break
                if attempt % 2 == 1:
                    self.api.refresh_session()
                delay = min(3 + attempt * 2, 10)
                self.api._sleep(delay)
                continue
            write_json_atomic(path, payload)
            return payload
        if isinstance(cached, dict) and isinstance(cached.get("data"), dict):
            code = last_error.code if last_error else "UNKNOWN"
            self.report.errors.append(f"cv{cvid}: {code} (using cached detail)")
            return cached
        raise last_error or CollectorError("API_ERROR")

    def _image_looks_like_workflow(self, image_meta: dict[str, Any]) -> bool:
        """Cheap probe (local original or first bytes over HTTP) for workflow metadata."""
        url = image_meta["url"]
        existing = self.originals.get_existing(url)
        if existing is not None:
            try:
                with existing[0].open("rb") as handle:
                    prefix = handle.read(IMAGE_PROBE_BYTES)
            except OSError:
                return False
            return looks_like_workflow_bytes(prefix)
        try:
            prefix = self.api.peek_bytes(url)
        except CollectorError:
            return False
        return looks_like_workflow_bytes(prefix)

    def _select_images(self, images_meta: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        """Apply the per-article image cap, preferring images that embed a workflow.

        Images beyond the cap are skipped without downloading their full bytes.
        The kept images stay in their original order.
        """
        limit = self.config.max_images_per_article
        if len(images_meta) <= limit:
            return images_meta, 0
        flags = [self._image_looks_like_workflow(meta) for meta in images_meta]
        preferred = [index for index, flag in enumerate(flags) if flag]
        remaining = [index for index, flag in enumerate(flags) if not flag]
        chosen = set((preferred + remaining)[:limit])
        selected = [meta for index, meta in enumerate(images_meta) if index in chosen]
        return selected, len(images_meta) - len(selected)

    def _download_images(
        self, label: str, images_meta: list[dict[str, Any]]
    ) -> list[CollectedImage]:
        images_meta, skipped = self._select_images(images_meta)
        self.report.images_skipped += skipped
        collected: list[CollectedImage] = []
        for image_meta in images_meta:
            url = image_meta["url"]
            existing = self.originals.get_existing(url)
            sha: str | None = None
            if existing is not None:
                sha = existing[1]
                self.report.images_reused += 1
            else:
                try:
                    data = self.api.get_bytes(url)
                except CollectorError as exc:
                    self.report.errors.append(f"{label}: image {exc.code} ({url[-24:]})")
                else:
                    try:
                        _path, sha = self.originals.store_bytes(url, data)
                        self.report.images_downloaded += 1
                    except OSError:
                        self.report.errors.append(f"{label}: image write failed")
            collected.append(
                CollectedImage(
                    url=url,
                    width=image_meta.get("width"),
                    height=image_meta.get("height"),
                    sha256=sha,
                )
            )
        return collected

    def _record_status(self, ref: str, status: str) -> None:
        if status == "added":
            self.report.added.append(ref)
        elif status == "updated":
            self.report.updated.append(ref)
        else:
            self.report.unchanged.append(ref)

    def _collect_dynamics(self, uid: str, *, refresh: bool = False) -> None:
        """Collect every space dynamic: videos, opus/图文, forwards, text, ..."""
        feed_items = self.fetch_dynamic_list(uid)
        if not feed_items:
            return
        columns = self.store.load_all_columns()
        by_article_id = {c.article_id: c for c in columns if c.author_uid == str(uid)}
        known_opus = {c.opus_id for c in columns if c.opus_id}
        for feed_item in feed_items:
            dyn_id = str(feed_item.get("id_str") or "")
            if not dyn_id:
                continue
            dtype = str(feed_item.get("type") or "")
            modules = feed_item.get("modules") if isinstance(feed_item.get("modules"), dict) else {}
            dyn = (
                modules.get("module_dynamic")
                if isinstance(modules.get("module_dynamic"), dict)
                else {}
            )
            major = dyn.get("major") if isinstance(dyn.get("major"), dict) else {}
            major_type = str(major.get("type") or "")
            is_opus_like = dtype in ("DYNAMIC_TYPE_DRAW", "DYNAMIC_TYPE_ARTICLE") or (
                major_type == "MAJOR_TYPE_OPUS"
            )
            prior = by_article_id.get(dyn_id)
            if is_opus_like:
                if dyn_id in known_opus:
                    # cv-backed columns are keyed by cv id; only pure-opus columns
                    # have article_id == opus_id and can be refreshed here.
                    refreshable = prior is not None and prior.opus_id == dyn_id
                    if not (refresh and refreshable):
                        continue
            else:
                if dyn_id in known_opus and prior is None:
                    continue
                if prior is not None and not refresh:
                    continue
            opus_payload: dict[str, Any] | None = None
            if is_opus_like:
                try:
                    opus_payload = self.fetch_opus_raw(
                        dyn_id, refresh=refresh and prior is not None
                    )
                except CollectorError as exc:
                    self.report.errors.append(f"opus {dyn_id}: {exc.code} (using dynamic summary)")
            meta = parse_dynamic_item(feed_item, opus_payload=opus_payload)
            collected = self._download_images(f"dynamic {dyn_id}", meta["images"])
            ref = f"{uid}/{dyn_id}"
            opus_id = dyn_id if is_opus_like else None
            try:
                status = upsert_column(
                    store=self.store,
                    uid=str(uid),
                    author_name=str(meta.get("author_name") or ""),
                    article_id=dyn_id,
                    title=str(meta["title"]),
                    url=str(meta["url"]),
                    published_at=meta.get("published_at"),
                    updated_at=meta.get("updated_at"),
                    images=collected,
                    opus_id=opus_id,
                )
            except Exception as exc:
                self.report.errors.append(f"{ref}: {exc.__class__.__name__}")
                continue
            by_article_id[dyn_id] = self.store.load_column(str(uid), dyn_id)  # type: ignore[assignment]
            if opus_id:
                known_opus.add(opus_id)
            self._record_status(ref, status)

    def _collect_videos(self, uid: str, *, refresh: bool = False) -> None:
        """Supplement: older uploads that predate the space dynamics feed."""
        items = self.fetch_video_list(uid)
        if not items:
            return
        authors = {a.uid: a.name for a in self.store.load_authors().authors}
        author_name = authors.get(str(uid), "")
        columns = self.store.load_all_columns()
        known_urls = {c.url for c in columns if c.author_uid == str(uid)}
        known_articles = {c.article_id for c in columns if c.author_uid == str(uid)}
        for item in items:
            bvid = str(item.get("bvid") or "")
            if not bvid:
                continue
            url = f"https://www.bilibili.com/video/{bvid}"
            if url in known_urls or bvid in known_articles:
                if not refresh or bvid not in known_articles:
                    continue
            title = str(item.get("title") or "").strip() or f"视频 {bvid}"
            meta = {
                "title": title,
                "author_name": author_name,
                "published_at": format_timestamp(item.get("created")),
                "updated_at": format_timestamp(item.get("created")),
                "url": url,
                "images": [
                    {"url": _clean_url(str(item.get("pic") or "")), "width": None, "height": None}
                ]
                if item.get("pic")
                else [],
            }
            collected = self._download_images(f"video {bvid}", meta["images"])
            ref = f"{uid}/{bvid}"
            try:
                status = upsert_column(
                    store=self.store,
                    uid=str(uid),
                    author_name=author_name,
                    article_id=bvid,
                    title=title,
                    url=url,
                    published_at=meta["published_at"],
                    updated_at=meta["updated_at"],
                    images=collected,
                    opus_id=None,
                )
            except Exception as exc:
                self.report.errors.append(f"{ref}: {exc.__class__.__name__}")
                continue
            known_urls.add(url)
            known_articles.add(bvid)
            self._record_status(ref, status)

    def _collect_opus(self, uid: str, *, refresh: bool = False) -> None:
        """Supplement: older pure opus (图文动态) missing from the dynamics feed."""
        feed_items = self.fetch_opus_list(uid)
        if not feed_items:
            return
        columns = self.store.load_all_columns()
        known_opus = {c.opus_id for c in columns if c.opus_id}
        pure_existing = {c.article_id for c in columns if c.opus_id and c.opus_id == c.article_id}
        for feed_item in feed_items:
            opus_id = str(feed_item.get("opus_id") or "")
            if not opus_id:
                continue
            already = opus_id in known_opus
            if already and not (refresh and opus_id in pure_existing):
                continue
            try:
                payload = self.fetch_opus_raw(opus_id, refresh=refresh and already)
            except CollectorError as exc:
                self.report.errors.append(f"opus {opus_id}: {exc.code}")
                continue
            meta = parse_opus_detail(opus_id, payload, feed_item)
            collected = self._download_images(f"opus {opus_id}", meta["images"])
            ref = f"{uid}/{opus_id}"
            try:
                status = upsert_column(
                    store=self.store,
                    uid=str(uid),
                    author_name=str(meta.get("author_name") or ""),
                    article_id=opus_id,
                    title=str(meta["title"]),
                    url=str(meta["url"]),
                    published_at=meta.get("published_at"),
                    updated_at=meta.get("updated_at"),
                    images=collected,
                    opus_id=opus_id,
                )
            except Exception as exc:
                self.report.errors.append(f"{ref}: {exc.__class__.__name__}")
                continue
            known_opus.add(opus_id)
            self._record_status(ref, status)

    def collect(self, uids: list[str], *, refresh: bool = False) -> CollectorReport:
        for uid in uids:
            if not str(uid).strip():
                continue
            items = self.fetch_article_list(str(uid))
            for list_item in items:
                cvid = str(list_item.get("id") or "")
                if not cvid:
                    continue
                try:
                    payload = self.fetch_article_raw(cvid, list_item, refresh=refresh)
                except CollectorError as exc:
                    self.report.errors.append(f"cv{cvid}: {exc.code}")
                    continue
                meta = parse_article_detail(cvid, payload, list_item)
                collected = self._download_images(f"cv{cvid}", meta["images"])
                ref = f"{uid}/{cvid}"
                try:
                    status = upsert_column(
                        store=self.store,
                        uid=str(uid),
                        author_name=str(meta.get("author_name") or ""),
                        article_id=cvid,
                        title=str(meta["title"]),
                        url=str(meta["url"]),
                        published_at=meta.get("published_at"),
                        updated_at=meta.get("updated_at"),
                        images=collected,
                        opus_id=meta.get("opus_id"),
                    )
                except Exception as exc:
                    self.report.errors.append(f"{ref}: {exc.__class__.__name__}")
                    continue
                self._record_status(ref, status)
            self._collect_dynamics(str(uid), refresh=refresh)
            self._collect_opus(str(uid), refresh=refresh)
            self._collect_videos(str(uid), refresh=refresh)
        if self._owns_api:
            self.api.close()
        return self.report


def collect_bilibili(
    *,
    config: BilibiliConfig,
    paths: ResolvedPaths,
    store: ColumnStore,
    originals: OriginalStore,
    uids: list[str] | None = None,
    cookie: str | None = None,
    refresh: bool = False,
    report: CollectorReport | None = None,
    transport: httpx.BaseTransport | None = None,
    api: BilibiliApi | None = None,
) -> CollectorReport:
    report = report or CollectorReport()
    target_uids = [str(u) for u in (uids if uids is not None else config.uids) if str(u).strip()]
    if not target_uids:
        report.errors.append("no Bilibili UID configured")
        return report
    collector = BilibiliCollector(
        config=config,
        paths=paths,
        store=store,
        originals=originals,
        report=report,
        api=api,
        cookie=cookie,
        transport=transport,
    )
    collector.collect(target_uids, refresh=refresh)
    originals.save()
    return report


def load_raw_articles_from_cache(
    cache_dir: Path, uid: str
) -> list[dict[str, Any]]:  # pragma: no cover - helper
    raw = read_json(cache_dir / "bilibili" / "list" / f"{uid}.json")
    return raw if isinstance(raw, list) else []


__all__ = [
    "BilibiliApi",
    "BilibiliCollector",
    "CollectorError",
    "collect_bilibili",
    "parse_article_detail",
    "parse_dynamic_item",
    "parse_opus_detail",
    "sign_wbi",
]
