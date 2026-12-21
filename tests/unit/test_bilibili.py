from __future__ import annotations

import httpx
import pytest

from comfyui_column_atlas.sources.base import SourceError
from comfyui_column_atlas.sources.bilibili import BilibiliClient, BilibiliSource
from comfyui_column_atlas.sources.bilibili.client import (
    decode_js_string,
    parse_article_html_images,
)
from comfyui_column_atlas.sources.bilibili.normalize import format_timestamp


def _client(handler, **kwargs) -> BilibiliClient:
    transport = httpx.MockTransport(handler)
    options = {
        "api_base": "https://api.test",
        "web_base": "https://web.test",
        "max_retries": 0,
        "request_interval_ms": 0,
        "sleep": lambda _s: None,
    }
    options.update(kwargs)
    return BilibiliClient(transport=transport, **options)


def test_list_columns_paginates_dedupes_and_injects_cookie():
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        page = int(request.url.params.get("pn", "1"))
        if page == 1:
            payload = {
                "code": 0,
                "data": {
                    "count": 3,
                    "articles": [
                        {
                            "id": 1000001,
                            "title": "Synthetic One",
                            "publish_time": 946656000,
                            "mtime": 946742400,
                            "author": {"name": "Synthetic Author"},
                            "summary": "First summary",
                            "banner_url": "https://example.invalid/cover1.png",
                        },
                        {
                            "id": 1000002,
                            "title": "Synthetic Two",
                            "publish_time": 946742400,
                        },
                    ],
                },
            }
        else:
            payload = {
                "code": 0,
                "data": {
                    "count": 3,
                    "articles": [
                        {"id": 1000002, "title": "Duplicate"},
                        {"id": 1000003, "title": "Synthetic Three", "publish_time": 0},
                    ],
                },
            }
        return httpx.Response(200, json=payload)

    with _client(handler, cookie="SESSDATA=synthetic-cookie-value", max_retries=0) as client:
        source = BilibiliSource(client, page_size=2)
        result = source.list_columns("900000000001")

    assert [item.article_id for item in result.items] == ["1000001", "1000002", "1000003"]
    assert result.from_cache is False
    assert result.items[0].title == "Synthetic One"
    assert result.items[0].author_name == "Synthetic Author"
    assert result.items[0].published_at == format_timestamp(946656000)
    assert result.items[0].published_at.endswith("+08:00")
    assert result.items[0].updated_at == format_timestamp(946742400)
    assert result.items[0].cover_url == "https://example.invalid/cover1.png"
    assert result.items[0].url == "https://www.bilibili.com/read/cv1000001"
    assert result.items[2].published_at is None
    assert (
        result.items[0].fingerprint and result.items[0].fingerprint != result.items[1].fingerprint
    )

    assert len(seen_requests) == 2
    first = seen_requests[0]
    assert first.url.path == "/x/space/article"
    assert first.url.params["mid"] == "900000000001"
    assert first.url.params["sort"] == "publish_time"
    assert first.headers["cookie"] == "SESSDATA=synthetic-cookie-value"


def test_list_columns_maps_payload_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": -412, "message": "risk controlled synthetic"})

    with _client(handler) as client, pytest.raises(SourceError) as excinfo:
        BilibiliSource(client).list_columns("900000000001")
    assert excinfo.value.code == "SOURCE_RISK_CONTROLLED"
    assert excinfo.value.retryable is True


def test_list_columns_maps_not_found_and_forbidden():
    for code, expected, retryable in (
        (-404, "SOURCE_NOT_FOUND", False),
        (-403, "SOURCE_FORBIDDEN", False),
        (12345, "SOURCE_API_ERROR", True),
    ):

        def handler(request: httpx.Request, code=code) -> httpx.Response:
            return httpx.Response(200, json={"code": code})

        with _client(handler) as client, pytest.raises(SourceError) as excinfo:
            BilibiliSource(client).list_columns("900000000001")
        assert excinfo.value.code == expected
        assert excinfo.value.retryable is retryable


def test_http_status_mapping_and_retry_backoff():
    calls: list[str] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(500, text="synthetic server error")
        return httpx.Response(200, json={"code": 0, "data": {"count": 0, "articles": []}})

    with _client(handler, max_retries=1, sleep=sleeps.append) as client:
        result = BilibiliSource(client).list_columns("900000000001")
    assert result.items == []
    assert len(calls) == 2
    assert sleeps == [1.0]

    def forbidden(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="synthetic forbidden")

    with _client(forbidden, max_retries=3) as client, pytest.raises(SourceError) as excinfo:
        client.get_json("/x/space/article")
    assert excinfo.value.code == "SOURCE_FORBIDDEN"
    assert excinfo.value.retryable is False
    assert excinfo.value.http_status == 403


def test_http_404_and_rate_limit_codes():
    for status, expected, retryable in (
        (404, "SOURCE_NOT_FOUND", False),
        (429, "SOURCE_RATE_LIMITED", True),
    ):

        def handler(request: httpx.Request, status=status) -> httpx.Response:
            return httpx.Response(status, text="synthetic")

        with _client(handler) as client, pytest.raises(SourceError) as excinfo:
            client.get_json("/x/anything")
        assert excinfo.value.code == expected
        assert excinfo.value.retryable is retryable


