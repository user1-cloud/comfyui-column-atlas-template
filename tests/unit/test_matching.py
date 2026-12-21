from __future__ import annotations

from pathlib import Path

from comfyui_column_atlas.models.discover import discover_local_loras
from comfyui_column_atlas.models.hashing import HashCache, sha256_bytes
from comfyui_column_atlas.models.matching import ModelMatchContext, UsageInput, resolve_models


def _usage(
    marker: str,
    *,
    uid: str = "900000000001",
    aid: str = "1000001",
    image: str = "img_1",
    order: int = 0,
    sm: float = 0.8,
    sc: float = 0.8,
) -> UsageInput:
    from comfyui_column_atlas.metadata.loras import normalize_marker

    return UsageInput(
        marker=marker,
        normalized_marker=normalize_marker(marker),
        author_uid=uid,
        article_id=aid,
        image_id=image,
        image_ordinal=0,
        stack_order=order,
        strength_model=sm,
        strength_clip=sc,
    )


def _ctx(
    tmp_path: Path,
    lora_dirs: list[Path],
    *,
    scan_available: bool | None = None,
    force_hash: bool = False,
    overrides: dict[str, str] | None = None,
) -> ModelMatchContext:
    discovery = discover_local_loras(lora_dirs)
    if scan_available is not None:
        discovery.scan_available = scan_available
        if not scan_available:
            discovery.by_marker = {}
            discovery.files = []
    return ModelMatchContext(
        scan_available=discovery.scan_available,
        discovery=discovery,
        hash_cache=HashCache(tmp_path / "hash_cache.json"),
        force_hash=force_hash,
        name_overrides=overrides or {},
    )


def test_local_matching_present_missing_and_hash(tmp_path: Path):
    loras = tmp_path / "loras"
    loras.mkdir()
    (loras / "Alpha-Lora.safetensors").write_bytes(b"alpha")
    (loras / "beta_lora.safetensors").write_bytes(b"beta")
    sha_a = sha256_bytes(b"alpha")
    sha_b = sha256_bytes(b"beta")
    res = resolve_models(
        [
            _usage("alpha-lora", sm=0.8, sc=0.5),
            _usage("beta_lora", order=1, sm=1.0, sc=1.0),
            _usage("Gamma Lora", order=2),
        ],
        {},
        {},
        _ctx(tmp_path, [loras]),
    )
    by_key = {m.model_key: m for m in res.models}
    alpha = by_key[f"lora_sha256_{sha_a}"]
    assert alpha.marker == "alpha-lora"
    assert alpha.local_status == "present"
    assert alpha.local_filename == "Alpha-Lora.safetensors"
    assert alpha.usages[0].strength_model == 0.8 and alpha.usages[0].strength_clip == 0.5
    beta = by_key[f"lora_sha256_{sha_b}"]
    assert beta.local_status == "present"
    gamma = by_key["lora_name_gamma-lora"]
    assert gamma.marker == "Gamma Lora"
    assert gamma.local_status == "missing"
    assert gamma.sha256 is None
    assert gamma.model_key == "lora_name_gamma-lora"
    assert res.aliases.get("lora_name_alpha-lora") == f"lora_sha256_{sha_a}"
    assert [m.marker for m in res.models] == ["alpha-lora", "beta_lora", "Gamma Lora"]


def test_ci_without_local_scan_preserves_state_and_marks_new_not_checked(tmp_path: Path):
    loras = tmp_path / "loras"
    loras.mkdir()
    (loras / "local.safetensors").write_bytes(b"local-bytes")
    sha = sha256_bytes(b"local-bytes")
    res1 = resolve_models([_usage("local")], {}, {}, _ctx(tmp_path, [loras]))
    assert res1.models[0].local_status == "present"
    res2 = resolve_models(
        [_usage("local"), _usage("brand-new", order=1)],
        res1.state_models,
        res1.aliases,
        _ctx(tmp_path, [], scan_available=False),
    )
    by_marker = {m.marker: m for m in res2.models}
    assert by_marker["local"].local_status == "present"
    assert by_marker["local"].sha256 == sha
    assert by_marker["local"].local_filename == "local.safetensors"
    assert by_marker["brand-new"].local_status == "not_checked"
    assert by_marker["brand-new"].sha256 is None


def test_same_name_conflict_not_guessed_and_override(tmp_path: Path):
    loras = tmp_path / "loras"
    (loras / "a").mkdir(parents=True)
    (loras / "b").mkdir(parents=True)
    (loras / "a" / "clash.safetensors").write_bytes(b"one")
    (loras / "b" / "clash.safetensors").write_bytes(b"two")
    res = resolve_models([_usage("clash")], {}, {}, _ctx(tmp_path, [loras]))
    model = res.models[0]
    assert model.local_status == "not_checked"
    assert model.sha256 is None and model.local_filename is None
    assert any(i["code"] == "LOCAL_MODEL_NAME_CONFLICT" for i in res.issues)
    overridden = resolve_models(
        [_usage("clash")],
        {},
        {},
        _ctx(tmp_path, [loras], overrides={"clash": "clash.safetensors"}),
    )
    assert any(i["code"] == "LOCAL_MODEL_NAME_CONFLICT" for i in overridden.issues)

    loras2 = tmp_path / "loras2"
    loras2.mkdir()
    (loras2 / "My_Lora.safetensors").write_bytes(b"x1")
    (loras2 / "my-lora.safetensors").write_bytes(b"x2")
    res2 = resolve_models([_usage("my_lora")], {}, {}, _ctx(tmp_path, [loras2]))
    assert any(i["code"] == "LOCAL_MODEL_NAME_CONFLICT" for i in res2.issues)
    res3 = resolve_models(
        [_usage("my_lora")],
        {},
        {},
        _ctx(tmp_path, [loras2], overrides={"my_lora": "my-lora.safetensors"}),
    )
    assert res3.models[0].local_status == "present"
    assert res3.models[0].local_filename == "my-lora.safetensors"
    assert res3.models[0].sha256 == sha256_bytes(b"x2")


def test_usage_records_sorted_multi_image(tmp_path: Path):
    loras = tmp_path / "loras"
    loras.mkdir()
    (loras / "multi.safetensors").write_bytes(b"multi")
    usages = [
        _usage("multi", uid="900000000002", aid="1000002", image="img_b", order=1, sm=0.4, sc=0.6),
        _usage("multi", uid="900000000001", aid="1000001", image="img_a", order=0, sm=0.8, sc=0.8),
        _usage("multi", uid="900000000001", aid="1000001", image="img_a", order=1, sm=0.5, sc=0.5),
    ]
    res = resolve_models(usages, {}, {}, _ctx(tmp_path, [loras]))
    recs = res.models[0].usages
    assert [(r.author_uid, r.article_id, r.image_id) for r in recs] == [
        ("900000000001", "1000001", "img_a"),
        ("900000000001", "1000001", "img_a"),
        ("900000000002", "1000002", "img_b"),
    ]
    assert [(r.strength_model, r.strength_clip) for r in recs] == [
        (0.8, 0.8),
        (0.5, 0.5),
        (0.4, 0.6),
    ]
