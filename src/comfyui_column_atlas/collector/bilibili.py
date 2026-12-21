"""Bilibili collector: list columns of an account, download originals, update the DB.

Uses public endpoints (WBI-signed space article list + article view API), with an
optional cookie from the configured environment variable when available.
"""

from __future__ import annotations

import hashlib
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
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import OriginalStore, read_json, write_json_atomic

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
)
TZ_SHANGHAI = timezone(timedelta(hours=8))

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
    return {
        "title": title,
        "author_name": author_name,
        "published_at": published,
        "updated_at": updated,
        "url": f"https://www.bilibili.com/read/cv{cvid}",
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
                collected: list[CollectedImage] = []
                for image_meta in meta["images"]:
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
                            self.report.errors.append(f"cv{cvid}: image {exc.code} ({url[-24:]})")
                        else:
                            try:
                                _path, sha = self.originals.store_bytes(url, data)
                                self.report.images_downloaded += 1
                            except OSError:
                                self.report.errors.append(f"cv{cvid}: image write failed")
                    collected.append(
                        CollectedImage(
                            url=url,
                            width=image_meta.get("width"),
                            height=image_meta.get("height"),
                            sha256=sha,
                        )
                    )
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
                    )
                except Exception as exc:
                    self.report.errors.append(f"{ref}: {exc.__class__.__name__}")
                    continue
                if status == "added":
                    self.report.added.append(ref)
                elif status == "updated":
                    self.report.updated.append(ref)
                else:
                    self.report.unchanged.append(ref)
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
    "sign_wbi",
]
