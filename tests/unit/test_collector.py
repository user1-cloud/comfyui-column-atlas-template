from __future__ import annotations

from pathlib import Path

import httpx
from conftest import make_archive, make_comfy_prompt, make_png, write_site_config

from comfyui_column_atlas.collector import (
    BilibiliApi,
    collect_archive,
    collect_bilibili,
    parse_article_detail,
)
from comfyui_column_atlas.collector.bilibili import sign_wbi
from comfyui_column_atlas.config.paths import resolve_paths
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import OriginalStore


def test_archive_import_registers_all_columns_and_originals(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site)
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)

    img1 = make_png(tmp_path / "a1.png", width=60, height=40)
    img2 = make_png(tmp_path / "a2.png", width=50, height=50)
    root = make_archive(
        tmp_path,
        articles=[
            {
                "cvid": "1000001",
                "title": "Column One",
                "images": [("正文_01.png", img1), ("正文_02.png", img2)],
                "image_urls": [
                    "https://example.invalid/a1.png",
                    "https://example.invalid/a2.png",
                ],
                "widths": [60, 50],
                "heights": [40, 50],
            },
            {
                "cvid": "1000002",
                "title": "Plain Column",
                "images": [("正文_01.png", img2)],
                "image_urls": ["https://example.invalid/plain.png"],
            },
        ],
    )
    report = collect_archive(root=root, store=store, originals=originals)
    assert report.errors == []
    assert sorted(report.added) == ["900000000001/1000001", "900000000001/1000002"]

    detail = store.load_column("900000000001", "1000001")
    assert detail is not None
    assert detail.image_count == 2
    assert [i.ordinal for i in detail.images] == [0, 1]
    assert all(i.prompt_entries == [] and i.lora_usages == [] for i in detail.images)
    assert detail.images[0].width == 60 and detail.images[0].height == 40
    originals_reloaded = OriginalStore(paths.cache_dir, paths.originals_dir)
    assert originals_reloaded.get_existing("https://example.invalid/a1.png") is not None

    # Re-import is idempotent.
    report2 = collect_archive(root=root, store=store, originals=originals)
    assert report2.added == [] and report2.updated == []
    assert len(report2.unchanged) == 2


def test_parse_article_detail_prefers_original_opus_images():
    payload = {
        "code": 0,
        "data": {
            "title": "Synthetic Article",
            "author": {"name": "Synthetic Author"},
            "publish_time": 946656000,
            "mtime": 946742400,
            "opus": {
                "content": {
                    "paragraphs": [
                        {"para_type": 1},
                        {
                            "para_type": 2,
                            "pic": {
                                "pics": [
                                    {
                                        "url": "https://i0.hdslb.com/bfs/a.png@100w.webp",
                                        "width": 100,
                                        "height": 200,
                                    }
                                ]
                            },
                        },
                        {
                            "para_type": 2,
                            "pic": {
                                "pics": [
                                    {
                                        "url": "http://i0.hdslb.com/bfs/b.png@20w",
                                        "width": 5,
                                        "height": 6,
                                    }
                                ]
                            },
                        },
                    ]
                }
            },
            "image_urls": ["https://i0.hdslb.com/bfs/a.png"],
        },
    }
    meta = parse_article_detail("1000001", payload)
    assert meta["title"] == "Synthetic Article"
    assert meta["author_name"] == "Synthetic Author"
    assert meta["published_at"].endswith("+08:00")
    assert meta["updated_at"] != meta["published_at"]
    assert [i["url"] for i in meta["images"]] == [
        "https://i0.hdslb.com/bfs/a.png",
        "https://i0.hdslb.com/bfs/b.png",
    ]
    assert meta["images"][0]["width"] == 100