def test_fetch_column_uses_html_body_order_and_page_title_fallback():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/x/article/viewinfo":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "title": "Viewinfo Title",
                        "author": {"name": "Synthetic Viewinfo Author"},
                        "publish_time": 946656000,
                        "mtime": 946742400,
                        "summary": "Synthetic summary",
                        "banner_url": "https://example.invalid/banner.png",
                        "image_urls": [
                            "https://example.invalid/second.png",
                            "https://example.invalid/first.png",
                        ],
                    },
                },
            )
        if request.url.path == "/read/cv1000001":
            page = (
                "<html><head><title>Body Page Title - 哔哩哔哩</title></head><body>"
                '<img data-src="//example.invalid/first.png" width="1024" height="768">'
                '<img src="https://example.invalid/static/emoji.png">'
                '<img data-src="https://example.invalid/second.png" width="512">'
                "</body></html>"
            )
            return httpx.Response(200, text=page)
        return httpx.Response(404)

    with _client(handler) as client:
        source = BilibiliSource(client)
        column = source.fetch_column("900000000001", "1000001")
    assert [img.url for img in column.images] == [
        "https://example.invalid/first.png",
        "https://example.invalid/second.png",
    ]
    assert [img.ordinal for img in column.images] == [0, 1]
    assert column.images[0].width == 1024 and column.images[0].height == 768
    assert column.author_name == "Synthetic Viewinfo Author"
    assert column.title == "Body Page Title"
    assert column.published_at == format_timestamp(946656000)
    assert column.url == "https://www.bilibili.com/read/cv1000001"
    assert column.cover_url == "https://example.invalid/banner.png"


def test_fetch_column_falls_back_to_viewinfo_when_html_page_fails():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/x/article/viewinfo":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "title": "Fallback Title",
                        "author_name": "Synthetic Author",
                        "image_urls": ["https://example.invalid/only.png"],
                    },
                },
            )
        return httpx.Response(404)

    with _client(handler) as client:
        column = BilibiliSource(client).fetch_column("900000000001", "1000002")
    assert [img.url for img in column.images] == ["https://example.invalid/only.png"]
    assert column.title == "Fallback Title"


def test_fetch_image_uses_referer_and_maps_errors():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/ok.png":
            return httpx.Response(200, content=b"\x89PNG\r\n\x1a\nsynthetic")
        if request.url.path == "/empty.png":
            return httpx.Response(200, content=b"")
        if request.url.path == "/forbidden.png":
            return httpx.Response(403, content=b"denied")
        return httpx.Response(503, content=b"down")

    with _client(handler) as client:
        source = BilibiliSource(client)
        data = source.fetch_image("https://cdn.test/ok.png")
        assert data.startswith(b"\x89PNG")
        assert seen[0].headers["referer"] == "https://www.bilibili.com/"
        for url, expected, retryable in (
            ("https://cdn.test/empty.png", "IMAGE_HTTP_ERROR", False),
            ("https://cdn.test/forbidden.png", "IMAGE_FORBIDDEN", False),
            ("https://cdn.test/down.png", "IMAGE_HTTP_ERROR", True),
        ):
            with pytest.raises(SourceError) as excinfo:
                source.fetch_image(url)
            assert excinfo.value.code == expected
            assert excinfo.value.retryable is retryable


def test_parse_article_html_images_filters_noise_and_reads_dimensions():
    html = """
    <img src="data:image/png;base64,AAAA">
    <img src="https://example.invalid/static/logo.png">
    <img data-src="//example.invalid/a.png" width="640" height="480">
    <img data-original="https://example.invalid/a.png">
    <img src="https://example.invalid/avatar/1.png">
    <img src="/relative.png">
    <img data-src="https://example.invalid/b.png" width="0" height="bad">
    """
    images = parse_article_html_images(html)
    assert images == [
        ("https://example.invalid/a.png", 640, 480),
        ("https://example.invalid/b.png", None, None),
    ]


def test_decode_js_string_and_format_timestamp():
    assert decode_js_string("\\u4e2d\\u6587") == "中文"
    assert decode_js_string("not-escaped") == "not-escaped"
    assert format_timestamp(None) is None
    assert format_timestamp(0) is None
    assert format_timestamp("2000-01-01T00:00:00+08:00") == "2000-01-01T00:00:00+08:00"
    assert format_timestamp(946656000) == "2000-01-01T00:00:00+08:00"


def test_client_rejects_non_json_payload():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    with _client(handler) as client, pytest.raises(SourceError) as excinfo:
        client.get_json("/x/anything")
    assert excinfo.value.code == "SOURCE_BAD_JSON"


def test_get_html_joins_web_base():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, text="<title>ok</title>")

    with _client(handler) as client:
        assert "ok" in client.get_html("/read/cv1000003")
    assert seen == ["https://web.test/read/cv1000003"]
