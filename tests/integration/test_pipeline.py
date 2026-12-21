from __future__ import annotations

import json
import time
from pathlib import Path

from conftest import (
    FakeCivitai,
    make_column,
    make_comfy_prompt,
    make_png,
    run_pipeline,
    write_site_config,
)
from PIL import Image

from comfyui_column_atlas.models.civitai import CivitaiInfo, CivitaiResult
from comfyui_column_atlas.models.hashing import sha256_bytes
from comfyui_column_atlas.pipeline.cache import MetadataCache
from comfyui_column_atlas.schema.validate import validate_site


def _setup_site(tmp_path: Path, *, strict: bool = False):
    loras = tmp_path / "loras"
    loras.mkdir()
    (loras / "alpha-lora.safetensors").write_bytes(b"alpha-bytes")
    (loras / "beta-lora.safetensors").write_bytes(b"beta-bytes")
    sha_alpha = sha256_bytes(b"alpha-bytes")

    site = tmp_path / "site"
    cfg = write_site_config(site, uids=["900000000001", "900000000002"], lora_dirs=[loras])
    if strict:
        cfg.update.strict_mode = True

    source = FakeSourceWithCivitai()
    civitai = FakeCivitai(
        {
            sha_alpha: CivitaiResult(
                "exact",
                info=CivitaiInfo(
                    "Alpha Model",
                    "v1",
                    "https://civitai.invalid/models/10",
                    "https://civitai.invalid/models/10?modelVersionId=11",
                    "SDXL",
                ),
            )
        }
    )

    # Article 1: two images, first has workflow with stacked LoRAs, second plain.
    img1 = make_png(
        tmp_path / "src_img1.png",
        width=120,
        height=80,
        prompt=make_comfy_prompt(
            positive="alpha positive prompt",
            negative="alpha negative prompt",
            loras=[("alpha-lora.safetensors", 0.8, 0.8), ("beta-lora.safetensors", 0.5, 0.3)],
        ),
    )
    img2 = make_png(tmp_path / "src_img2.png", width=100, height=70, color=(30, 60, 90))
    cs1, col1 = make_column(
        "900000000001",
        "1000001",
        "Alpha Synthetic Column",
        ["https://example.invalid/a1.png", "https://example.invalid/a2.png"],
        published_at="2000-01-01T00:00:00+08:00",
    )
    source.add_column(cs1, col1, [img1, img2])

    # Article 2: no workflow metadata -> excluded.
    img3 = make_png(tmp_path / "src_img3.png", width=64, height=64, color=(9, 9, 9))
    cs2, col2 = make_column(
        "900000000001",
        "1000002",
        "Excluded Synthetic Column",
        ["https://example.invalid/plain.png"],
        published_at="2000-01-02T00:00:00+08:00",
    )
    source.add_column(cs2, col2, [img3])

    # Article 3: other UID, workflow with alpha (same model) and model-only beta.
    img4 = make_png(
        tmp_path / "src_img4.png",
        width=80,
        height=80,
        prompt=make_comfy_prompt(
            positive="second article prompt",
            negative="",
            loras=[("alpha-lora.safetensors", 0.6, 0.6)],
            model_only_loras=[("beta-lora.safetensors", 0.9)],
            extra_positive_node="second branch prompt",
        ),
    )
    cs3, col3 = make_column(
        "900000000002",
        "1000003",
        "Second Author Column",
        ["https://example.invalid/b1.png"],
        author_name="Second Synthetic Author",
        published_at="2000-01-03T00:00:00+08:00",
    )
    source.add_column(cs3, col3, [img4])
    return site, cfg, source, civitai, loras


class FakeSourceWithCivitai:
    """Re-exported alias to keep test setup readable."""

    def __new__(cls):
        from conftest import FakeSource

        return FakeSource()


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    result = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        if path.is_file():
            st = path.stat()
            result[str(path.relative_to(root))] = (
                st.st_size,
                st.st_mtime_ns,
                sha256_bytes(path.read_bytes()),
            )
    return result


