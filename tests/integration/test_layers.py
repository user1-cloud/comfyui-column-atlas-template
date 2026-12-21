from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import FAKE_ENV, make_archive, make_comfy_prompt, make_png, write_site_config
from PIL import Image

from comfyui_column_atlas.collector import collect_archive
from comfyui_column_atlas.config.paths import resolve_paths
from comfyui_column_atlas.models.hashing import sha256_bytes
from comfyui_column_atlas.parser import ParseError, fill_column
from comfyui_column_atlas.parser.models import sha_model_key
from comfyui_column_atlas.schema.validate import validate_site
from comfyui_column_atlas.site.publish import PublishOptions, publish_site
from comfyui_column_atlas.site.store import ColumnStore
from comfyui_column_atlas.storage import OriginalStore, stable_json, write_text_file


def _setup(tmp_path: Path):
    loras = tmp_path / "loras"
    loras.mkdir()
    (loras / "alpha-lora.safetensors").write_bytes(b"alpha-bytes")
    (loras / "beta-lora.safetensors").write_bytes(b"beta-bytes")
    site = tmp_path / "site"
    cfg = write_site_config(site, lora_dirs=[loras])
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)

    img_work = make_png(
        tmp_path / "src1.png",
        width=120,
        height=80,
        prompt=make_comfy_prompt(
            positive="alpha positive prompt",
            negative="alpha negative prompt",
            loras=[("alpha-lora.safetensors", 0.8, 0.8), ("beta-lora.safetensors", 0.5, 0.3)],
        ),
    )
    img_plain = make_png(tmp_path / "src2.png", width=100, height=70, color=(30, 60, 90))
    img_other = make_png(
        tmp_path / "src3.png",
        width=80,
        height=80,
        prompt=make_comfy_prompt(
            positive="second article prompt",
            negative="",
            loras=[("alpha-lora.safetensors", 0.6, 0.6)],
            model_only_loras=[("beta-lora.safetensors", 0.9)],
        ),
    )
    archive = make_archive(
        tmp_path,
        articles=[
            {
                "cvid": "1000001",
                "title": "Alpha Synthetic Column",
                "publish_time": "2000-01-01 00:00:00",
                "images": [("正文_01.png", img_work), ("正文_02.png", img_plain)],
                "image_urls": ["https://example.invalid/a1.png", "https://example.invalid/a2.png"],
                "widths": [120, 100],
                "heights": [80, 70],
            },
            {
                "cvid": "1000002",
                "title": "Plain Synthetic Column",
                "publish_time": "2000-01-02 00:00:00",
                "images": [("正文_01.png", img_other)],
                "image_urls": ["https://example.invalid/b1.png"],
                "widths": [80],
                "heights": [80],
            },
        ],
    )
    return site, cfg, paths, store, originals, archive, loras


def _collect_and_parse(site, cfg, paths, store, originals, archive):
    report = collect_archive(root=archive, store=store, originals=originals)
    assert report.errors == []
    outcomes = []
    for uid, article_id in store.list_column_refs():
        outcomes.append(
            fill_column(store=store, uid=uid, article_id=article_id, config=cfg, paths=paths)
        )
    return outcomes


