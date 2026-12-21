#!/usr/bin/env python3
"""Generate a synthetic ComfyUI Column Atlas site (no network, fictional data).

Examples:
    python scripts/build_fixture_site.py --out .fixture-site --build
    python scripts/build_fixture_site.py --into ../my-site --build

The fixture uses fictional UIDs (9000000000xx), authors and *.invalid domains only.
It is intended for Playwright smoke tests, CI artifacts and local demos.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml
from PIL import Image, PngImagePlugin

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from comfyui_column_atlas.collector import CollectedImage, upsert_column  # noqa: E402
from comfyui_column_atlas.config.loader import load_config  # noqa: E402
from comfyui_column_atlas.config.paths import resolve_paths  # noqa: E402
from comfyui_column_atlas.parser import fill_column  # noqa: E402
from comfyui_column_atlas.site.publish import PublishOptions, publish_site  # noqa: E402
from comfyui_column_atlas.site.store import ColumnStore  # noqa: E402
from comfyui_column_atlas.storage import OriginalStore  # noqa: E402

UID_A = "900000000001"
UID_B = "900000000002"
AUTHOR_A = "示例作者甲"
AUTHOR_B = "示例作者乙"


def _make_comfy_prompt(
    *,
    positive: str,
    negative: str = "low quality, watermark",
    loras: list[tuple[str, float, float]] | None = None,
    checkpoint: str = "synthetic-sdxl-base.safetensors",
) -> dict[str, Any]:
    nodes: dict[str, Any] = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": "synthetic-clip-l.safetensors", "type": "sdxl"},
        },
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "synthetic-vae.safetensors"}},
        "10": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["2", 0]}},
        "11": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["2", 0]}},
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
    for nid in ("10", "11"):
        nodes[nid]["inputs"]["clip"] = clip_ref
    nodes["30"] = {
        "class_type": "KSampler",
        "inputs": {
            "seed": 42,
            "steps": 24,
            "cfg": 6.5,
            "sampler_name": "euler",
            "scheduler": "karras",
            "denoise": 1.0,
            "model": model_ref,
            "positive": ["10", 0],
            "negative": ["11", 0],
            "latent_image": ["40", 0],
        },
    }
    nodes["40"] = {
        "class_type": "EmptyLatentImage",
        "inputs": {"width": 832, "height": 1216, "batch_size": 1},
    }
    nodes["55"] = {"class_type": "VAEDecode", "inputs": {"samples": ["30", 0], "vae": ["3", 0]}}
    nodes["60"] = {
        "class_type": "SaveImage",
        "inputs": {"images": ["55", 0], "filename_prefix": "synthetic-fixture"},
    }
    return nodes


def _make_png(
    *,
    width: int,
    height: int,
    color: tuple[int, int, int],
    prompt: dict[str, Any] | None = None,
    extra_text: dict[str, str] | None = None,
) -> bytes:
    img = Image.new("RGB", (width, height), color)
    info = PngImagePlugin.PngInfo()
    if prompt is not None:
        info.add_text("prompt", json.dumps(prompt, ensure_ascii=False))
    for key, value in (extra_text or {}).items():
        info.add_text(key, value)
    buf = io.BytesIO()
    img.save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


def _fixture_columns() -> list[dict[str, Any]]:
    film_prompt = _make_comfy_prompt(
        positive="cinematic city street at night, 35mm film grain, neon reflections, wet asphalt, medium shot",
        negative="low quality, blurry, watermark",
        loras=[("film-grain-xl.safetensors", 0.8, 0.6), ("neon-lights.safetensors", 0.6, 0.6)],
    )
    layered_prompt = _make_comfy_prompt(
        positive="portrait of a synthetic traveler, soft window light, 85mm lens, detailed background",
        loras=[("film-grain-xl.safetensors", 0.5, 0.5), ("unlisted-style.safetensors", 1.0, 1.0)],
    )
    return [
        {
            "uid": UID_A,
            "author_name": AUTHOR_A,
            "article_id": "1000001",
            "title": "示例专栏：城市夜景与胶片质感",
            "published_at": "2000-01-01T00:00:00+08:00",
            "images": [
                {
                    "url": "https://example.invalid/fixture/city-night.png",
                    "width": 960,
                    "height": 640,
                    "data": _make_png(
                        width=960, height=640, color=(28, 42, 88), prompt=film_prompt
                    ),
                },
                {
                    "url": "https://example.invalid/fixture/traveler.png",
                    "width": 720,
                    "height": 960,
                    "data": _make_png(
                        width=720, height=960, color=(156, 120, 96), prompt=layered_prompt
                    ),
                },
            ],
        },
        {
            "uid": UID_B,
            "author_name": AUTHOR_B,
            "article_id": "1000002",
            "title": "示例专栏：LoRA 叠层与权重对比",
            "published_at": "2000-01-02T00:00:00+08:00",
            "images": [
                {
                    "url": "https://example.invalid/fixture/abstract-b.png",
                    "width": 800,
                    "height": 600,
                    "data": _make_png(
                        width=800,
                        height=600,
                        color=(74, 132, 104),
                        prompt=_make_comfy_prompt(
                            positive="abstract layered shapes, studio lighting, test chart",
                            loras=[("film-grain-xl.safetensors", 1.0, 1.0)],
                        ),
                    ),
                },
                {
                    "url": "https://example.invalid/fixture/plain-photo.png",
                    "width": 600,
                    "height": 400,
                    "data": _make_png(width=600, height=400, color=(190, 160, 90)),
                },
            ],
        },
        {
            "uid": UID_B,
            "author_name": AUTHOR_B,
            "article_id": "1000003",
            "title": "示例专栏：仅含展示图",
            "published_at": "2000-01-03T00:00:00+08:00",
            "images": [
                {
                    "url": "https://example.invalid/fixture/plain-only.png",
                    "width": 640,
                    "height": 480,
                    "data": _make_png(width=640, height=480, color=(120, 120, 140)),
                }
            ],
        },
    ]


def _fixture_config(site: Path, *, title: str) -> None:
    site_cfg = {
        "schema_version": "2.0.0",
        "site": {
            "default_locale": "zh-CN",
            "locales": ["zh-CN", "en"],
            "base": "/",
            "title": title,
            "description": "Synthetic fixture site for local checks, CI artifacts and Playwright smoke tests.",
        },
    }
    (site / "site.config.yaml").write_text(
        yaml.safe_dump(site_cfg, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
        newline="\n",
    )
    atlas_cfg = {
        "schema_version": "2.0.0",
        "sources": {"bilibili": {"uids": [UID_A, UID_B], "request_interval_ms": 0}},
        "paths": {
            "output_dir": "./data",
            "media_dir": "./public/media",
            "cache_dir": "./.cache",
            "originals_dir": "./.originals",
            "logs_dir": "./logs",
        },
        "models": {"comfyui_root": None, "lora_dirs": []},
        "media": {"thumbnail_max_width": 360, "preview_max_width": 1440, "webp_quality": 82},
        "privacy": {"forbidden_strings": []},
    }
    (site / "atlas.yaml").write_text(
        yaml.safe_dump(atlas_cfg, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
        newline="\n",
    )
    lock = {"repository": "owner/comfyui-column-atlas-template", "ref": "v2.0.0"}
    (site / "template.lock.json").write_text(
        json.dumps(lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (site / "ATTRIBUTION.md").write_text(
        "# Attribution\n\nSynthetic fixture data uses fictional authors and *.invalid domains.\n",
        encoding="utf-8",
    )


def _copy_content(site: Path) -> None:
    skeleton_content = REPO_ROOT / "site-skeleton" / "content"
    target = site / "content"
    if not skeleton_content.exists() or target.exists():
        return
    shutil.copytree(skeleton_content, target)


def _prepare_fixture_site(site: Path, *, title: str) -> None:
    site.mkdir(parents=True, exist_ok=True)
    _fixture_config(site, title=title)
    _copy_content(site)
    for name in ("data", "public", "state", ".cache", ".originals", "logs", "dist"):
        path = site / name
        if path.exists():
            shutil.rmtree(path)


def _run_build(config_path: Path) -> int:
    cmd = [
        sys.executable,
        "-m",
        "comfyui_column_atlas.cli",
        "build",
        "--config",
        str(config_path),
        "--template-dir",
        str(REPO_ROOT),
    ]
    print("+", " ".join(cmd), flush=True)
    env = os.environ.copy()
    env.setdefault("ATLAS_TEMPLATE_DIR", str(REPO_ROOT))
    proc = subprocess.run(cmd, env=env)
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=Path(".fixture-site"))
    parser.add_argument("--into", type=Path, default=None)
    parser.add_argument("--title", default="ComfyUI 专栏图鉴（示例）")
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args(argv)

    if args.into is not None:
        site = args.into.resolve()
        config_path = site / "atlas.yaml"
        if not config_path.exists():
            print(
                f"error: {config_path} not found; initialize the site repository first",
                file=sys.stderr,
            )
            return 2
        _copy_content(site)
    else:
        site = args.out.resolve()
        _prepare_fixture_site(site, title=args.title)
        config_path = site / "atlas.yaml"

    loaded = load_config(config_path, env={})
    cfg = loaded.config
    paths = resolve_paths(cfg)
    store = ColumnStore(paths.output_dir)
    originals = OriginalStore(paths.cache_dir, paths.originals_dir)

    # Layer 3 (offline): register columns and originals.
    for column in _fixture_columns():
        images: list[CollectedImage] = []
        for image in column["images"]:
            _path, sha = originals.store_bytes(image["url"], image["data"])
            images.append(
                CollectedImage(
                    url=image["url"], width=image["width"], height=image["height"], sha256=sha
                )
            )
        upsert_column(
            store=store,
            uid=column["uid"],
            author_name=column["author_name"],
            article_id=column["article_id"],
            title=column["title"],
            url=f"https://www.bilibili.com/read/cv{column['article_id']}",
            published_at=column["published_at"],
            updated_at=None,
            images=images,
        )
    originals.save()

    # Layer 2: parse images into the column records.
    for uid, article_id in store.list_column_refs():
        fill_column(store=store, uid=uid, article_id=article_id, config=cfg, paths=paths)

    # Layer 1: publish derived data and media.
    outcome = publish_site(
        config=cfg,
        paths=paths,
        site_dir=loaded.site_dir,
        env={},
        options=PublishOptions(render_media=True),
    )
    print(json.dumps(outcome.report, ensure_ascii=False, indent=2), flush=True)
    if outcome.error:
        print(f"error: {outcome.error}", file=sys.stderr)
    if outcome.exit_code != 0:
        return outcome.exit_code

    if args.build:
        code = _run_build(config_path)
        if code != 0:
            return code
    print(f"Fixture site ready at {site}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