def test_full_update_generates_valid_public_bundle(tmp_path: Path):
    site, cfg, source, civitai, loras = _setup_site(tmp_path)
    out = run_pipeline(site, cfg, source, civitai)
    assert out.exit_code == 0, out
    assert out.report["status"] == "complete"
    counts = out.report["counts"]
    assert counts["articles_published"] == 2
    assert counts["articles_excluded_without_workflow"] == 1
    assert counts["images_total"] == 3
    assert counts["images_failed"] == 0
    assert counts["models_total"] == 2

    data = site / "data"
    val = validate_site(data, site / "public" / "media")
    assert val.ok, val.errors

    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "1.0.0"
    assert manifest["site"]["locales"] == ["zh-CN", "en"]
    assert manifest["files"]["article_files"] == [
        "articles/900000000001/1000001.json",
        "articles/900000000002/1000003.json",
    ]
    assert "generated_at" not in (data / "manifest.json").read_text(encoding="utf-8")
    assert (site / "build-info.json").exists()

    detail = json.loads((data / "articles/900000000001/1000001.json").read_text(encoding="utf-8"))
    assert detail["image_count"] == 2
    assert detail["workflow_image_count"] == 1
    assert detail["cover_image_id"] == detail["images"][0]["image_id"]
    img_work, img_plain = detail["images"]
    assert img_work["has_workflow"] is True and img_work["parse_status"] == "ok"
    assert {p["role"] for p in img_work["prompt_entries"]} == {"positive", "negative"}
    assert len(img_work["lora_usages"]) == 2
    assert img_work["lora_usages"][0]["strength_model"] == 0.8
    assert img_work["lora_usages"][0]["strength_clip"] == 0.8
    assert img_work["lora_usages"][1]["strength_model"] == 0.5
    assert img_work["lora_usages"][1]["strength_clip"] == 0.3
    assert {b["kind"] for b in img_work["base_models"]} == {"checkpoint", "vae", "text_encoder"}
    assert img_plain["has_workflow"] is False
    assert img_plain["parse_status"] == "no_workflow"
    assert (
        img_plain["prompt_entries"] == []
        and img_plain["lora_usages"] == []
        and img_plain["base_models"] == []
    )
    assert img_plain["derivatives"]["thumbnail"]["path"].startswith("media/thumb/")
    assert img_plain["derivatives"]["preview"]["width"] == 64

    # derivatives exist, are WebP and carry no metadata
    for kind in ("thumbnail", "preview"):
        info = img_work["derivatives"][kind]
        actual = site / "public" / info["path"]
        assert actual.exists()
        with Image.open(actual) as im:
            assert im.format == "WEBP"
            assert (im.width, im.height) == (info["width"], info["height"])
            assert im.info == {} or set(im.info).issubset({"background", "loop"})
            assert dict(im.getexif()) == {}

    # models index: reverse lookup and canonical sha keys
    models = json.loads((data / "models.index.json").read_text(encoding="utf-8"))["models"]
    by_marker = {m["marker"]: m for m in models}
    alpha = by_marker["alpha-lora"]
    assert alpha["model_key"] == f"lora_sha256_{sha256_bytes(b'alpha-bytes')}"
    assert alpha["local_status"] == "present"
    assert alpha["local_filename"] == "alpha-lora.safetensors"
    assert alpha["civitai_status"] == "exact"
    assert alpha["civitai"]["model_name"] == "Alpha Model"
    assert len(alpha["usages"]) == 2
    assert {
        (u["article_id"], u["strength_model"], u["strength_clip"]) for u in alpha["usages"]
    } == {
        ("1000001", 0.8, 0.8),
        ("1000003", 0.6, 0.6),
    }
    beta = by_marker["beta-lora"]
    assert beta["civitai_status"] == "unmatched"
    assert len(beta["usages"]) == 2

    authors = json.loads((data / "authors.json").read_text(encoding="utf-8"))["authors"]
    assert [a["uid"] for a in authors] == ["900000000001", "900000000002"]
    assert authors[1]["name"] == "Second Synthetic Author"
    assert authors[0]["profile_url"] == "https://space.bilibili.com/900000000001"

    # search files per locale
    for locale in ("zh-CN", "en"):
        search = json.loads((data / f"search/{locale}.json").read_text(encoding="utf-8"))
        assert search["locale"] == locale
        assert len(search["documents"]) == 2
        titles = {d["title"] for d in search["documents"]}
        assert "Excluded Synthetic Column" not in titles

    # no absolute local paths in public files
    for path in data.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert str(tmp_path) not in text
        assert str(loras) not in text

    # state is public safe
    state_text = (site / "state" / "state.json").read_text(encoding="utf-8")
    assert str(tmp_path) not in state_text
    assert str(loras) not in state_text
    state = json.loads(state_text)
    assert state["models"]["alpha-lora"]["sha256"] == sha256_bytes(b"alpha-bytes")
    assert state["columns"]["900000000001:1000001"]["status"] == "published"
    assert state["columns"]["900000000001:1000002"]["status"] == "excluded"


