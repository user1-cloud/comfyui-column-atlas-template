from __future__ import annotations

import json
import os
from pathlib import Path

import yaml
from conftest import (
    FAKE_ENV,
    make_archive,
    make_comfy_prompt,
    make_png,
    write_site_config,
)
from typer.testing import CliRunner

from comfyui_column_atlas import SCHEMA_VERSION, __version__
from comfyui_column_atlas.cli import app

runner = CliRunner()
TEMPLATE_ROOT = Path(__file__).resolve().parents[2]


def _invoke(args: list[str], env: dict[str, str] | None = None):
    merged = dict(os.environ)
    merged.update(FAKE_ENV)
    merged.update(env or {})
    return runner.invoke(app, args, env=merged)


def _make_site(tmp_path: Path) -> tuple[Path, Path]:
    site = tmp_path / "site"
    loras = tmp_path / "loras"
    loras.mkdir(exist_ok=True)
    write_site_config(site, lora_dirs=[loras])
    img = make_png(
        tmp_path / "img.png",
        width=64,
        height=48,
        prompt=make_comfy_prompt(positive="cli prompt", loras=[("style.safetensors", 1.0, 1.0)]),
    )
    archive = make_archive(
        tmp_path,
        articles=[
            {
                "cvid": "1000001",
                "title": "CLI Column",
                "images": [("正文_01.png", img)],
                "image_urls": ["https://example.invalid/a.png"],
                "widths": [64],
                "heights": [48],
            }
        ],
    )
    return site, archive


