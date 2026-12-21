from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from conftest import make_comfy_prompt, make_png, write_site_config

from comfyui_column_atlas.config.paths import resolve_paths
from comfyui_column_atlas.migrate.legacy import migrate_legacy
from comfyui_column_atlas.schema.validate import validate_site


def test_migrate_json_imports_workflow_articles_and_is_idempotent(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site)
    paths = resolve_paths(cfg)
    source = tmp_path / "legacy"
    (source / "images").mkdir(parents=True)
    prompt = make_comfy_prompt(
        positive="legacy positive prompt",
        negative="legacy negative prompt",
        loras=[("legacy-style.safetensors", 0.8, 0.6)],
        checkpoint="legacy-checkpoint.safetensors",
    )
    png_bytes = make_png(
        source / "images" / "a.png",
        width=80,
        height=48,
        prompt=prompt,
        extra_text={"comment": "synthetic legacy note"},
    )
    from comfyui_column_atlas.models.hashing import sha256_bytes

    image_sha = sha256_bytes(png_bytes)
    model_sha = "ab" * 32
    payload = {
        "articles": [
            {
                "article_id": "2000001",
                "author_uid": "900000000001",
                "author_name": "Synthetic Author",
                "title": "Legacy With Workflow",
                "published_at": 946656000,
                "images": [
                    {
                        "original_url": "https://example.invalid/a.png",
                        "local_path": "images/a.png",
                    }
                ],
            },
            {
                "article_id": "2000002",
                "author_uid": "900000000001",
                "title": "Legacy Without Workflow",
                "images": [{"original_url": "https://example.invalid/b.png"}],
            },
        ],
        "models": [
            {
                "name": "legacy-style.safetensors",
                "sha256": model_sha,
                "local_status": "present",
                "civitai_status": "unmatched",
            }
        ],
    }
    (source / "articles.json").write_text(json.dumps(payload), encoding="utf-8")

    outcome = migrate_legacy(source_dir=source, site_dir=site, paths=paths, site_config=cfg)
    assert outcome.exit_code == 0, outcome.report
    assert outcome.report["status"] == "ok"
    assert outcome.report["articles_imported"] == 1
    assert outcome.report["articles_excluded_without_workflow"] == 1
    assert outcome.report["images_total"] == 1
    assert outcome.report["models_total"] == 1

    index = json.loads((paths.output_dir / "articles.index.json").read_text(encoding="utf-8"))
    assert index["schema_version"] == "1.0.0"
    assert [a["article_id"] for a in index["articles"]] == ["2000001"]
    summary = index["articles"][0]
    assert summary["thumbnail"] is not None
    assert summary["preview"] is not None

    detail_path = paths.output_dir / "articles" / "900000000001" / "2000001.json"
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    image = detail["images"][0]
    assert image["image_id"] == f"img_{image_sha[:12]}"
    assert image["has_workflow"] is True
    assert image["parse_status"] == "ok"
    assert image["width"] == 80 and image["height"] == 48
    roles = {entry["role"]: entry["text"] for entry in image["prompt_entries"]}
    assert roles["positive"] == "legacy positive prompt"
    assert roles["negative"] == "legacy negative prompt"
    assert image["lora_usages"][0]["model_key"] == f"lora_sha256_{model_sha}"
    assert image["lora_usages"][0]["strength_model"] == 0.8
    assert image["base_models"][0]["name"] == "legacy-checkpoint.safetensors"
    assert image["derivatives"]["thumbnail"]["path"].startswith("media/thumb/")
    assert (paths.media_dir / image["derivatives"]["thumbnail"]["path"][len("media/") :]).exists()
    assert (paths.media_dir / image["derivatives"]["preview"]["path"][len("media/") :]).exists()

    models = json.loads((paths.output_dir / "models.index.json").read_text(encoding="utf-8"))
    assert len(models["models"]) == 1
    model = models["models"][0]
    assert model["model_key"] == f"lora_sha256_{model_sha}"
    assert model["marker"] == "legacy-style"
    assert model["sha256"] == model_sha
    assert model["local_status"] == "present"
    assert len(model["usages"]) == 1
    assert model["usages"][0]["article_id"] == "2000001"

    authors = json.loads((paths.output_dir / "authors.json").read_text(encoding="utf-8"))
    assert authors["authors"][0]["uid"] == "900000000001"
    assert authors["authors"][0]["name"] == "Synthetic Author"

    validation = validate_site(paths.output_dir, paths.media_dir)
    assert validation.ok, validation.errors

    exported_text = "\n".join(
        p.read_text(encoding="utf-8") for p in paths.output_dir.rglob("*.json")
    )
    assert str(tmp_path).replace("\\", "/") not in exported_text.replace("\\", "/")
    assert "local_path" not in exported_text

    second = migrate_legacy(source_dir=source, site_dir=site, paths=paths, site_config=cfg)
    assert second.exit_code == 0
    assert second.report["articles_imported"] == 0
    assert second.report["articles_unchanged"] == 1
    assert second.report["models_total"] == 1
    assert second.changed_files == []