def test_reproducible_and_incremental(tmp_path: Path):
    site, cfg, source, civitai, loras = _setup_site(tmp_path)
    out1 = run_pipeline(site, cfg, source, civitai)
    assert out1.exit_code == 0
    data1 = _snapshot_tree(site / "data")
    media1 = _snapshot_tree(site / "public" / "media")
    detail_calls_after_first = len(source.detail_calls)
    image_calls_after_first = len(source.image_calls)

    time.sleep(0.02)
    out2 = run_pipeline(site, cfg, source, civitai)
    assert out2.exit_code == 0
    data2 = _snapshot_tree(site / "data")
    media2 = _snapshot_tree(site / "public" / "media")
    assert {k: v[2] for k, v in data1.items()} == {k: v[2] for k, v in data2.items()}
    # unchanged images are not fetched or re-rendered
    assert len(source.detail_calls) == detail_calls_after_first
    assert len(source.image_calls) == image_calls_after_first
    assert {k: v[2] for k, v in media1.items()} == {k: v[2] for k, v in media2.items()}
    assert {k: v[1] for k, v in media1.items()} == {k: v[1] for k, v in media2.items()}

    # New article appears even though list/detail caches exist
    img5 = make_png(
        tmp_path / "src_img5.png",
        width=50,
        height=40,
        prompt=make_comfy_prompt(positive="new article prompt", negative="new negative"),
    )
    cs4, col4 = make_column(
        "900000000001",
        "1000004",
        "Fresh Column",
        ["https://example.invalid/a3.png"],
        published_at="2000-01-04T00:00:00+08:00",
    )
    source.add_column(cs4, col4, [img5])
    out3 = run_pipeline(site, cfg, source, civitai)
    assert out3.exit_code == 0
    assert ("900000000001", "1000004") in source.detail_calls
    assert len(source.detail_calls) == detail_calls_after_first + 1
    index = json.loads((site / "data" / "articles.index.json").read_text(encoding="utf-8"))[
        "articles"
    ]
    assert [a["article_id"] for a in index] == ["1000001", "1000003", "1000004"]
    assert validate_site(site / "data", site / "public" / "media").ok


def test_parser_version_invalidates_metadata_cache(tmp_path: Path):
    cache_dir = tmp_path / "cache"
    cache = MetadataCache(cache_dir, "1")
    cache.put("abc", {"parse_status": "no_workflow"})
    cache.save()
    assert MetadataCache(cache_dir, "1").get("abc") is not None
    assert MetadataCache(cache_dir, "2").get("abc") is None
    assert MetadataCache(cache_dir, "2").entries == {}