def test_collect_bilibili_downloads_and_registers_columns(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site, uids=["900000000001"])
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    img_bytes = make_png(tmp_path / "img.png", width=40, height=30)
    requests_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(f"{request.url.host}{request.url.path}")
        if request.url.path == "/":
            return httpx.Response(200, text="ok")
        if request.url.path == "/x/frontend/finger/spi":
            return httpx.Response(200, json={"code": 0, "data": {}})
        if request.url.path == "/x/web-interface/nav":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "wbi_img": {
                            "img_url": "https://i0.hdslb.com/bfs/wbi/7cd084941338484aae1ad9425b84077c.png",
                            "sub_url": "https://i0.hdslb.com/bfs/wbi/4932caff0ff746eab6f01bf08b70ac45.png",
                        }
                    },
                },
            )
        if request.url.path == "/x/space/wbi/arc/search":
            return httpx.Response(
                200, json={"code": 0, "data": {"page": {"count": 0}, "list": {"vlist": []}}}
            )
        if request.url.path == "/x/space/wbi/article":
            assert request.url.params.get("mid") == "900000000001"
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "count": 1,
                        "articles": [
                            {
                                "id": 1000001,
                                "title": "Remote Column",
                                "publish_time": 946656000,
                                "mtime": 946656000,
                                "author": {"name": "Remote Author"},
                            }
                        ],
                    },
                },
            )
        if request.url.path == "/x/polymer/web-dynamic/v1/feed/space":
            return httpx.Response(
                200, json={"code": 0, "data": {"items": [], "has_more": False, "offset": ""}}
            )
        if request.url.path == "/x/polymer/web-dynamic/v1/opus/feed/space":
            return httpx.Response(
                200, json={"code": 0, "data": {"items": [], "has_more": False, "offset": ""}}
            )
        if request.url.path == "/x/article/view":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "title": "Remote Column",
                        "author": {"name": "Remote Author"},
                        "publish_time": 946656000,
                        "mtime": 946656000,
                        "opus": {
                            "opus_id": 2000000000000000001,
                            "content": {
                                "paragraphs": [
                                    {
                                        "para_type": 2,
                                        "pic": {
                                            "pics": [
                                                {
                                                    "url": "https://i0.hdslb.com/bfs/x.png@10w",
                                                    "width": 40,
                                                    "height": 30,
                                                }
                                            ]
                                        },
                                    }
                                ]
                            },
                        },
                    },
                },
            )
        if request.url.host == "i0.hdslb.com":
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(404)

    api = BilibiliApi(
        config=cfg.sources.bilibili, transport=httpx.MockTransport(handler), sleep=lambda _s: None
    )
    report = collect_bilibili(
        config=cfg.sources.bilibili,
        paths=paths,
        store=store,
        originals=originals,
        api=api,
    )
    assert report.errors == []
    assert report.added == ["900000000001/1000001"]
    assert report.images_downloaded == 1
    detail = store.load_column("900000000001", "1000001")
    assert detail is not None
    assert detail.title == "Remote Column"
    assert detail.images[0].original_url == "https://i0.hdslb.com/bfs/x.png"
    assert detail.images[0].width == 40 and detail.images[0].height == 30
    assert detail.images[0].prompt_entries == []
    assert detail.opus_id == "2000000000000000001"
    # originals stored for the parser layer
    assert originals.get_existing("https://i0.hdslb.com/bfs/x.png") is not None
    assert store.load_authors().authors[0].name == "Remote Author"

    # Second run uses cached list/detail and already downloaded original.
    api2 = BilibiliApi(
        config=cfg.sources.bilibili, transport=httpx.MockTransport(handler), sleep=lambda _s: None
    )
    report2 = collect_bilibili(
        config=cfg.sources.bilibili,
        paths=paths,
        store=store,
        originals=originals,
        api=api2,
    )
    assert report2.unchanged == ["900000000001/1000001"]
    assert report2.images_downloaded == 0 and report2.images_reused == 1