def test_migrate_sqlite_joins_image_and_lora_tables(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site)
    paths = resolve_paths(cfg)
    source = tmp_path / "legacy-db"
    source.mkdir()
    conn = sqlite3.connect(source / "legacy.sqlite")
    try:
        conn.executescript(
            """
            CREATE TABLE articles (
                id TEXT PRIMARY KEY,
                author_uid TEXT,
                author_name TEXT,
                title TEXT,
                publish_time INTEGER
            );
            CREATE TABLE article_images (
                article_id TEXT,
                url TEXT,
                positive TEXT,
                negative TEXT
            );
            CREATE TABLE loras (
                article_id TEXT,
                name TEXT,
                strength REAL
            );
            CREATE TABLE models (
                name TEXT,
                local_status TEXT,
                civitai_status TEXT
            );
            INSERT INTO articles VALUES ('3000001', '900000000002', 'DB Author', 'SQLite Column', 946656000);
            INSERT INTO article_images VALUES ('3000001', 'https://example.invalid/db.png', 'db positive', 'db negative');
            INSERT INTO loras VALUES ('3000001', 'db-style.safetensors', 0.7);
            INSERT INTO models VALUES ('db-style', 'missing', 'not_checked');
            """
        )
        conn.commit()
    finally:
        conn.close()

    outcome = migrate_legacy(source_dir=source, site_dir=site, paths=paths, site_config=cfg)
    assert outcome.exit_code == 0, outcome.report
    assert outcome.report["articles_imported"] == 1
    detail = json.loads(
        (paths.output_dir / "articles" / "900000000002" / "3000001.json").read_text(
            encoding="utf-8"
        )
    )
    image = detail["images"][0]
    assert image["has_workflow"] is True
    assert {e["role"]: e["text"] for e in image["prompt_entries"]} == {
        "positive": "db positive",
        "negative": "db negative",
    }
    usage = image["lora_usages"][0]
    assert usage["model_key"] == "lora_name_db-style"
    assert usage["strength_model"] == 0.7
    assert usage["strength_clip"] == 0.7
    models = json.loads((paths.output_dir / "models.index.json").read_text(encoding="utf-8"))
    assert models["models"][0]["model_key"] == "lora_name_db-style"
    assert models["models"][0]["marker"] == "db-style"
    assert models["models"][0]["local_status"] == "missing"
    assert validate_site(paths.output_dir, paths.media_dir).ok


def test_migrate_dry_run_does_not_write_outputs(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site)
    paths = resolve_paths(cfg)
    source = tmp_path / "legacy"
    source.mkdir()
    payload = {
        "articles": [
            {
                "article_id": "4000001",
                "author_uid": "900000000001",
                "title": "Dry Run Column",
                "images": [
                    {
                        "original_url": "https://example.invalid/x.png",
                        "parse_status": "ok",
                        "prompt_entries": [{"role": "positive", "text": "dry prompt"}],
                        "lora_usages": [{"name": "dry-style", "weight": 0.5}],
                    }
                ],
            }
        ]
    }
    (source / "data.json").write_text(json.dumps(payload), encoding="utf-8")
    outcome = migrate_legacy(
        source_dir=source, site_dir=site, paths=paths, site_config=cfg, dry_run=True
    )
    assert outcome.exit_code == 0, outcome.report
    assert outcome.report["status"] == "dry-run"
    assert outcome.report["articles_imported"] == 1
    assert not paths.output_dir.exists()
    assert not paths.media_dir.exists()
    assert not paths.state_dir.exists()


def test_migrate_excludes_articles_without_any_workflow_and_drops_stale(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site)
    paths = resolve_paths(cfg)
    source = tmp_path / "legacy"
    source.mkdir()

    def write(article_id: str, with_workflow: bool) -> None:
        image: dict[str, object] = {"original_url": f"https://example.invalid/{article_id}.png"}
        if with_workflow:
            image["parse_status"] = "ok"
            image["prompt_entries"] = [{"role": "positive", "text": "kept prompt"}]
        payload = {
            "articles": [
                {
                    "article_id": article_id,
                    "author_uid": "900000000001",
                    "title": f"Column {article_id}",
                    "images": [image],
                }
            ]
        }
        (source / "data.json").write_text(json.dumps(payload), encoding="utf-8")

    write("5000001", True)
    first = migrate_legacy(source_dir=source, site_dir=site, paths=paths, site_config=cfg)
    assert first.exit_code == 0
    assert (paths.output_dir / "articles" / "900000000001" / "5000001.json").exists()

    write("5000001", False)
    second = migrate_legacy(source_dir=source, site_dir=site, paths=paths, site_config=cfg)
    assert second.exit_code == 0
    assert second.report["articles_excluded_without_workflow"] == 1
    assert not (paths.output_dir / "articles" / "900000000001" / "5000001.json").exists()
    index = json.loads((paths.output_dir / "articles.index.json").read_text(encoding="utf-8"))
    assert index["articles"] == []
