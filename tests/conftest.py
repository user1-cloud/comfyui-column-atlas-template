from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from comfyui_column_atlas.config.models import AppConfig  # noqa: E402
from comfyui_column_atlas.config.paths import resolve_paths  # noqa: E402
from comfyui_column_atlas.models.civitai import CivitaiResult  # noqa: E402
from comfyui_column_atlas.pipeline.update import AtlasPipeline, UpdateOptions  # noqa: E402
from comfyui_column_atlas.sources.base import (  # noqa: E402
    ColumnSummary,
    ListResult,
    SourceColumn,
    SourceError,
    SourceImage,
)

FAKE_ENV = {
    "USERNAME": "synthetic-user",
    "USERPROFILE": "C:\\Users\\synthetic-user",
    "HOME": "/home/synthetic-user",
    "COMPUTERNAME": "SYNTHETIC-PC",
}


def make_comfy_prompt(
    *,
    positive: str = "synthetic positive prompt",
    negative: str = "synthetic negative prompt",
    loras: list[tuple[str, float, float]] | None = None,
    model_only_loras: list[tuple[str, float]] | None = None,
    checkpoint: str = "synthetic-checkpoint.safetensors",
    vae: str = "synthetic-vae.safetensors",
    clip_name: str = "synthetic-clip.safetensors",
    disabled_lora: str | None = None,
    disconnected_lora: str | None = None,
    power_loras: dict[str, Any] | None = None,
    upscaler: str | None = None,
    extra_positive_node: str | None = None,
) -> dict[str, Any]:
    nodes: dict[str, Any] = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "stable_diffusion"},
        },
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": vae}},
        "10": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": positive, "clip": ["2", 0]},
        },
        "11": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative, "clip": ["2", 0]},
        },
    }
    model_ref: list[Any] = ["1", 0]
    clip_ref: list[Any] = ["2", 0]
    node_id = 20
    for name, strength_model, strength_clip in loras or []:
        nid = str(node_id)
        nodes[nid] = {
            "class_type": "LoraLoader",
            "inputs": {
                "lora_name": name,
                "strength_model": strength_model,
                "strength_clip": strength_clip,
                "model": model_ref,
                "clip": clip_ref,
            },
        }
        model_ref = [nid, 0]
        clip_ref = [nid, 1]
        node_id += 1
    for name, strength_model in model_only_loras or []:
        nid = str(node_id)
        nodes[nid] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"lora_name": name, "strength_model": strength_model, "model": model_ref},
        }
        model_ref = [nid, 0]
        node_id += 1
    if power_loras is not None:
        nid = str(node_id)
        inputs: dict[str, Any] = {"model": model_ref, "clip": clip_ref, **power_loras}
        nodes[nid] = {"class_type": "Power Lora Loader (rgthree)", "inputs": inputs}
        model_ref = [nid, 0]
        clip_ref = [nid, 1]
        node_id += 1
    if disabled_lora:
        nodes["90"] = {
            "class_type": "LoraLoader",
            "mode": 4,
            "inputs": {
                "lora_name": disabled_lora,
                "strength_model": 1.0,
                "strength_clip": 1.0,
                "model": model_ref,
                "clip": clip_ref,
            },
        }
    if disconnected_lora:
        nodes["91"] = {
            "class_type": "LoraLoader",
            "inputs": {
                "lora_name": disconnected_lora,
                "strength_model": 1.0,
                "strength_clip": 1.0,
                "model": ["1", 0],
                "clip": ["2", 0],
            },
        }
    # text encoders use the final clip after LoRA stacking
    nodes["10"]["inputs"]["clip"] = clip_ref
    nodes["11"]["inputs"]["clip"] = clip_ref
    sampler_positive: list[Any] = ["10", 0]
    sampler_negative: list[Any] = ["11", 0]
    if extra_positive_node:
        nodes["12"] = {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": extra_positive_node, "clip": clip_ref},
        }
        nodes["13"] = {
            "class_type": "ConditioningCombine",
            "inputs": {"conditioning_1": ["10", 0], "conditioning_2": ["12", 0]},
        }
        sampler_positive = ["13", 0]
    nodes["30"] = {
        "class_type": "KSampler",
        "inputs": {
            "seed": 1,
            "steps": 20,
            "cfg": 7.0,
            "sampler_name": "euler",
            "scheduler": "normal",
            "denoise": 1.0,
            "model": model_ref,
            "positive": sampler_positive,
            "negative": sampler_negative,
            "latent_image": ["40", 0],
        },
    }
    nodes["40"] = {
        "class_type": "EmptyLatentImage",
        "inputs": {"width": 512, "height": 512, "batch_size": 1},
    }
    nodes["55"] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["30", 0], "vae": ["3", 0]},
    }
    image_ref: list[Any] = ["55", 0]
    if upscaler:
        nodes["50"] = {
            "class_type": "UpscaleModelLoader",
            "inputs": {"model_name": upscaler},
        }
        nodes["51"] = {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["50", 0], "image": image_ref},
        }
        image_ref = ["51", 0]
    nodes["60"] = {
        "class_type": "SaveImage",
        "inputs": {"images": image_ref, "filename_prefix": "synthetic"},
    }
    return nodes