def test_failure_isolation_and_keep_last_valid_data(tmp_path: Path):
    site, cfg, source, civitai, loras = _setup_site(tmp_path)
    assert run_pipeline(site, cfg, source, civitai).exit_code == 0

    # uid1 list now fails -> falls back to cache, marks degraded but keeps data.
    # uid2 fails with no cached list/snapshot? state snapshot fallback exists too, so both degrade.
    source.fail_list = {"900000000001", "900000000002"}
    out = run_pipeline(site, cfg, source, civitai)
    assert out.exit_code == 0
    assert out.report["status"] == "degraded"
    codes = [i["code"] for i in out.report["issues"]]
    assert "SOURCE_LIST_DEGRADED" in codes
    # detail fetch failure on existing article with changed fingerprint keeps last valid raw detail
    source.fail_list = set()
    source.fail_detail = {("900000000001", "1000001")}
    cs1 = next(c for c in source.lists["900000000001"] if c.article_id == "1000001")
    cs1.fingerprint = "changed-fingerprint"
    out2 = run_pipeline(site, cfg, source, civitai)
    assert out2.exit_code == 0
    assert any(i["code"] == "DETAIL_FETCH_DEGRADED" for i in out2.report["issues"])
    assert (site / "data/articles/900000000001/1000001.json").exists()
    assert validate_site(site / "data", site / "public" / "media").ok

    # New article failing detail fetch is skipped, older articles continue.
    cs_bad, col_bad = make_column(
        "900000000001", "1000099", "Broken New Column", ["https://example.invalid/x.png"]
    )
    source.add_column(cs_bad, col_bad, [b"not-an-image"])
    source.fail_detail.add(("900000000001", "1000099"))
    out3 = run_pipeline(site, cfg, source, civitai)
    assert out3.exit_code == 0
    assert any(
        i["code"] == "SOURCE_TIMEOUT" and i.get("article_id") == "1000099"
        for i in out3.report["issues"]
    )
    assert not (site / "data/articles/900000000001/1000099.json").exists()

    # New article with one failing image: valid image still publishes, failure isolated.
    img_ok = make_png(
        tmp_path / "ok_new.png",
        width=40,
        height=40,
        prompt=make_comfy_prompt(positive="partial article prompt"),
    )
    cs_part, col_part = make_column(
        "900000000002",
        "1000098",
        "Partial Images Column",
        ["https://example.invalid/missing.png", "https://example.invalid/ok.png"],
    )
    source.add_column(cs_part, col_part, [b"", img_ok])
    source.fail_images.add("https://example.invalid/missing.png")
    out4 = run_pipeline(site, cfg, source, civitai)
    assert out4.exit_code == 0
    detail = json.loads(
        (site / "data/articles/900000000002/1000098.json").read_text(encoding="utf-8")
    )
    assert detail["image_count"] == 1
    assert detail["workflow_image_count"] == 1
    assert out4.report["counts"]["images_failed"] >= 1
    assert validate_site(site / "data", site / "public" / "media").ok


def test_model_query_failure_does_not_block_articles_and_strict_mode(tmp_path: Path):
    site, cfg, source, civitai, loras = _setup_site(tmp_path)
    sha_alpha = sha256_bytes(b"alpha-bytes")
    civitai.results[sha_alpha] = CivitaiResult(
        "query_failed", error_code="CIVITAI_TIMEOUT", retryable=True
    )
    out = run_pipeline(site, cfg, source, civitai)
    assert out.exit_code == 0
    assert out.report["status"] == "partial"
    assert any(i["code"] == "CIVITAI_TIMEOUT" for i in out.report["issues"])
    models = json.loads((site / "data/models.index.json").read_text(encoding="utf-8"))["models"]
    alpha = next(m for m in models if m["marker"] == "alpha-lora")
    assert alpha["civitai_status"] == "query_failed"
    assert out.report["counts"]["articles_published"] == 2

    cfg.update.strict_mode = True
    civitai.results[sha_alpha] = CivitaiResult(
        "query_failed", error_code="CIVITAI_TIMEOUT", retryable=True
    )
    out2 = run_pipeline(site, cfg, source, civitai)
    assert out2.exit_code == 1