def test_collect_bilibili_includes_pure_opus_and_dedups_cv_opus(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site, uids=["900000000001"])
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    img_bytes = make_png(tmp_path / "img.png", width=40, height=30)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/":
            return httpx.Response(200, text="ok")
        if path == "/x/frontend/finger/spi":
            return httpx.Response(200, json={"code": 0, "data": {}})
        if path == "/x/web-interface/nav":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "wbi_img": {
                            "img_url": "https://i0.hdslb.com/bfs/wbi/7cd084941338484aae1ad9425b84077c.png",
                            "sub_url": "https://i0.hdslb.com/bfs/wbi/4932caff0ff746eab6f01bf08b70ac45.png",
                        }
                    },
                },
            )
        if path == "/x/space/wbi/arc/search":
            return httpx.Response(
                200, json={"code": 0, "data": {"page": {"count": 0}, "list": {"vlist": []}}}
            )
        if path == "/x/space/wbi/article":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "count": 1,
                        "articles": [
                            {
                                "id": 1000001,
                                "title": "Remote Column",
                                "publish_time": 946656000,
                                "mtime": 946656000,
                                "author": {"name": "Remote Author"},
                            }
                        ],
                    },
                },
            )
        if path == "/x/article/view":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "title": "Remote Column",
                        "author": {"name": "Remote Author"},
                        "publish_time": 946656000,
                        "mtime": 946656000,
                        "opus": {
                            "opus_id": 2000000000000000001,
                            "content": {
                                "paragraphs": [
                                    {
                                        "para_type": 2,
                                        "pic": {
                                            "pics": [
                                                {
                                                    "url": "https://i0.hdslb.com/bfs/x.png",
                                                    "width": 40,
                                                    "height": 30,
                                                }
                                            ]
                                        },
                                    }
                                ]
                            },
                        },
                    },
                },
            )
        if path == "/x/polymer/web-dynamic/v1/feed/space":
            return httpx.Response(
                200, json={"code": 0, "data": {"items": [], "has_more": False, "offset": ""}}
            )
        if path == "/x/polymer/web-dynamic/v1/opus/feed/space":
            assert request.url.params.get("host_mid") == "900000000001"
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "items": [
                            {
                                "opus_id": "3000000000000000002",
                                "content": "Pure Opus",
                                "pub_time": "",
                            },
                            {
                                # cv-backed opus must not become a duplicate column
                                "opus_id": "2000000000000000001",
                                "content": "Remote Column",
                                "pub_time": "",
                            },
                        ],
                        "has_more": False,
                        "offset": "",
                    },
                },
            )
        if path == "/x/polymer/web-dynamic/v1/opus/detail":
            assert request.url.params.get("id") == "3000000000000000002"
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "item": {
                            "id_str": "3000000000000000002",
                            "basic": {"title": "Pure Opus - 哔哩哔哩"},
                            "modules": [
                                {
                                    "module_type": "MODULE_TYPE_TITLE",
                                    "module_title": {"title": "Pure Opus"},
                                },
                                {
                                    "module_type": "MODULE_TYPE_AUTHOR",
                                    "module_author": {
                                        "name": "Remote Author",
                                        "mid": 900000000001,
                                        "pub_ts": 1797614519,
                                    },
                                },
                                {
                                    "module_type": "MODULE_TYPE_CONTENT",
                                    "module_content": {
                                        "paragraphs": [
                                            {
                                                "para_type": 2,
                                                "pic": {
                                                    "pics": [
                                                        {
                                                            "url": "http://i0.hdslb.com/bfs/p1.png@100w",
                                                            "width": 2720,
                                                            "height": 1536,
                                                        }
                                                    ]
                                                },
                                            },
                                            {
                                                "para_type": 2,
                                                "pic": {
                                                    "pics": [
                                                        {
                                                            "url": "http://i0.hdslb.com/bfs/p2.png",
                                                            "width": 2720,
                                                            "height": 1536,
                                                        }
                                                    ]
                                                },
                                            },
                                        ]
                                    },
                                },
                            ],
                        }
                    },
                },
            )
        if request.url.host == "i0.hdslb.com":
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(404)

    api = BilibiliApi(
        config=cfg.sources.bilibili, transport=httpx.MockTransport(handler), sleep=lambda _s: None
    )
    report = collect_bilibili(
        config=cfg.sources.bilibili, paths=paths, store=store, originals=originals, api=api
    )
    assert report.errors == []
    assert report.added == ["900000000001/1000001", "900000000001/3000000000000000002"]
    pure = store.load_column("900000000001", "3000000000000000002")
    assert pure is not None
    assert pure.title == "Pure Opus"
    assert pure.url == "https://www.bilibili.com/opus/3000000000000000002"
    assert pure.opus_id == "3000000000000000002"
    assert pure.published_at is not None and pure.published_at.endswith("+08:00")
    assert [i.original_url for i in pure.images] == [
        "https://i0.hdslb.com/bfs/p1.png",
        "https://i0.hdslb.com/bfs/p2.png",
    ]
    # The cv-backed opus was deduplicated, not added as a second column.
    assert store.load_column("900000000001", "2000000000000000001") is None


