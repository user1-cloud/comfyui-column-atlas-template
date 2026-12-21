from __future__ import annotations

from pathlib import Path

from conftest import make_comfy_prompt, make_png, write_site_config

from comfyui_column_atlas.config.paths import resolve_paths
from comfyui_column_atlas.models.hashing import sha256_bytes
from comfyui_column_atlas.parser import (
    ModelResolver,
    name_model_key,
    parse_image_bytes,
    parse_standalone,
    sha_model_key,
)


def test_parse_image_extracts_prompts_loras_and_base_models(tmp_path: Path):
    loras = tmp_path / "loras"
    loras.mkdir()
    (loras / "alpha-lora.safetensors").write_bytes(b"alpha-bytes")
    site = tmp_path / "site"
    cfg = write_site_config(site, lora_dirs=[loras])
    paths = resolve_paths(cfg)

    png = tmp_path / "img.png"
    make_png(
        png,
        width=120,
        height=80,
        prompt=make_comfy_prompt(
            positive="alpha positive prompt",
            negative="alpha negative prompt",
            loras=[("alpha-lora.safetensors", 0.8, 0.8), ("beta-lora.safetensors", 0.5, 0.3)],
            disabled_lora="disabled-lora.safetensors",
        ),
    )
    resolver = ModelResolver(config=cfg, paths=paths)
    results = parse_standalone([png], resolver=resolver)
    resolver.save()

    assert len(results) == 1
    item = results[0]
    assert item["status"] == "ok"
    assert (item["width"], item["height"]) == (120, 80)
    assert {p["role"] for p in item["prompt_entries"]} == {"positive", "negative"}
    usages = item["lora_usages"]
    assert [u["marker"] for u in usages] == ["alpha-lora", "beta-lora"]
    assert usages[0]["model_key"] == sha_model_key(sha256_bytes(b"alpha-bytes"))
    assert usages[0]["filename"] == "alpha-lora.safetensors"
    assert usages[0]["sha256"] == sha256_bytes(b"alpha-bytes")
    assert (usages[0]["strength_model"], usages[0]["strength_clip"]) == (0.8, 0.8)
    assert (usages[1]["strength_model"], usages[1]["strength_clip"]) == (0.5, 0.3)
    assert usages[1]["model_key"] == name_model_key("beta-lora")
    assert usages[1]["filename"] is None and usages[1]["sha256"] is None
    assert {b["kind"] for b in item["base_models"]} == {"checkpoint", "vae", "text_encoder"}


def test_plain_corrupt_and_malformed_images_keep_empty_parse_data(tmp_path: Path):
    plain = tmp_path / "plain.png"
    make_png(plain)
    parsed = parse_image_bytes(plain.read_bytes())
    assert parsed.status == "no_workflow"
    assert parsed.prompt_entries == [] and parsed.lora_usages == [] and parsed.base_models == []

    corrupt = parse_image_bytes(b"not an image at all")
    assert corrupt.status == "corrupt"
    assert corrupt.prompt_entries == [] and corrupt.lora_usages == []

    malformed = tmp_path / "bad.png"
    make_png(malformed, prompt="{not valid json")
    parsed_bad = parse_image_bytes(malformed.read_bytes())
    assert parsed_bad.status == "malformed_json"
    assert parsed_bad.prompt_entries == []
    assert "MALFORMED_PROMPT_JSON" in parsed_bad.warnings


def test_model_resolver_uses_cached_identity_without_local_scan(tmp_path: Path):
    loras = tmp_path / "loras"
    loras.mkdir()
    (loras / "alpha-lora.safetensors").write_bytes(b"alpha-bytes")
    site = tmp_path / "site"
    cfg = write_site_config(site, lora_dirs=[loras])
    paths = resolve_paths(cfg)
    resolver = ModelResolver(config=cfg, paths=paths)
    raw = [
        {
            "marker": "alpha-lora",
            "normalized_marker": "alpha-lora",
            "strength_model": 1.0,
            "strength_clip": 1.0,
            "source_node_id": "20",
            "stack_order": 0,
        }
    ]
    first = resolver.resolve_usages(raw)
    resolver.save()
    assert first[0].model_key == sha_model_key(sha256_bytes(b"alpha-bytes"))

    # Without configured LoRA dirs the previously cached identity is reused.
    cfg2 = write_site_config(site)
    resolver2 = ModelResolver(config=cfg2, paths=paths)
    second = resolver2.resolve_usages(raw)
    assert second[0].model_key == first[0].model_key
    assert second[0].filename == "alpha-lora.safetensors"
    assert second[0].sha256 == sha256_bytes(b"alpha-bytes")