def test_three_layers_produce_clean_database_and_site(tmp_path: Path):
    site, cfg, paths, store, originals, archive, loras = _setup(tmp_path)
    _collect_and_parse(site, cfg, paths, store, originals, archive)

    detail = store.load_column("900000000001", "1000001")
    assert detail is not None
    img_work, img_plain = detail.images
    assert {p.role for p in img_work.prompt_entries} == {"positive", "negative"}
    assert len(img_work.lora_usages) == 2
    assert img_work.lora_usages[0].model_key == sha_model_key(sha256_bytes(b"alpha-bytes"))
    assert img_work.lora_usages[0].filename == "alpha-lora.safetensors"
    assert img_work.lora_usages[0].sha256 == sha256_bytes(b"alpha-bytes")
    assert (img_work.lora_usages[1].strength_model, img_work.lora_usages[1].strength_clip) == (
        0.5,
        0.3,
    )
    assert {b.kind for b in img_work.base_models} == {"checkpoint", "vae", "text_encoder"}
    # The plain image simply has empty parsed data (no status/error in the database).
    assert img_plain.prompt_entries == []
    assert img_plain.lora_usages == []
    assert img_plain.base_models == []

    column_text = (paths.output_dir / "articles/900000000001/1000001.json").read_text(
        encoding="utf-8"
    )
    for forbidden_key in (
        "parse_status",
        "has_workflow",
        "workflow_image_count",
        "error",
        "issues",
        "warnings",
        "local_status",
        "not_checked",
    ):
        assert forbidden_key not in column_text

    out = publish_site(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV)
    assert out.exit_code == 0, out.error
    assert out.report["articles"] == 2
    assert out.report["images"] == 3
    assert out.report["models"] == 2
    data = paths.output_dir
    assert not (data / "report.json").exists()
    assert validate_site(data, paths.media_dir).ok
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "2.0.0"
    assert manifest["counts"] == {"articles": 2, "images": 3, "models": 2, "authors": 1}
    # newest first
    assert manifest["files"]["article_files"] == [
        "articles/900000000001/1000002.json",
        "articles/900000000001/1000001.json",
    ]

    # Derived indexes; plain column is included too (empty data is still valid).
    index = json.loads((data / "articles.index.json").read_text(encoding="utf-8"))["articles"]
    assert [a["article_id"] for a in index] == ["1000002", "1000001"]
    # Derived index carries workflow counts for the home-page filter/cards;
    # database records above never store has_workflow/workflow_image_count.
    index_by_id = {a["article_id"]: a for a in index}
    assert index_by_id["1000001"]["has_workflow"] is True
    assert index_by_id["1000001"]["workflow_image_count"] == 1
    assert isinstance(index_by_id["1000002"]["has_workflow"], bool)
    models = json.loads((data / "models.index.json").read_text(encoding="utf-8"))["models"]
    alpha = next(m for m in models if m["marker"] == "alpha-lora")
    assert alpha["model_key"] == sha_model_key(sha256_bytes(b"alpha-bytes"))
    assert len(alpha["usages"]) == 2
    assert all("local_status" not in m for m in models)

    # Media derivatives exist as clean WebP.
    reloaded = store.load_column("900000000001", "1000001")
    assert reloaded is not None
    info = reloaded.images[0].derivatives.thumbnail
    actual = paths.media_dir / info.path[len("media/") :]
    assert actual.exists()
    with Image.open(actual) as im:
        assert im.format == "WEBP"
        assert set(im.info).issubset({"background", "loop"})
        assert dict(im.getexif()) == {}

    # No local paths in public data.
    for path in data.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert str(tmp_path) not in text


def test_publish_is_reproducible_and_dry_run_writes_nothing(tmp_path: Path):
    site, cfg, paths, store, originals, archive, _ = _setup(tmp_path)
    _collect_and_parse(site, cfg, paths, store, originals, archive)
    assert publish_site(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV).exit_code == 0
    snapshot = {
        str(p.relative_to(paths.output_dir)): p.read_bytes()
        for p in sorted(paths.output_dir.rglob("*"))
        if p.is_file()
    }
    second = publish_site(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV)
    assert second.exit_code == 0
    assert second.report["changed_files"] == []
    snapshot2 = {
        str(p.relative_to(paths.output_dir)): p.read_bytes()
        for p in sorted(paths.output_dir.rglob("*"))
        if p.is_file()
    }
    assert snapshot == snapshot2

    dry = publish_site(
        config=cfg, paths=paths, site_dir=site, env=FAKE_ENV, options=PublishOptions(dry_run=True)
    )
    assert dry.exit_code == 0 and dry.preview is not None
    snapshot3 = {
        str(p.relative_to(paths.output_dir)): p.read_bytes()
        for p in sorted(paths.output_dir.rglob("*"))
        if p.is_file()
    }
    assert snapshot == snapshot3


def test_parser_errors_stay_in_parser_layer_and_db_gets_empty_values(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site)
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)
    corrupt = make_png(tmp_path / "corrupt.png")
    bad_prompt_png = make_png(tmp_path / "bad.png", prompt="{not valid json")
    archive = make_archive(
        tmp_path,
        articles=[
            {
                "cvid": "1000001",
                "title": "Broken Images",
                "images": [
                    ("正文_01.png", corrupt),
                    ("正文_02.png", bad_prompt_png),
                ],
                "image_urls": [
                    "https://example.invalid/corrupt.png",
                    "https://example.invalid/bad.png",
                ],
            }
        ],
    )
    collect_archive(root=archive, store=store, originals=originals)
    # First make the stored original corrupt and remove the other local original.
    originals.store_bytes("https://example.invalid/corrupt.png", b"not an image at all")
    originals.index.pop("https://example.invalid/bad.png", None)
    originals.save()

    outcome = fill_column(
        store=store, uid="900000000001", article_id="1000001", config=cfg, paths=paths
    )
    assert outcome.errors
    statuses = {d.ordinal: d for d in outcome.images}
    assert statuses[0].status == "corrupt" and statuses[0].error == "CORRUPT"
    assert statuses[1].status == "original_unavailable"
    detail = store.load_column("900000000001", "1000001")
    assert detail is not None
    for image in detail.images:
        assert image.prompt_entries == []
        assert image.lora_usages == []
        assert image.base_models == []
    # Publishing still works and never records parse errors.
    out = publish_site(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV)
    assert out.exit_code == 0, out.error
    assert validate_site(paths.output_dir, paths.media_dir).ok
    for path in paths.output_dir.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "CORRUPT" not in text and "original_unavailable" not in text


