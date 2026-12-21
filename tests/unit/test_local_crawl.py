from __future__ import annotations

import json
from pathlib import Path

import pytest

from comfyui_column_atlas.sources.base import SourceError
from comfyui_column_atlas.sources.local_crawl import LocalCrawlSource


def _write_crawl(root: Path) -> None:
    folder = root / "01_测试文章"
    folder.mkdir(parents=True)
    (folder / "正文_01.png").write_bytes(b"fake-png-bytes")
    (folder / "专栏.md").write_text(
        "# 测试文章\n\n## 封面\n\n![封面](封面.png)\n\n## 正文\n\n"
        "![正文图01](正文_01.png)\n\n这是正文摘要。\n",
        encoding="utf-8",
    )
    manifest = {
        "generated_at": "2026-12-20 00:00:00",
        "up": {"mid": "1454195719", "name": "LoginAnonymous"},
        "articles": [
            {
                "seq": 1,
                "cvid": 900001,
                "opus_id": 123,
                "title": "测试文章",
                "folder": "01_测试文章",
                "publish_time": "2026-09-06 16:19:58",
                "url": "https://www.bilibili.com/read/cv900001",
                "body_image_count": 1,
                "cover_count": 1,
            }
        ],
        "images": [
            {
                "seq": 1,
                "cvid": 900001,
                "kind": "封面",
                "index": 1,
                "filename": "封面.png",
                "folder": "01_测试文章",
                "url": "https://i0.hdslb.com/cover.png",
                "download_ok": True,
            },
            {
                "seq": 1,
                "cvid": 900001,
                "kind": "正文图",
                "index": 1,
                "filename": "正文_01.png",
                "folder": "01_测试文章",
                "url": "https://i0.hdslb.com/body.png",
                "width": 640,
                "height": 480,
                "download_ok": True,
            },
        ],
    }
    (root / "清单.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def test_local_crawl_lists_and_fetches_without_network(tmp_path: Path):
    _write_crawl(tmp_path)
    source = LocalCrawlSource(tmp_path)
    assert source.uids == ["1454195719"]

    listed = source.list_columns("1454195719")
    assert len(listed.items) == 1
    summary = listed.items[0]
    assert summary.article_id == "900001"
    assert summary.author_name == "LoginAnonymous"
    assert summary.published_at == "2026-09-06T16:19:58+08:00"
    assert summary.summary == "这是正文摘要。"
    assert summary.cover_url is None
    assert summary.fingerprint

    column = source.fetch_column("1454195719", "900001", summary)
    assert column.author_uid == "1454195719"
    assert [img.url for img in column.images] == ["https://i0.hdslb.com/body.png"]
    assert (column.images[0].width, column.images[0].height) == (640, 480)
    assert source.fetch_image(column.images[0].url) == b"fake-png-bytes"


def test_local_crawl_missing_manifest_and_article(tmp_path: Path):
    with pytest.raises(SourceError) as exc:
        LocalCrawlSource(tmp_path / "missing")
    assert exc.value.code == "LOCAL_MANIFEST_NOT_FOUND"

    _write_crawl(tmp_path)
    source = LocalCrawlSource(tmp_path)
    with pytest.raises(SourceError) as exc2:
        source.fetch_column("1454195719", "999999")
    assert exc2.value.code == "LOCAL_ARTICLE_NOT_FOUND"
