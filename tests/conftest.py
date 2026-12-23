from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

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


def write_site_config(
    site_dir: Path,
    *,
    uids: list[str] | None = None,
    lora_dirs: list[Path] | None = None,
    forbidden: list[str] | None = None,
    extra_models: dict[str, Any] | None = None,
    max_images_per_article: int | None = None,
):
    site_dir.mkdir(parents=True, exist_ok=True)
    cfg: dict[str, Any] = {
        "schema_version": "2.1.0",
        "sources": {
            "bilibili": {
                "uids": uids if uids is not None else ["900000000001"],
                "request_interval_ms": 0,
                "max_retries": 0,
                **(
                    {"max_images_per_article": max_images_per_article}
                    if max_images_per_article is not None
                    else {}
                ),
            }
        },
        "paths": {
            "output_dir": "./data",
            "media_dir": "./public/media",
            "cache_dir": "./.cache",
            "originals_dir": "./.originals",
            "logs_dir": "./logs",
        },
        "models": {
            "comfyui_root": None,
            "lora_dirs": [str(p) for p in (lora_dirs or [])],
            "name_overrides": {},
        },
        "media": {"image_max_width": 64, "webp_quality": 80},
        "site": {
            "default_locale": "zh-CN",
            "locales": ["zh-CN", "en"],
            "base": "/",
            "title": "Synthetic Atlas",
            "description": "Synthetic test site",
        },
        "privacy": {"forbidden_strings": forbidden or []},
    }
    if extra_models:
        cfg["models"].update(extra_models)
    import yaml

    (site_dir / "atlas.yaml").write_text(
        yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    from comfyui_column_atlas.config.loader import load_config

    return load_config(site_dir / "atlas.yaml", env=FAKE_ENV).config


def make_archive(
    tmp_path: Path,
    *,
    uid: str = "900000000001",
    author_name: str = "Synthetic Author",
    articles: list[dict[str, Any]],
) -> Path:
    """Build a minimal local archive (清单.json + folders) for collector tests."""
    root = tmp_path / "archive"
    root.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "up": {"mid": uid, "name": author_name},
        "articles": [],
        "images": [],
    }
    for index, art in enumerate(articles, start=1):
        cvid = art["cvid"]
        folder = f"{index:02d}_{art['title'].replace(' ', '_')}"
        (root / folder).mkdir(parents=True, exist_ok=True)
        manifest["articles"].append(
            {
                "seq": index,
                "cvid": cvid,
                "title": art["title"],
                "folder": folder,
                "publish_time": art.get("publish_time", "2000-01-01 00:00:00"),
                "url": f"https://www.bilibili.com/read/cv{cvid}",
            }
        )
        for img_index, (filename, data) in enumerate(art.get("images", []), start=1):
            (root / folder / filename).write_bytes(data)
            manifest["images"].append(
                {
                    "seq": index,
                    "cvid": cvid,
                    "folder": folder,
                    "kind": "正文图",
                    "index": img_index,
                    "filename": filename,
                    "url": art.get("image_urls", [])[img_index - 1]
                    if art.get("image_urls")
                    else f"https://example.invalid/{cvid}/{img_index}.png",
                    "width": art.get("widths", [None] * len(art.get("images", [])))[img_index - 1],
                    "height": art.get("heights", [None] * len(art.get("images", [])))[
                        img_index - 1
                    ],
                    "download_ok": True,
                }
            )
    (root / "清单.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return root