def test_collect_bilibili_collects_all_dynamic_types(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site, uids=["900000000001"])
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    img_bytes = make_png(tmp_path / "img.png", width=20, height=20)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/":
            return httpx.Response(200, text="ok")
        if path == "/x/frontend/finger/spi":
            return httpx.Response(200, json={"code": 0, "data": {}})
        if path == "/x/web-interface/nav":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "wbi_img": {
                            "img_url": "https://i0.hdslb.com/bfs/wbi/7cd084941338484aae1ad9425b84077c.png",
                            "sub_url": "https://i0.hdslb.com/bfs/wbi/4932caff0ff746eab6f01bf08b70ac45.png",
                        }
                    },
                },
            )
        if path == "/x/space/wbi/arc/search":
            return httpx.Response(
                200, json={"code": 0, "data": {"page": {"count": 0}, "list": {"vlist": []}}}
            )
        if path == "/x/space/wbi/article":
            return httpx.Response(200, json={"code": 0, "data": {"count": 0, "articles": []}})
        if path == "/x/polymer/web-dynamic/v1/feed/space":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "items": [
                            {
                                "id_str": "5001",
                                "type": "DYNAMIC_TYPE_AV",
                                "modules": {
                                    "module_author": {
                                        "name": "Remote Author",
                                        "mid": 900000000001,
                                        "pub_ts": 1797000000,
                                    },
                                    "module_dynamic": {
                                        "major": {
                                            "type": "MAJOR_TYPE_ARCHIVE",
                                            "archive": {
                                                "title": "Video One",
                                                "bvid": "BV1synthetic",
                                                "cover": "http://i0.hdslb.com/bfs/cover.jpg",
                                                "jump_url": "//www.bilibili.com/video/BV1synthetic",
                                            },
                                        }
                                    },
                                },
                            },
                            {
                                "id_str": "5002",
                                "type": "DYNAMIC_TYPE_FORWARD",
                                "modules": {
                                    "module_author": {
                                        "name": "Remote Author",
                                        "mid": 900000000001,
                                        "pub_ts": 1796900000,
                                    },
                                    "module_dynamic": {"desc": {"text": "转发动态"}},
                                },
                                "orig": {
                                    "id_str": "5003",
                                    "type": "DYNAMIC_TYPE_DRAW",
                                    "modules": {
                                        "module_dynamic": {
                                            "major": {
                                                "type": "MAJOR_TYPE_OPUS",
                                                "opus": {
                                                    "title": "Forwarded Opus",
                                                    "pics": [
                                                        {
                                                            "url": "http://i0.hdslb.com/bfs/fwd.png",
                                                            "width": 100,
                                                            "height": 50,
                                                        }
                                                    ],
                                                },
                                            }
                                        }
                                    },
                                },
                            },
                            {
                                "id_str": "5004",
                                "type": "DYNAMIC_TYPE_WORD",
                                "modules": {
                                    "module_author": {
                                        "name": "Remote Author",
                                        "mid": 900000000001,
                                        "pub_ts": 1796800000,
                                    },
                                    "module_dynamic": {"desc": {"text": "Just text"}},
                                },
                            },
                            {
                                "id_str": "5005",
                                "type": "DYNAMIC_TYPE_DRAW",
                                "modules": {
                                    "module_author": {
                                        "name": "Remote Author",
                                        "mid": 900000000001,
                                        "pub_ts": 1796700000,
                                    },
                                    "module_dynamic": {
                                        "major": {
                                            "type": "MAJOR_TYPE_OPUS",
                                            "opus": {"title": "Pure Opus"},
                                        }
                                    },
                                },
                            },
                        ],
                        "has_more": False,
                        "offset": "",
                    },
                },
            )
        if path == "/x/polymer/web-dynamic/v1/opus/detail":
            assert request.url.params.get("id") == "5005"
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "item": {
                            "id_str": "5005",
                            "basic": {"title": "Pure Opus - 哔哩哔哩"},
                            "modules": [
                                {
                                    "module_type": "MODULE_TYPE_TITLE",
                                    "module_title": {"text": "Pure Opus"},
                                },
                                {
                                    "module_type": "MODULE_TYPE_AUTHOR",
                                    "module_author": {
                                        "name": "Remote Author",
                                        "mid": 900000000001,
                                        "pub_ts": 1796700000,
                                    },
                                },
                                {
                                    "module_type": "MODULE_TYPE_CONTENT",
                                    "module_content": {
                                        "paragraphs": [
                                            {
                                                "para_type": 2,
                                                "pic": {
                                                    "pics": [
                                                        {
                                                            "url": "http://i0.hdslb.com/bfs/p.png",
                                                            "width": 64,
                                                            "height": 64,
                                                        }
                                                    ]
                                                },
                                            }
                                        ]
                                    },
                                },
                            ],
                        }
                    },
                },
            )
        if path == "/x/polymer/web-dynamic/v1/opus/feed/space":
            return httpx.Response(
                200, json={"code": 0, "data": {"items": [], "has_more": False, "offset": ""}}
            )
        if request.url.host == "i0.hdslb.com":
            return httpx.Response(200, content=img_bytes)
        return httpx.Response(404)

    api = BilibiliApi(
        config=cfg.sources.bilibili, transport=httpx.MockTransport(handler), sleep=lambda _s: None
    )
    report = collect_bilibili(
        config=cfg.sources.bilibili, paths=paths, store=store, originals=originals, api=api
    )
    assert report.errors == []
    assert report.added == [
        "900000000001/5001",
        "900000000001/5002",
        "900000000001/5004",
        "900000000001/5005",
    ]
    video = store.load_column("900000000001", "5001")
    assert video is not None
    assert video.title == "Video One"
    assert video.url == "https://www.bilibili.com/video/BV1synthetic"
    assert video.images[0].original_url == "https://i0.hdslb.com/bfs/cover.jpg"
    fwd = store.load_column("900000000001", "5002")
    assert fwd is not None
    assert fwd.title == "Forwarded Opus"
    assert fwd.url == "https://t.bilibili.com/5002"
    assert fwd.images[0].original_url == "https://i0.hdslb.com/bfs/fwd.png"
    text = store.load_column("900000000001", "5004")
    assert text is not None
    assert text.title == "Just text"
    assert text.image_count == 0
    opus = store.load_column("900000000001", "5005")
    assert opus is not None
    assert opus.opus_id == "5005"
    assert opus.url == "https://www.bilibili.com/opus/5005"