def make_png(
    path: Path,
    *,
    width: int = 96,
    height: int = 64,
    color: tuple[int, int, int] = (120, 160, 200),
    prompt: dict[str, Any] | str | None = None,
    workflow: dict[str, Any] | None = None,
    extra_text: dict[str, str] | None = None,
    fmt: str = "PNG",
) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (width, height), color)
    info = PngImagePlugin.PngInfo()
    if prompt is not None:
        info.add_text("prompt", prompt if isinstance(prompt, str) else json.dumps(prompt))
    if workflow is not None:
        info.add_text("workflow", json.dumps(workflow))
    for key, value in (extra_text or {}).items():
        info.add_text(key, value)
    buf = io.BytesIO()
    if fmt == "PNG":
        img.save(buf, format="PNG", pnginfo=info)
    else:
        text_chunks = {k: v for k, v in (extra_text or {}).items()}
        if prompt is not None:
            text_chunks["prompt"] = prompt if isinstance(prompt, str) else json.dumps(prompt)
        img.save(buf, format=fmt, **({"comment": json.dumps(text_chunks)} if fmt == "JPEG" else {}))
    data = buf.getvalue()
    path.write_bytes(data)
    return data


def make_column(
    uid: str,
    article_id: str,
    title: str,
    image_urls: list[str],
    *,
    author_name: str = "Synthetic Author",
    published_at: str = "2000-01-01T00:00:00+08:00",
    updated_at: str | None = None,
    fingerprint: str | None = None,
    summary: str = "Synthetic summary",
) -> tuple[ColumnSummary, SourceColumn]:
    fp = fingerprint if fingerprint is not None else f"fp-{article_id}-{len(image_urls)}"
    cs = ColumnSummary(
        author_uid=uid,
        article_id=article_id,
        title=title,
        url=f"https://www.bilibili.com/read/cv{article_id}",
        published_at=published_at,
        updated_at=updated_at,
        summary=summary,
        cover_url=image_urls[0] if image_urls else None,
        fingerprint=fp,
        author_name=author_name,
    )
    col = SourceColumn(
        author_uid=uid,
        author_name=author_name,
        article_id=article_id,
        title=title,
        url=cs.url,
        published_at=published_at,
        updated_at=updated_at,
        cover_url=cs.cover_url,
        images=[SourceImage(url=u, ordinal=i) for i, u in enumerate(image_urls)],
        source_fingerprint=f"src-{article_id}-{len(image_urls)}",
        summary=summary,
    )
    return cs, col


class FakeSource:
    version = "bilibili-test-1"

    def __init__(self) -> None:
        self.lists: dict[str, list[ColumnSummary]] = {}
        self.columns: dict[tuple[str, str], SourceColumn] = {}
        self.images: dict[str, bytes] = {}
        self.fail_list: set[str] = set()
        self.fail_detail: set[tuple[str, str]] = set()
        self.fail_images: set[str] = set()
        self.list_calls: list[str] = []
        self.detail_calls: list[tuple[str, str]] = []
        self.image_calls: list[str] = []

    def add_column(self, cs: ColumnSummary, col: SourceColumn, images: list[bytes] | None = None):
        self.lists.setdefault(cs.author_uid, []).append(cs)
        self.columns[(cs.author_uid, cs.article_id)] = col
        if images:
            for src, data in zip(col.images, images, strict=False):
                self.images[src.url] = data

    def list_columns(self, uid: str) -> ListResult:
        self.list_calls.append(uid)
        if uid in self.fail_list:
            raise SourceError("SOURCE_FORBIDDEN", retryable=False)
        return ListResult(uid=uid, items=list(self.lists.get(uid, [])), from_cache=False)

    def fetch_column(
        self, uid: str, article_id: str, summary: ColumnSummary | None = None
    ) -> SourceColumn:
        self.detail_calls.append((uid, article_id))
        if (uid, article_id) in self.fail_detail:
            raise SourceError("SOURCE_TIMEOUT", retryable=True)
        if (uid, article_id) not in self.columns:
            raise SourceError("SOURCE_NOT_FOUND", retryable=False)
        return self.columns[(uid, article_id)]

    def fetch_image(self, url: str) -> bytes:
        self.image_calls.append(url)
        if url in self.fail_images or url not in self.images:
            raise SourceError("IMAGE_HTTP_ERROR", retryable=True)
        return self.images[url]


