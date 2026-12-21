from __future__ import annotations

import json
from pathlib import Path

from conftest import make_comfy_prompt, make_png

from comfyui_column_atlas.metadata.images import extract_image_metadata
from comfyui_column_atlas.metadata.loras import extract_loras
from comfyui_column_atlas.metadata.prompts import extract_prompts
from comfyui_column_atlas.metadata.workflow import (
    normalize_prompt_graph,
    normalize_ui_workflow,
    normalize_workflow,
)


def test_png_prompt_and_workflow_extracted(tmp_path: Path):
    prompt = make_comfy_prompt()
    path = tmp_path / "ok.png"
    make_png(path, prompt=prompt, workflow={"nodes": [], "links": []})
    meta = extract_image_metadata(path)
    assert meta.status == "ok"
    assert meta.format == "PNG"
    assert meta.prompt == prompt
    assert meta.workflow == {"nodes": [], "links": []}


def test_no_prompt_metadata(tmp_path: Path):
    path = tmp_path / "plain.png"
    make_png(path)
    meta = extract_image_metadata(path)
    assert meta.status == "no_workflow"
    assert meta.error_code == "NO_WORKFLOW_METADATA"


def test_only_ui_workflow_is_not_prompt(tmp_path: Path):
    path = tmp_path / "ui.png"
    make_png(path, workflow={"nodes": [{"id": 1, "type": "KSampler"}], "links": []})
    meta = extract_image_metadata(path)
    assert meta.status == "no_workflow"
    assert any(w["code"] == "ONLY_UI_WORKFLOW" for w in meta.warnings)


def test_malformed_prompt_json(tmp_path: Path):
    path = tmp_path / "bad.png"
    make_png(path, prompt="{not valid json")
    meta = extract_image_metadata(path)
    assert meta.status == "malformed"
    assert meta.error_code == "MALFORMED_PROMPT_JSON"


def test_json_envelope_prompt(tmp_path: Path):
    path = tmp_path / "envelope.png"
    envelope = {"prompt": make_comfy_prompt(), "workflow": {"nodes": []}}
    make_png(path, extra_text={"comfy": json.dumps(envelope)})
    meta = extract_image_metadata(path)
    assert meta.status == "ok"
    assert meta.prompt is not None and "10" in meta.prompt


def test_jpeg_comment_adapter(tmp_path: Path):
    path = tmp_path / "image.jpg"
    prompt = make_comfy_prompt()
    make_png(path, prompt=prompt, fmt="JPEG")
    meta = extract_image_metadata(path)
    assert meta.status == "ok"
    assert meta.format == "JPEG"
    assert meta.prompt == prompt


def test_webp_adapter_without_workflow(tmp_path: Path):
    path = tmp_path / "image.webp"
    make_png(path, fmt="WEBP")
    meta = extract_image_metadata(path)
    assert meta.status == "no_workflow"
    assert meta.format == "WEBP"


def test_corrupt_image():
    meta = extract_image_metadata(b"not an image at all")
    assert meta.status == "corrupt"
    assert meta.error_code == "CORRUPT_IMAGE"


def test_prompt_extraction_positive_and_negative():
    graph = normalize_workflow(make_comfy_prompt(positive="hello", negative="world"))
    prompts = extract_prompts(graph)
    assert [(p.role, p.text) for p in prompts] == [("positive", "hello"), ("negative", "world")]
    assert {p.source_node_id for p in prompts} == {"10", "11"}


def test_multi_branch_multiple_text_encoders():
    graph = normalize_workflow(make_comfy_prompt(extra_positive_node="extra branch"))
    prompts = extract_prompts(graph)
    positives = [p for p in prompts if p.role == "positive"]
    assert {p.text for p in positives} == {"synthetic positive prompt", "extra branch"}
    # entries stay separate, never concatenated
    assert all("extra branch" not in p.text or p.text == "extra branch" for p in positives)


def test_unconnected_and_disabled_text_nodes_ignored():
    prompt = make_comfy_prompt()
    prompt["92"] = {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": "unconnected text", "clip": ["2", 0]},
    }
    prompt["93"] = {
        "class_type": "CLIPTextEncode",
        "mode": 4,
        "inputs": {"text": "disabled text", "clip": ["2", 0]},
    }
    graph = normalize_workflow(prompt)
    texts = [p.text for p in extract_prompts(graph)]
    assert "unconnected text" not in texts
    assert "disabled text" not in texts
    assert "synthetic positive prompt" in texts


def test_malformed_nodes_and_missing_links_warn():
    prompt = make_comfy_prompt()
    prompt["95"] = "not-a-node"
    prompt["96"] = {"inputs": {"x": ["1", 0]}}
    prompt["60"]["inputs"]["images"] = ["777", 0]
    graph = normalize_prompt_graph(prompt)
    codes = [w["code"] for w in graph.warnings]
    assert "MALFORMED_NODE" in codes
    assert any(
        w["code"] == "MISSING_LINK_TARGET" and w.get("target") == "777" for w in graph.warnings
    )
    assert any(w["code"] == "MALFORMED_NODE" and w.get("node_id") == "96" for w in graph.warnings)
    assert "60" in graph.nodes