def test_sign_wbi_is_deterministic():
    signed = sign_wbi({"mid": "1", "pn": 1}, "a" * 32, "b" * 32, wts=1700000000)
    assert signed["wts"] == "1700000000"
    assert len(signed["w_rid"]) == 32
    assert list(signed)[:3] == ["mid", "pn", "wts"]
    assert sign_wbi({"mid": "1", "pn": 1}, "a" * 32, "b" * 32, wts=1700000000) == signed


def test_collect_limits_images_per_article_and_prefers_workflow_images(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site, uids=["900000000001"])
    assert cfg.sources.bilibili.max_images_per_article == 10
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    plain = make_png(tmp_path / "plain.png", width=20, height=20)
    marked = make_png(tmp_path / "marked.png", width=20, height=20, prompt=make_comfy_prompt())
    assert b"class_type" in marked and b"class_type" not in plain

    payload_by_path: dict[str, bytes] = {}
    pics = []
    for i in range(12):
        url = f"https://i0.hdslb.com/bfs/p{i}.png"
        pics.append({"url": url, "width": 20, "height": 20})
        payload_by_path[f"/bfs/p{i}.png"] = marked if i in (9, 11) else plain

    full_downloads: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/":
            return httpx.Response(200, text="ok")
        if path == "/x/frontend/finger/spi":
            return httpx.Response(200, json={"code": 0, "data": {}})
        if path == "/x/web-interface/nav":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "wbi_img": {
                            "img_url": "https://i0.hdslb.com/bfs/wbi/7cd084941338484aae1ad9425b84077c.png",
                            "sub_url": "https://i0.hdslb.com/bfs/wbi/4932caff0ff746eab6f01bf08b70ac45.png",
                        }
                    },
                },
            )
        if path in ("/x/space/wbi/arc/search", "/x/space/wbi/article"):
            if path == "/x/space/wbi/arc/search":
                return httpx.Response(
                    200, json={"code": 0, "data": {"page": {"count": 0}, "list": {"vlist": []}}}
                )
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "count": 1,
                        "articles": [
                            {
                                "id": 1000001,
                                "title": "Long Column",
                                "publish_time": 946656000,
                                "mtime": 946656000,
                                "author": {"name": "Remote Author"},
                            }
                        ],
                    },
                },
            )
        if path == "/x/polymer/web-dynamic/v1/feed/space":
            return httpx.Response(
                200, json={"code": 0, "data": {"items": [], "has_more": False, "offset": ""}}
            )
        if path == "/x/polymer/web-dynamic/v1/opus/feed/space":
            return httpx.Response(
                200, json={"code": 0, "data": {"items": [], "has_more": False, "offset": ""}}
            )
        if path == "/x/article/view":
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "title": "Long Column",
                        "author": {"name": "Remote Author"},
                        "publish_time": 946656000,
                        "mtime": 946656000,
                        "opus": {
                            "content": {
                                "paragraphs": [
                                    {"para_type": 2, "pic": {"pics": [pic]}} for pic in pics
                                ]
                            }
                        },
                    },
                },
            )
        if path in payload_by_path:
            if not request.headers.get("range"):
                full_downloads.append(path)
            return httpx.Response(200, content=payload_by_path[path])
        return httpx.Response(404)

    api = BilibiliApi(
        config=cfg.sources.bilibili, transport=httpx.MockTransport(handler), sleep=lambda _s: None
    )
    report = collect_bilibili(
        config=cfg.sources.bilibili,
        paths=paths,
        store=store,
        originals=originals,
        api=api,
    )
    assert report.errors == []
    assert report.images_downloaded == 10
    assert report.images_skipped == 2

    detail = store.load_column("900000000001", "1000001")
    assert detail is not None and detail.image_count == 10
    urls = [i.original_url for i in detail.images]
    # Workflow images at index 9 and 11 were preferred over plain ones at 8 and 10.
    assert urls == [f"https://i0.hdslb.com/bfs/p{i}.png" for i in (0, 1, 2, 3, 4, 5, 6, 7, 9, 11)]
    assert [i.ordinal for i in detail.images] == list(range(10))
    assert originals.get_existing("https://i0.hdslb.com/bfs/p8.png") is None
    assert originals.get_existing("https://i0.hdslb.com/bfs/p10.png") is None
    assert sorted(full_downloads) == sorted(
        f"/bfs/p{i}.png" for i in (0, 1, 2, 3, 4, 5, 6, 7, 9, 11)
    )