class FakeCivitai:
    def __init__(self, results: dict[str, CivitaiResult] | None = None) -> None:
        self.results = results or {}
        self.calls: list[str] = []

    def query_by_hash(self, sha256: str) -> CivitaiResult:
        self.calls.append(sha256)
        result = self.results.get(sha256)
        if result is None:
            return CivitaiResult("unmatched", error_code="CIVITAI_NOT_FOUND", retryable=False)
        return result


@pytest.fixture
def fake_env() -> dict[str, str]:
    return dict(FAKE_ENV)


def write_site_config(
    site_dir: Path,
    *,
    uids: list[str] | None = None,
    lora_dirs: list[Path] | None = None,
    civitai_base_url: str = "https://civitai.invalid",
    forbidden: list[str] | None = None,
    extra_models: dict[str, Any] | None = None,
) -> AppConfig:
    site_dir.mkdir(parents=True, exist_ok=True)
    cfg: dict[str, Any] = {
        "schema_version": "1.0.0",
        "sources": {
            "bilibili": {
                "uids": uids if uids is not None else ["900000000001"],
                "request_interval_ms": 0,
                "max_retries": 0,
            }
        },
        "paths": {
            "output_dir": "./data",
            "media_dir": "./public/media",
            "state_dir": "./state",
            "cache_dir": "./.cache",
            "originals_dir": "./.originals",
            "logs_dir": "./logs",
        },
        "models": {
            "comfyui_root": None,
            "lora_dirs": [str(p) for p in (lora_dirs or [])],
            "civitai_base_url": civitai_base_url,
            "name_overrides": {},
        },
        "media": {"thumbnail_max_width": 32, "preview_max_width": 64, "webp_quality": 80},
        "site": {
            "default_locale": "zh-CN",
            "locales": ["zh-CN", "en"],
            "base": "/",
            "title": "Synthetic Atlas",
            "description": "Synthetic test site",
        },
        "privacy": {"forbidden_strings": forbidden or []},
        "update": {"strict_mode": False, "civitai_query_enabled": True},
    }
    if extra_models:
        cfg["models"].update(extra_models)
    import yaml

    (site_dir / "atlas.yaml").write_text(
        yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    from comfyui_column_atlas.config.loader import load_config

    return load_config(site_dir / "atlas.yaml", env=FAKE_ENV).config


@pytest.fixture
def site_builder(tmp_path: Path):
    def _build(
        *,
        uids: list[str] | None = None,
        lora_dirs: list[Path] | None = None,
        forbidden: list[str] | None = None,
    ) -> tuple[Path, AppConfig, FakeSource, FakeCivitai]:
        site = tmp_path / "site"
        cfg = write_site_config(site, uids=uids, lora_dirs=lora_dirs, forbidden=forbidden)
        return site, cfg, FakeSource(), FakeCivitai()

    return _build


def run_pipeline(
    site: Path,
    cfg: AppConfig,
    source: FakeSource,
    civitai: FakeCivitai | None = None,
    *,
    offline: bool = False,
    skip_fetch: bool = False,
    dry_run: bool = False,
    force: set[str] | None = None,
):
    paths = resolve_paths(cfg)
    pipe = AtlasPipeline(
        config=cfg,
        paths=paths,
        site_dir=site,
        source=source,
        civitai_client=civitai,  # type: ignore[arg-type]
        env=FAKE_ENV,
    )
    return pipe.run_update(
        UpdateOptions(offline=offline, skip_fetch=skip_fetch, dry_run=dry_run, force=force or set())
    )