def test_ui_workflow_normalization_and_duplicate_nodes():
    workflow = {
        "nodes": [
            {
                "id": 1,
                "type": "CheckpointLoaderSimple",
                "mode": 0,
                "widgets_values": ["synthetic.safetensors"],
                "inputs": [],
            },
            {"id": 1, "type": "KSampler", "inputs": []},
            {
                "id": 2,
                "type": "KSampler",
                "mode": 0,
                "inputs": [
                    {"name": "model", "type": "MODEL", "link": 7},
                    {"name": "seed", "type": "INT", "link": None, "widget": {"name": "seed"}},
                ],
                "widgets_values": [123],
            },
        ],
        "links": [[7, 1, 0, 2, 0, "MODEL"]],
    }
    graph = normalize_ui_workflow(workflow)
    assert any(w["code"] == "DUPLICATE_NODE_ID" for w in graph.warnings)
    node2 = graph.nodes["2"]
    assert node2.inputs["model"] == ["1", 0]
    assert node2.inputs["seed"] == 123
    assert graph.nodes["1"].inputs["ckpt_name"] == "synthetic.safetensors"


def test_lora_extraction_rules():
    prompt = make_comfy_prompt(
        loras=[
            ("subdir/synthetic-lora.safetensors", 0.8, 0.8),
            ("other-lora.safetensors", 0.5, 0.3),
        ],
        model_only_loras=[("model-only.safetensors", 0.9)],
        disabled_lora="disabled-lora.safetensors",
        disconnected_lora="disconnected-lora.safetensors",
        power_loras={
            "lora_1": {
                "on": True,
                "lora": "power-on.safetensors",
                "strength": 0.7,
                "strengthTwo": 0.4,
            },
            "lora_2": {"on": False, "lora": "power-off.safetensors", "strength": 1.0},
        },
        upscaler="synthetic-upscaler.pth",
    )
    graph = normalize_workflow(prompt)
    res = extract_loras(graph)
    markers = [u.marker for u in res.usages]
    assert "synthetic-lora" in markers and "other-lora" in markers
    assert "model-only" in markers and "power-on" in markers
    assert "disabled-lora" not in markers
    assert "disconnected-lora" not in markers
    assert "power-off" not in markers
    assert [u.stack_order for u in res.usages] == list(range(len(res.usages)))
    by_marker = {u.marker: u for u in res.usages}
    assert by_marker["synthetic-lora"].strength_model == 0.8
    assert by_marker["synthetic-lora"].strength_clip == 0.8
    assert by_marker["other-lora"].strength_model == 0.5
    assert by_marker["other-lora"].strength_clip == 0.3
    assert by_marker["model-only"].strength_clip is None
    assert by_marker["power-on"].strength_model == 0.7
    assert by_marker["power-on"].strength_clip == 0.4
    # order follows execution chain
    assert (
        markers.index("synthetic-lora") < markers.index("other-lora") < markers.index("model-only")
    )


def test_cr_lora_stack_extraction():
    prompt = {
        "1": {
            "class_type": "CR LoRA Stack",
            "inputs": {
                "lora_stack": None,
                "switch_1": "On",
                "lora_name_1": "dir/cr-on.safetensors",
                "model_weight_1": 0.8,
                "clip_weight_1": 0.6,
                "switch_2": "Off",
                "lora_name_2": "cr-off.safetensors",
                "model_weight_2": 1.0,
                "clip_weight_2": 1.0,
                "switch_3": "On",
                "lora_name_3": "None",
                "model_weight_3": 1.0,
                "clip_weight_3": 1.0,
            },
        },
        "2": {"class_type": "CR Apply LoRA Stack", "inputs": {"lora_stack": ["1", 0]}},
        "3": {"class_type": "SaveImage", "inputs": {"images": ["2", 0]}},
    }
    res = extract_loras(normalize_workflow(prompt))
    assert [u.marker for u in res.usages] == ["cr-on"]
    assert res.usages[0].strength_model == 0.8
    assert res.usages[0].strength_clip == 0.6
    assert res.usages[0].stack_order == 0
    assert [u.marker for u in res.disabled] == ["cr-off"]


def test_duplicate_lora_references_kept_separately():
    prompt = make_comfy_prompt(
        loras=[("dup-lora.safetensors", 0.8, 0.8), ("dup-lora.safetensors", 0.4, 0.4)]
    )
    res = extract_loras(normalize_workflow(prompt))
    same = [u for u in res.usages if u.marker == "dup-lora"]
    assert len(same) == 2
    assert {u.strength_model for u in same} == {0.8, 0.4}
    assert len({u.stack_order for u in same}) == 2


def test_base_models_recorded_and_upscaler_excluded():
    prompt = make_comfy_prompt(upscaler="4x-UltraSharp.pth")
    res = extract_loras(normalize_workflow(prompt))
    kinds = {(b.kind, b.name) for b in res.base_models}
    assert ("checkpoint", "synthetic-checkpoint.safetensors") in kinds
    assert ("vae", "synthetic-vae.safetensors") in kinds
    assert ("text_encoder", "synthetic-clip.safetensors") in kinds
    assert all("UltraSharp" not in b.name for b in res.base_models)
