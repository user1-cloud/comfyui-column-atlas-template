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

from comfyui_column_atlas.config.loader import load_config  # noqa: E402
from comfyui_column_atlas.config.paths import resolve_paths  # noqa: E402
from comfyui_column_atlas.models.civitai import CivitaiInfo, CivitaiResult  # noqa: E402
from comfyui_column_atlas.pipeline.update import AtlasPipeline, UpdateOptions  # noqa: E402
from comfyui_column_atlas.sources.base import (  # noqa: E402
    ColumnSummary,
    ListResult,
    SourceColumn,
    SourceError,
    SourceImage,
)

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


class FixtureSource:
    version = "bilibili-fixture-1"

    def __init__(self) -> None:
        self.lists: dict[str, list[ColumnSummary]] = {}
        self.columns: dict[tuple[str, str], SourceColumn] = {}
        self.images: dict[str, bytes] = {}

    def add(
        self,
        *,
        uid: str,
        author_name: str,
        article_id: str,
        title: str,
        published_at: str,
        summary: str,
        image_urls: list[str],
        image_bytes: list[bytes],
    ) -> None:
        cs = ColumnSummary(
            author_uid=uid,
            article_id=article_id,
            title=title,
            url=f"https://www.bilibili.com/read/cv{article_id}",
            published_at=published_at,
            updated_at=None,
            summary=summary,
            cover_url=image_urls[0],
            fingerprint=f"fixture-list-{article_id}",
            author_name=author_name,
        )
        col = SourceColumn(
            author_uid=uid,
            author_name=author_name,
            article_id=article_id,
            title=title,
            url=cs.url,
            published_at=published_at,
            updated_at=None,
            cover_url=image_urls[0],
            images=[SourceImage(url=url, ordinal=i) for i, url in enumerate(image_urls)],
            source_fingerprint=f"fixture-source-{article_id}",
            summary=summary,
        )
        self.lists.setdefault(uid, []).append(cs)
        self.columns[(uid, article_id)] = col
        for url, data in zip(image_urls, image_bytes, strict=True):
            self.images[url] = data

    def list_columns(self, uid: str) -> ListResult:
        return ListResult(uid=uid, items=list(self.lists.get(uid, [])), from_cache=False)

    def fetch_column(
        self, uid: str, article_id: str, summary: ColumnSummary | None = None
    ) -> SourceColumn:
        column = self.columns.get((uid, article_id))
        if column is None:
            raise SourceError("SOURCE_NOT_FOUND", retryable=False)
        return column

    def fetch_image(self, url: str) -> bytes:
        data = self.images.get(url)
        if data is None:
            raise SourceError("IMAGE_HTTP_ERROR", retryable=True)
        return data


class FixtureCivitai:
    """Deterministic offline stand-in: the first matched model gets exact info, others stay unmatched."""

    def __init__(self) -> None:
        self.calls = 0

    def query_by_hash(self, sha256: str) -> CivitaiResult:
        self.calls += 1
        if self.calls == 1:
            return CivitaiResult(
                status="exact",
                info=CivitaiInfo(
                    model_name="Film Grain XL",
                    version_name="v1.0",
                    model_url="https://civitai.invalid/models/1001",
                    version_url="https://civitai.invalid/model-versions/2001",
                    base_model="SDXL 1.0",
                ),
            )
        return CivitaiResult(status="unmatched", error_code="CIVITAI_NOT_FOUND", retryable=False)