def test_version_command_outputs_json():
    result = _invoke(["version"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "template_version": __version__,
        "schema_version": SCHEMA_VERSION,
    }


def test_init_site_creates_repo_skeleton_and_substitutes_placeholders(tmp_path: Path):
    dest = tmp_path / "new-site"
    result = _invoke(
        [
            "init-site",
            str(dest),
            "--title",
            "Synthetic Atlas Site",
            "--comfyui-root",
            str(tmp_path / "comfy"),
            "--template-repo",
            "synthetic-owner/comfyui-column-atlas-template",
            "--ref",
            "v2.0.0",
            "--template-dir",
            str(TEMPLATE_ROOT),
        ]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    files = set(payload["files"])
    for expected in (
        "atlas.yaml",
        "atlas.local.yaml",
        "site.config.yaml",
        "template.lock.json",
        "README.md",
        "ATTRIBUTION.md",
        ".gitignore",
        "sync.ps1",
        "content/zh-CN/about.md",
        "content/en/about.md",
        ".github/workflows/validate.yml",
        ".github/workflows/deploy-pages.yml",
    ):
        assert expected in files, expected
    atlas = yaml.safe_load((dest / "atlas.yaml").read_text(encoding="utf-8"))
    assert atlas["schema_version"] == "2.1.0"
    assert "bilibili" in atlas["sources"]
    local_cfg = yaml.safe_load((dest / "atlas.local.yaml").read_text(encoding="utf-8"))
    assert local_cfg["models"]["comfyui_root"] == str((tmp_path / "comfy").resolve())
    site_cfg = yaml.safe_load((dest / "site.config.yaml").read_text(encoding="utf-8"))
    assert site_cfg["site"]["title"] == "Synthetic Atlas Site"
    lock = json.loads((dest / "template.lock.json").read_text(encoding="utf-8"))
    assert lock["repository"] == "synthetic-owner/comfyui-column-atlas-template"
    assert lock["ref"] == "v2.0.0"
    readme = (dest / "README.md").read_text(encoding="utf-8")
    assert "{{" not in readme and "Synthetic Atlas Site" in readme


def test_init_site_without_comfyui_skips_local_config(tmp_path: Path):
    dest = tmp_path / "empty-site"
    result = _invoke(["init-site", str(dest), "--template-dir", str(TEMPLATE_ROOT)])
    assert result.exit_code == 0, result.output
    assert not (dest / "atlas.local.yaml").exists()
    again = _invoke(["init-site", str(dest), "--template-dir", str(TEMPLATE_ROOT)])
    assert again.exit_code == 2
    assert "not empty" in again.output


def test_export_schemas_writes_all_v2_files(tmp_path: Path):
    out = tmp_path / "schemas"
    result = _invoke(["export-schemas", "--out", str(out)])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    expected = {
        "manifest.schema.json",
        "authors.schema.json",
        "article-index.schema.json",
        "article-detail.schema.json",
        "models-index.schema.json",
        "search.schema.json",
        "build-info.schema.json",
    }
    assert set(payload["files"]) == expected
    detail_schema = json.loads((out / "article-detail.schema.json").read_text(encoding="utf-8"))
    assert "parse_status" not in json.dumps(detail_schema)
    assert "has_workflow" not in json.dumps(detail_schema)


def test_privacy_scan_cli_reports_findings_and_respects_config(tmp_path: Path):
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "data.json").write_text('{"url": "https://example.invalid/ok"}', encoding="utf-8")
    ok = _invoke(["privacy-scan", "--root", str(clean)])
    assert ok.exit_code == 0, ok.output
    assert json.loads(ok.stdout)["ok"] is True

    (clean / "bad.md").write_text("contact synthetic-owner-contact for access", encoding="utf-8")
    failed = _invoke(
        ["privacy-scan", "--root", str(clean), "--forbidden", "synthetic-owner-contact"]
    )
    assert failed.exit_code == 1
    assert any(f["rule"] == "PRIVATE_STRING" for f in json.loads(failed.stdout)["findings"])


def test_collect_parse_publish_validate_cli_flow(tmp_path: Path):
    site, archive = _make_site(tmp_path)
    config = str(site / "atlas.yaml")

    missing = _invoke(["validate", "--config", config])
    assert missing.exit_code == 1

    collected = _invoke(["collect", "--config", config, "--archive-root", str(archive)])
    assert collected.exit_code == 0, collected.output
    collected_payload = json.loads(collected.stdout)
    assert collected_payload["added"] == ["900000000001/1000001"]

    parsed = _invoke(["parse", "column", "900000000001/1000001", "--config", config])
    assert parsed.exit_code == 0, parsed.output
    parsed_payload = json.loads(parsed.stdout)
    assert parsed_payload["images"][0]["status"] == "ok"
    assert parsed_payload["images"][0]["lora_count"] == 1

    published = _invoke(["publish", "--config", config])
    assert published.exit_code == 0, published.output
    assert json.loads(published.stdout)["articles"] == 1

    ok = _invoke(["validate", "--config", config])
    assert ok.exit_code == 0, ok.output
    assert json.loads(ok.stdout)["ok"] is True

    dry = _invoke(["publish", "--config", config, "--dry-run"])
    assert dry.exit_code == 0, dry.output
    assert '"dry_run"' in dry.stdout


def test_parse_image_standalone_works_without_config(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    img = tmp_path / "standalone.png"
    make_png(
        img,
        width=32,
        height=24,
        prompt=make_comfy_prompt(positive="standalone prompt"),
    )
    result = _invoke(["parse", "image", str(img)])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    image = payload["images"][0]
    assert image["status"] == "ok"
    assert image["prompt_entries"][0]["text"] == "standalone prompt"
    # Decoupled: no site database created.
    assert not (tmp_path / "data").exists()


def test_parse_column_rejects_wrong_image_count(tmp_path: Path):
    site, archive = _make_site(tmp_path)
    config = str(site / "atlas.yaml")
    _invoke(["collect", "--config", config, "--archive-root", str(archive)])
    result = _invoke(
        [
            "parse",
            "column",
            "900000000001/1000001",
            "--image",
            str(tmp_path / "img.png"),
            "--image",
            str(tmp_path / "img.png"),
            "--config",
            config,
        ]
    )
    assert result.exit_code == 2
    assert "has 1 image(s) but 2 image file(s)" in result.output


def test_parse_column_reports_missing_column(tmp_path: Path):
    site, _ = _make_site(tmp_path)
    result = _invoke(
        ["parse", "column", "900000000001/9999999", "--config", str(site / "atlas.yaml")]
    )
    assert result.exit_code == 2
    assert "column not found" in result.output