def test_first_build_without_valid_workflow_fails_and_writes_nothing(tmp_path: Path):
    site = tmp_path / "site"
    cfg = write_site_config(site, uids=["900000000001"])
    from conftest import FakeSource

    source = FakeSource()
    plain = make_png(tmp_path / "plain.png")
    cs, col = make_column(
        "900000000001", "1000001", "No Workflow", ["https://example.invalid/plain.png"]
    )
    source.add_column(cs, col, [plain])
    out = run_pipeline(site, cfg, source, FakeCivitai())
    assert out.exit_code == 1
    assert out.report["status"] == "failed"
    assert not (site / "data").exists()
    assert not (site / "public" / "media" / "thumb").exists()


def test_dry_run_writes_nothing(tmp_path: Path):
    site, cfg, source, civitai, loras = _setup_site(tmp_path)
    assert run_pipeline(site, cfg, source, civitai).exit_code == 0
    before = _snapshot_tree(site)

    img_new = make_png(
        tmp_path / "dry_new.png",
        width=30,
        height=30,
        prompt=make_comfy_prompt(positive="dry run prompt"),
    )
    cs, col = make_column(
        "900000000001",
        "1000005",
        "Dry Run Column",
        ["https://example.invalid/dry.png"],
        published_at="2000-01-05T00:00:00+08:00",
    )
    source.add_column(cs, col, [img_new])
    calls_before = len(source.detail_calls)
    out = run_pipeline(site, cfg, source, civitai, dry_run=True)
    assert out.exit_code == 0
    assert out.dry_run is True
    assert out.preview is not None
    assert "articles/900000000001/1000005.json" in out.preview["changed_files"]
    assert "manifest.json" in out.preview["changed_files"]
    assert len(out.preview["media_would_render"]) >= 1
    after = _snapshot_tree(site)
    assert before == after
    assert len(source.detail_calls) == calls_before + 1


def test_offline_and_skip_fetch_use_cache(tmp_path: Path):
    site, cfg, source, civitai, loras = _setup_site(tmp_path)
    assert run_pipeline(site, cfg, source, civitai).exit_code == 0
    data_before = {k: v[2] for k, v in _snapshot_tree(site / "data").items()}

    # offline: no list/detail/image/civitai network calls, data still reproducible
    source.list_calls.clear()
    source.detail_calls.clear()
    source.image_calls.clear()
    civitai.calls.clear()
    out = run_pipeline(site, cfg, source, civitai, offline=True)
    assert out.exit_code == 0
    assert source.list_calls == [] and source.detail_calls == [] and source.image_calls == []
    assert civitai.calls == []
    assert {k: v[2] for k, v in _snapshot_tree(site / "data").items()} == data_before

    # skip-fetch: skips Bilibili calls but allows CivitAI (reused from state here -> no calls, new hash would query)
    source.list_calls.clear()
    out2 = run_pipeline(site, cfg, source, civitai, skip_fetch=True)
    assert out2.exit_code == 0
    assert source.list_calls == []


def test_missing_lora_dir_is_reported_but_does_not_abort(tmp_path: Path):
    site = tmp_path / "site"
    missing = tmp_path / "does-not-exist"
    cfg = write_site_config(site, uids=["900000000001"], lora_dirs=[missing])
    from conftest import FakeSource

    source = FakeSource()
    img = make_png(
        tmp_path / "a.png",
        prompt=make_comfy_prompt(loras=[("ghost-lora.safetensors", 1.0, 1.0)]),
    )
    cs, col = make_column("900000000001", "1000001", "Ghost", ["https://example.invalid/a.png"])
    source.add_column(cs, col, [img])
    out = run_pipeline(site, cfg, source, FakeCivitai())
    assert out.exit_code == 0
    codes = [i["code"] for i in out.report["issues"]]
    assert "LORA_DIR_NOT_FOUND" in codes
    models = json.loads((site / "data/models.index.json").read_text(encoding="utf-8"))["models"]
    assert models[0]["local_status"] == "not_checked"