def _build_source() -> FixtureSource:
    source = FixtureSource()
    film_prompt = _make_comfy_prompt(
        positive="cinematic city street at night, 35mm film grain, neon reflections, wet asphalt, medium shot",
        negative="low quality, blurry, watermark",
        loras=[("film-grain-xl.safetensors", 0.8, 0.6), ("neon-lights.safetensors", 0.6, 0.6)],
    )
    layered_prompt = _make_comfy_prompt(
        positive="portrait of a synthetic traveler, soft window light, 85mm lens, detailed background",
        loras=[("film-grain-xl.safetensors", 0.5, 0.5), ("unlisted-style.safetensors", 1.0, 1.0)],
    )
    source.add(
        uid=UID_A,
        author_name=AUTHOR_A,
        article_id="1000001",
        title="示例专栏：城市夜景与胶片质感",
        published_at="2000-01-01T00:00:00+08:00",
        summary="演示用专栏：两张带 ComfyUI 工作流的图片。",
        image_urls=[
            "https://example.invalid/fixture/city-night.png",
            "https://example.invalid/fixture/traveler.png",
        ],
        image_bytes=[
            _make_png(width=960, height=640, color=(28, 42, 88), prompt=film_prompt),
            _make_png(width=720, height=960, color=(156, 120, 96), prompt=layered_prompt),
        ],
    )
    source.add(
        uid=UID_B,
        author_name=AUTHOR_B,
        article_id="1000002",
        title="示例专栏：LoRA 叠层与权重对比",
        published_at="2000-01-02T00:00:00+08:00",
        summary="演示用专栏：含工作流图片与纯展示图片。",
        image_urls=[
            "https://example.invalid/fixture/abstract-b.png",
            "https://example.invalid/fixture/plain-photo.png",
        ],
        image_bytes=[
            _make_png(
                width=800,
                height=600,
                color=(74, 132, 104),
                prompt=_make_comfy_prompt(
                    positive="abstract layered shapes, studio lighting, test chart",
                    loras=[("film-grain-xl.safetensors", 1.0, 1.0)],
                    checkpoint="synthetic-sdxl-base.safetensors",
                ),
            ),
            _make_png(width=600, height=400, color=(190, 160, 90)),
        ],
    )
    source.add(
        uid=UID_B,
        author_name=AUTHOR_B,
        article_id="1000003",
        title="示例专栏：仅含展示图（无工作流）",
        published_at="2000-01-03T00:00:00+08:00",
        summary="演示用专栏：没有任何工作流元数据，公开数据中应被排除。",
        image_urls=["https://example.invalid/fixture/excluded.png"],
        image_bytes=[_make_png(width=640, height=480, color=(120, 120, 140))],
    )
    return source


def _fixture_config(site: Path, *, title: str) -> None:
    site_cfg = {
        "schema_version": "1.0.0",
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
        "schema_version": "1.0.0",
        "sources": {"bilibili": {"uids": [UID_A, UID_B], "request_interval_ms": 0}},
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
            "lora_dirs": [],
            "civitai_base_url": "https://civitai.invalid",
        },
        "media": {"thumbnail_max_width": 360, "preview_max_width": 1440, "webp_quality": 82},
        "privacy": {"forbidden_strings": []},
        "update": {"strict_mode": False, "civitai_query_enabled": True},
    }
    (site / "atlas.yaml").write_text(
        yaml.safe_dump(atlas_cfg, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
        newline="\n",
    )
    lock = {"repository": "owner/comfyui-column-atlas-template", "ref": "v1.0.0"}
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
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(".fixture-site"),
        help="Fixture site directory to (re)create.",
    )
    parser.add_argument(
        "--into",
        type=Path,
        default=None,
        help="Existing site repository directory; write fixture data into it without touching atlas.yaml.",
    )
    parser.add_argument(
        "--title", default="ComfyUI 专栏图鉴（示例）", help="Fixture site title (only with --out)."
    )
    parser.add_argument(
        "--build", action="store_true", help="Run `atlas build` after generating the data."
    )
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

    env = os.environ.copy()
    if args.into is not None and not env.get("ATLAS_UIDS"):
        # An existing site may still keep the `${BILIBILI_UID}` placeholder; fixture data is always synthetic.
        env["ATLAS_UIDS"] = f"{UID_A},{UID_B}"

    loaded = load_config(config_path, env=env)
    cfg = loaded.config
    paths = resolve_paths(cfg)
    source = _build_source()
    pipeline = AtlasPipeline(
        config=cfg,
        paths=paths,
        site_dir=loaded.site_dir,
        source=source,  # type: ignore[arg-type]
        civitai_client=FixtureCivitai(),  # type: ignore[arg-type]
        env=env,
    )
    outcome = pipeline.run_update(UpdateOptions())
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