def test_parse_column_with_explicit_images_and_manual_editing(tmp_path: Path):
    site, cfg, paths, store, originals, archive, _ = _setup(tmp_path)
    collect_archive(root=archive, store=store, originals=originals)

    wrong = [tmp_path / "src1.png"]
    with pytest.raises(ParseError):
        fill_column(
            store=store,
            uid="900000000001",
            article_id="1000001",
            config=cfg,
            paths=paths,
            image_files=wrong,
        )

    # Column with one image gets parsed from an explicit arbitrary file.
    store.save_column(store.load_column("900000000001", "1000002"))
    outcome = fill_column(
        store=store,
        uid="900000000001",
        article_id="1000002",
        config=cfg,
        paths=paths,
        image_files=[tmp_path / "src3.png"],
    )
    assert outcome.errors == []
    detail = store.load_column("900000000001", "1000002")
    assert detail is not None
    assert [p.text for p in detail.images[0].prompt_entries] == ["second article prompt"]
    assert len(detail.images[0].lora_usages) == 2

    # Manual edits to column attributes are preserved and picked up by publish.
    payload = detail.model_dump(mode="json")
    payload["title"] = "Manually Renamed Column"
    payload["images"][0]["prompt_entries"] = [
        {"role": "positive", "text": "hand written prompt", "source_node_id": "10"}
    ]
    write_text_file(paths.output_dir / "articles/900000000001/1000002.json", stable_json(payload))
    out = publish_site(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV)
    assert out.exit_code == 0, out.error
    published = json.loads(
        (paths.output_dir / "articles/900000000001/1000002.json").read_text(encoding="utf-8")
    )
    assert published["title"] == "Manually Renamed Column"
    assert published["images"][0]["prompt_entries"][0]["text"] == "hand written prompt"
    search = json.loads((paths.output_dir / "search/zh-CN.json").read_text(encoding="utf-8"))
    doc = next(d for d in search["documents"] if d["article_id"] == "1000002")
    assert doc["title"] == "Manually Renamed Column"
    assert "hand written prompt" in doc["text"]


def test_publish_blocks_privacy_leak(tmp_path: Path):
    site, cfg, paths, store, originals, archive, _ = _setup(tmp_path)
    collect_archive(root=archive, store=store, originals=originals)
    payload = store.load_column("900000000001", "1000002").model_dump(mode="json")
    payload["title"] = "leak " + "synthetic-private-string"
    write_text_file(paths.output_dir / "articles/900000000001/1000002.json", stable_json(payload))
    cfg.privacy.forbidden_strings = ["synthetic-private-string"]
    out = publish_site(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV)
    assert out.exit_code == 2
    assert "privacy scan failed" in (out.error or "")
    assert not (paths.output_dir / "manifest.json").exists()


def test_run_sync_parses_only_pending_columns(tmp_path: Path, monkeypatch):
    from comfyui_column_atlas.collector import CollectedImage, CollectorReport, upsert_column
    from comfyui_column_atlas.collector import sync as sync_module

    site, cfg, paths, store, originals, archive, _ = _setup(tmp_path)
    collect_archive(root=archive, store=store, originals=originals)

    def fake_collect(**kwargs):
        return CollectorReport(added=["900000000001/1000001", "900000000001/1000002"])

    monkeypatch.setattr(sync_module, "collect_bilibili", fake_collect)
    first = sync_module.run_sync(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV)
    assert first.exit_code == 0, first.error
    assert len(first.parse) == 2
    assert (paths.output_dir / "manifest.json").exists()

    # Second manual run: nothing changed -> no column is re-parsed.
    monkeypatch.setattr(sync_module, "collect_bilibili", lambda **kwargs: CollectorReport())
    second = sync_module.run_sync(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV)
    assert second.exit_code == 0
    assert second.parse == []

    # A brand-new column (even if the collector reported no changes) is parsed.
    img = make_png(
        tmp_path / "late.png",
        width=48,
        height=48,
        prompt=make_comfy_prompt(positive="late prompt"),
    )
    _path, sha = originals.store_bytes("https://example.invalid/late.png", img)
    upsert_column(
        store=store,
        uid="900000000001",
        author_name="Synthetic Author",
        article_id="1000099",
        title="Late Column",
        url="https://www.bilibili.com/read/cv1000099",
        published_at="2000-01-05T00:00:00+08:00",
        updated_at=None,
        images=[CollectedImage(url="https://example.invalid/late.png", sha256=sha)],
    )
    originals.save()
    third = sync_module.run_sync(config=cfg, paths=paths, site_dir=site, env=FAKE_ENV)
    assert [p["article_id"] for p in third.parse] == ["1000099"]
    detail = store.load_column("900000000001", "1000099")
    assert detail is not None
    assert detail.images[0].prompt_entries[0].text == "late prompt"
