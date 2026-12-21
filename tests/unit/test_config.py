from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from comfyui_column_atlas.config import load_config, resolve_lora_dirs, resolve_paths


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def test_single_and_multi_uids_and_dedupe(tmp_path: Path):
    cfg_path = tmp_path / "atlas.yaml"
    _write(
        cfg_path,
        {"sources": {"bilibili": {"uids": ["900000000001", 900000000002, "900000000001"]}}},
    )
    loaded = load_config(cfg_path, env={})
    assert loaded.config.sources.bilibili.uids == ["900000000001", "900000000002"]


def test_invalid_uid_rejected(tmp_path: Path):
    cfg_path = tmp_path / "atlas.yaml"
    _write(cfg_path, {"sources": {"bilibili": {"uids": ["not-a-uid"]}}})
    with pytest.raises(ValueError):
        load_config(cfg_path, env={})


def test_env_placeholder_and_warning(tmp_path: Path):
    cfg_path = tmp_path / "atlas.yaml"
    _write(cfg_path, {"sources": {"bilibili": {"uids": ["${BILIBILI_UID}"]}}})
    with_env = load_config(cfg_path, env={"BILIBILI_UID": "900000000003"})
    assert with_env.config.sources.bilibili.uids == ["900000000003"]
    assert not with_env.warnings
    without_env = load_config(cfg_path, env={})
    assert without_env.config.sources.bilibili.uids == []
    assert any("BILIBILI_UID" in w for w in without_env.warnings)


def test_priority_cli_env_local_public(tmp_path: Path, monkeypatch):
    site = tmp_path / "site"
    _write(site / "atlas.yaml", {"sources": {"bilibili": {"uids": ["100"]}}})
    _write(site / "atlas.local.yaml", {"sources": {"bilibili": {"uids": ["200"]}}})
    # env overrides local config
    loaded = load_config(site / "atlas.yaml", env={"ATLAS_UIDS": "300,301"})
    assert loaded.config.sources.bilibili.uids == ["300", "301"]
    # CLI overrides env
    loaded2 = load_config(
        site / "atlas.yaml",
        env={"ATLAS_UIDS": "300,301"},
        overrides={"sources": {"bilibili": {"uids": ["400"]}}},
    )
    assert loaded2.config.sources.bilibili.uids == ["400"]
    # explicit local config file
    other_local = tmp_path / "private.yaml"
    _write(other_local, {"sources": {"bilibili": {"uids": ["500"]}}})
    loaded3 = load_config(site / "atlas.yaml", local_config_path=other_local, env={})
    assert loaded3.config.sources.bilibili.uids == ["500"]


def test_relative_paths_resolved_against_config_dir(tmp_path: Path):
    site = tmp_path / "some" / "site"
    _write(site / "atlas.yaml", {"paths": {"output_dir": "./out", "media_dir": "./pub/media"}})
    other_cwd = tmp_path / "elsewhere"
    other_cwd.mkdir()
    loaded = load_config(site / "atlas.yaml", env={}, cwd=other_cwd)
    paths = resolve_paths(loaded.config)
    assert paths.output_dir == (site / "out").resolve()
    assert paths.media_dir == (site / "pub" / "media").resolve()
    # default paths fill in relative to config dir
    assert paths.state_dir == (site / "state").resolve()


def test_local_source_root_resolved_and_overridden(tmp_path: Path):
    site = tmp_path / "site"
    crawl = tmp_path / "crawl"
    crawl.mkdir()
    _write(
        site / "atlas.yaml",
        {"sources": {"local": {"root": "../crawl"}}},
    )
    loaded = load_config(site / "atlas.yaml", env={})
    assert loaded.config.sources.local.root == str(crawl.resolve())

    other = tmp_path / "other-crawl"
    other.mkdir()
    loaded2 = load_config(site / "atlas.yaml", env={"ATLAS_LOCAL_ROOT": str(other)})
    assert loaded2.config.sources.local.root == str(other.resolve())


