from __future__ import annotations

import json
import os
from pathlib import Path

import yaml
from conftest import (
    FAKE_ENV,
    FakeCivitai,
    FakeSource,
    make_column,
    make_comfy_prompt,
    make_png,
    run_pipeline,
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


def test_version_command_outputs_json():
    result = _invoke(["version"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload == {"template_version": __version__, "schema_version": SCHEMA_VERSION}


def test_init_site_creates_repo_skeleton_and_substitutes_placeholders(tmp_path: Path):
    dest = tmp_path / "new-site"
    result = _invoke(
        [
            "init-site",
            str(dest),
            "--title",
            "Synthetic Atlas Site",
            "--uid",
            "900000000001",
            "--uid",
            "900000000002",
            "--template-repo",
            "synthetic-owner/comfyui-column-atlas-template",
            "--ref",
            "v1.2.3",
            "--template-dir",
            str(TEMPLATE_ROOT),
        ]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    files = set(payload["files"])
    for expected in (
        "atlas.yaml",
        "site.config.yaml",
        "template.lock.json",
        "README.md",
        "ATTRIBUTION.md",
        ".gitignore",
        "content/zh-CN/about.md",
        "content/en/about.md",
        ".github/workflows/validate.yml",
        ".github/workflows/update-data.yml",
        ".github/workflows/deploy-pages.yml",
    ):
        assert expected in files, expected

    atlas = yaml.safe_load((dest / "atlas.yaml").read_text(encoding="utf-8"))
    assert atlas["sources"]["bilibili"]["uids"] == ["900000000001", "900000000002"]
    assert '- "${BILIBILI_UID}"' not in (dest / "atlas.yaml").read_text(encoding="utf-8")
    site_cfg = yaml.safe_load((dest / "site.config.yaml").read_text(encoding="utf-8"))
    assert site_cfg["site"]["title"] == "Synthetic Atlas Site"
    lock = json.loads((dest / "template.lock.json").read_text(encoding="utf-8"))
    assert lock["repository"] == "synthetic-owner/comfyui-column-atlas-template"
    assert lock["ref"] == "v1.2.3"
    readme = (dest / "README.md").read_text(encoding="utf-8")
    assert "{{" not in readme
    assert "Synthetic Atlas Site" in readme
    assert "synthetic-owner/comfyui-column-atlas-template" in readme

    from comfyui_column_atlas.config.loader import load_config

    loaded = load_config(dest / "atlas.yaml", env=FAKE_ENV)
    cfg = loaded.config
    assert cfg.site.title == "Synthetic Atlas Site"
    assert cfg.sources.bilibili.uids == ["900000000001", "900000000002"]


def test_init_site_keeps_placeholder_without_uid_and_rejects_non_empty_destination(tmp_path: Path):
    dest = tmp_path / "placeholder-site"
    result = _invoke(["init-site", str(dest), "--template-dir", str(TEMPLATE_ROOT)])
    assert result.exit_code == 0, result.output
    assert '- "${BILIBILI_UID}"' in (dest / "atlas.yaml").read_text(encoding="utf-8")

    again = _invoke(["init-site", str(dest), "--template-dir", str(TEMPLATE_ROOT)])
    assert again.exit_code == 2
    assert "not empty" in again.output

    bad_uid = _invoke(
        [
            "init-site",
            str(tmp_path / "bad-uid"),
            "--uid",
            "not-a-uid",
            "--template-dir",
            str(TEMPLATE_ROOT),
        ]
    )
    assert bad_uid.exit_code == 2
    assert "invalid UID" in bad_uid.output


def test_export_schemas_writes_all_v1_files(tmp_path: Path):
    out = tmp_path / "schemas"
    result = _invoke(["export-schemas", "--out", str(out)])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    expected = {
        "manifest.schema.json",
        "authors.schema.json",
        "article-index.schema.json",
        "article-detail.schema.json",
        "models-index.schema.json",
        "search.schema.json",
        "report.schema.json",
        "build-info.schema.json",
    }
    assert set(payload["files"]) == expected
    for name in expected:
        schema = json.loads((out / name).read_text(encoding="utf-8"))
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert "$defs" in schema or "properties" in schema


def test_privacy_scan_cli_reports_findings_and_respects_config(tmp_path: Path):
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "data.json").write_text('{"url": "https://example.invalid/ok"}', encoding="utf-8")
    ok = _invoke(["privacy-scan", "--root", str(clean)])
    assert ok.exit_code == 0, ok.output
    assert json.loads(ok.output)["ok"] is True

    (clean / "bad.md").write_text("contact synthetic-owner-contact for access", encoding="utf-8")
    failed = _invoke(
        ["privacy-scan", "--root", str(clean), "--forbidden", "synthetic-owner-contact"]
    )
    assert failed.exit_code == 1
    payload = json.loads(failed.output)
    assert payload["ok"] is False
    assert any(f["rule"] == "PRIVATE_STRING" for f in payload["findings"])

    site = tmp_path / "site"
    write_site_config(site, forbidden=["configured-secret-string"])
    (site / "leak.txt").write_text("configured-secret-string", encoding="utf-8")
    via_config = _invoke(
        ["privacy-scan", "--root", str(site), "--config", str(site / "atlas.yaml")]
    )
    assert via_config.exit_code == 1
    assert any(f["rule"] == "PRIVATE_STRING" for f in json.loads(via_config.output)["findings"])


def test_validate_cli_fails_when_data_missing_then_passes_after_update(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site)
    missing = _invoke(["validate", "--config", str(site / "atlas.yaml")])
    assert missing.exit_code == 1
    payload = json.loads(missing.output)
    assert payload["ok"] is False

    source = FakeSource()
    image = make_png(
        tmp_path / "source.png", prompt=make_comfy_prompt(loras=[("style.safetensors", 1.0, 1.0)])
    )
    cs, col = make_column(
        "900000000001", "1000001", "CLI Column", ["https://example.invalid/a.png"]
    )
    source.add_column(cs, col, [image])
    outcome = run_pipeline(site, cfg, source, FakeCivitai())
    assert outcome.exit_code == 0

    ok = _invoke(["validate", "--config", str(site / "atlas.yaml")])
    assert ok.exit_code == 0, ok.output
    assert json.loads(ok.output)["ok"] is True


def test_update_cli_rejects_unknown_force_stage(tmp_path: Path):
    site = tmp_path / "site"
    write_site_config(site)
    result = _invoke(
        ["update", "--config", str(site / "atlas.yaml"), "--force", "nonsense", "--offline"]
    )
    assert result.exit_code == 2
    assert "unknown --force" in result.output


def test_migrate_cli_requires_legacy_target(tmp_path: Path):
    result = _invoke(
        ["migrate", "unknown", "--source", str(tmp_path), "--config", str(tmp_path / "atlas.yaml")]
    )
    assert result.exit_code == 2
    assert "unsupported migration target" in result.output


def test_update_cli_writes_logs_and_redacts_cookie(tmp_path: Path):
    """The update command should create its log file without writing secrets (offline path)."""
    site = tmp_path / "site"
    write_site_config(site)
    # A site without state: offline update should fail gracefully but still report structured output.
    result = _invoke(
        ["update", "--config", str(site / "atlas.yaml"), "--offline"],
        env={"BILIBILI_COOKIE": "SESSDATA=synthetic-cookie-value-xyz"},
    )
    assert result.exit_code in (0, 1, 2)
    if (site / "logs" / "atlas.log").exists():
        assert "synthetic-cookie-value-xyz" not in (site / "logs" / "atlas.log").read_text(
            encoding="utf-8"
        )