def test_cli_path_override_relative_to_cwd_and_local_models(tmp_path: Path):
    site = tmp_path / "site"
    _write(site / "atlas.yaml", {"paths": {"output_dir": "./data"}})
    cwd = tmp_path / "run"
    cwd.mkdir()
    loaded = load_config(
        site / "atlas.yaml",
        env={},
        cwd=cwd,
        overrides={"paths": {"output_dir": "./alt-data"}, "models": {"lora_dirs": ["./loras"]}},
    )
    paths = resolve_paths(loaded.config)
    assert paths.output_dir == (cwd / "alt-data").resolve()
    assert loaded.config.models.lora_dirs == [str((cwd / "loras").resolve())]


def test_local_config_placeholder_for_comfyui(tmp_path: Path):
    site = tmp_path / "site"
    _write(site / "atlas.yaml", {"models": {"comfyui_root": None}})
    _write(
        site / "atlas.local.yaml",
        {"models": {"comfyui_root": "${COMFYUI_ROOT}", "lora_dirs": ["${COMFYUI_LORA_DIR}"]}},
    )
    loaded = load_config(
        site / "atlas.yaml",
        env={"COMFYUI_ROOT": str(tmp_path / "comfy"), "COMFYUI_LORA_DIR": str(tmp_path / "loras")},
    )
    assert loaded.config.models.comfyui_root == str((tmp_path / "comfy").resolve())
    assert loaded.config.models.lora_dirs == [str((tmp_path / "loras").resolve())]
    loaded_missing = load_config(site / "atlas.yaml", env={})
    assert loaded_missing.config.models.comfyui_root is None
    assert loaded_missing.config.models.lora_dirs == []


def test_site_config_validation_and_base_normalization(tmp_path: Path):
    cfg_path = tmp_path / "atlas.yaml"
    _write(cfg_path, {"site": {"default_locale": "fr", "locales": ["zh-CN", "en"]}})
    with pytest.raises(ValueError):
        load_config(cfg_path, env={})
    _write(
        cfg_path, {"site": {"default_locale": "zh-CN", "locales": ["zh-CN", "en"], "base": "repo"}}
    )
    loaded = load_config(cfg_path, env={})
    assert loaded.config.site.base == "/repo/"


def test_unknown_config_key_rejected(tmp_path: Path):
    cfg_path = tmp_path / "atlas.yaml"
    _write(cfg_path, {"unknown_section": {"x": 1}})
    with pytest.raises(ValueError):
        load_config(cfg_path, env={})


def test_resolve_lora_dirs_variants(tmp_path: Path):
    cfg_path = tmp_path / "atlas.yaml"
    _write(cfg_path, {})
    loaded = load_config(cfg_path, env={})
    res = resolve_lora_dirs(loaded.config)
    assert res.status == "not_configured" and not res.issues

    _write(cfg_path, {"models": {"comfyui_root": str(tmp_path / "missing")}})
    loaded = load_config(cfg_path, env={})
    res = resolve_lora_dirs(loaded.config)
    assert res.status == "missing"
    assert any(i["code"] == "COMFYUI_ROOT_NOT_FOUND" for i in res.issues)

    comfy = tmp_path / "comfy"
    (comfy / "models" / "loras").mkdir(parents=True)
    _write(cfg_path, {"models": {"comfyui_root": str(comfy)}})
    loaded = load_config(cfg_path, env={})
    res = resolve_lora_dirs(loaded.config)
    assert res.status == "ok"
    assert res.dirs == [comfy / "models" / "loras"]

    _write(cfg_path, {"models": {"lora_dirs": [str(tmp_path / "nope")]}})
    loaded = load_config(cfg_path, env={})
    res = resolve_lora_dirs(loaded.config)
    assert res.status == "missing"
    assert any(i["code"] == "LORA_DIR_NOT_FOUND" for i in res.issues)
