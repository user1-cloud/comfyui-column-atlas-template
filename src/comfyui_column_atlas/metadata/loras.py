from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from comfyui_column_atlas.metadata.workflow import (
    GraphNode,
    NormalizedGraph,
    active_nodes,
    execution_order,
)


def basename_any(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").split("/")[-1]


def marker_from_filename(filename: str) -> str:
    stem = basename_any(filename)
    stem = re.sub(r"\.(safetensors|ckpt|pt|pth|bin)$", "", stem, flags=re.IGNORECASE)
    return stem.strip()


def normalize_marker(marker: str) -> str:
    value = marker.strip().lower()
    value = re.sub(r"[\s_]+", "-", value)
    value = re.sub(r"-{2,}", "-", value)
    return value


def _to_float(value: Any, default: float | None = 1.0) -> float | None:
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        return default


@dataclass
class LoraUsage:
    marker: str
    normalized_marker: str
    strength_model: float | None
    strength_clip: float | None
    source_node_id: str
    enabled: bool = True
    stack_order: int = 0


@dataclass
class BaseModelRef:
    kind: str  # checkpoint | unet | vae | text_encoder
    name: str


@dataclass
class LoraExtractionResult:
    usages: list[LoraUsage] = field(default_factory=list)
    disabled: list[LoraUsage] = field(default_factory=list)
    base_models: list[BaseModelRef] = field(default_factory=list)


LORA_LOADER_CLASSES = {"loraloader", "loraloadermodelonly", "lora"}
POWER_LORA_SUBSTR = "powerlora"

CHECKPOINT_CLASSES = {
    "checkpointloadersimple",
    "checkpointloader",
    "imageonlycheckpointloader",
    "unetloader",
    "diffusionmodelloader",
    "checkpointloadernightly",
}
VAE_CLASSES = {"vaeloader"}
TEXT_ENCODER_CLASSES = {
    "cliploader",
    "dualcliploader",
    "triplecliploader",
    "quadruplecliploader",
    "cliploaderquad",
    "cliploadergguf",
    "cliploaderflux",
}


def _is_lora_loader(class_type: str) -> bool:
    lowered = class_type.lower()
    return lowered in LORA_LOADER_CLASSES or "lora" in lowered and "loader" in lowered


def _power_lora_entries(node: GraphNode) -> list[tuple[str, float | None, float | None, bool]]:
    entries: list[tuple[str, float | None, float | None, bool]] = []

    def natural_key(key: str) -> tuple[int, str]:
        m = re.search(r"(\d+)", key)
        return (int(m.group(1)) if m else 0, key)

    for key in sorted(node.inputs.keys(), key=natural_key):
        value = node.inputs[key]
        if not key.lower().startswith("lora"):
            continue
        if isinstance(value, dict):
            name = value.get("lora") or value.get("name") or value.get("lora_name")
            if not isinstance(name, str) or not name.strip():
                continue
            enabled = bool(value.get("on", value.get("enabled", True)))
            strength_model = _to_float(value.get("strength", value.get("strength_model")), 1.0)
            clip_raw = value.get("strengthTwo", value.get("strength_clip"))
            strength_clip = _to_float(clip_raw, 0.0) if clip_raw is not None else strength_model
            entries.append((name, strength_model, strength_clip, enabled))
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            for sub in value:
                if not isinstance(sub, dict):
                    continue
                name = sub.get("lora") or sub.get("name") or sub.get("lora_name")
                if not isinstance(name, str) or not name.strip():
                    continue
                enabled = bool(sub.get("on", sub.get("enabled", True)))
                strength_model = _to_float(sub.get("strength", sub.get("strength_model")), 1.0)
                clip_raw = sub.get("strengthTwo", sub.get("strength_clip"))
                strength_clip = _to_float(clip_raw, 0.0) if clip_raw is not None else strength_model
                entries.append((name, strength_model, strength_clip, enabled))
    return entries


def extract_loras(graph: NormalizedGraph) -> LoraExtractionResult:
    result = LoraExtractionResult()
    active = active_nodes(graph)
    order = execution_order(graph, active)
    rank = {nid: i for i, nid in enumerate(order)}

    raw_usages: list[LoraUsage] = []
    for nid in order:
        node = graph.nodes[nid]
        lowered = node.class_type.lower()
        if (
            POWER_LORA_SUBSTR in lowered
            or ("power lora loader" in lowered)
            or (lowered == "powerloraloader")
        ):
            for name, sm, sc, enabled in _power_lora_entries(node):
                marker = marker_from_filename(name)
                if not marker:
                    continue
                raw_usages.append(
                    LoraUsage(
                        marker=marker,
                        normalized_marker=normalize_marker(marker),
                        strength_model=sm,
                        strength_clip=sc,
                        source_node_id=nid,
                        enabled=enabled,
                    )
                )
            continue
        if not _is_lora_loader(node.class_type):
            continue
        lora_input = node.inputs.get("lora_name")
        if not isinstance(lora_input, str) or not lora_input.strip():
            # Some loaders use lora_name_1 style keys.
            for key, value in node.inputs.items():
                if key.lower().startswith("lora_name") and isinstance(value, str) and value.strip():
                    lora_input = value
                    break
        if not isinstance(lora_input, str) or not lora_input.strip():
            continue
        marker = marker_from_filename(lora_input)
        if not marker:
            continue
        sm = _to_float(node.inputs.get("strength_model"), 1.0)
        if "strength_clip" in node.inputs:
            sc = _to_float(node.inputs.get("strength_clip"), None)
        elif "modelonly" in lowered:
            sc = None
        else:
            sc = sm
        raw_usages.append(
            LoraUsage(
                marker=marker,
                normalized_marker=normalize_marker(marker),
                strength_model=sm,
                strength_clip=sc,
                source_node_id=nid,
                enabled=True,
            )
        )

    enabled_usages = sorted(
        (u for u in raw_usages if u.enabled),
        key=lambda u: (rank.get(u.source_node_id, 10**9), u.marker),
    )
    for index, usage in enumerate(enabled_usages):
        usage.stack_order = index
    result.usages = enabled_usages
    result.disabled = [u for u in raw_usages if not u.enabled]

    base_seen: set[tuple[str, str]] = set()

    def add_base(kind: str, name: Any) -> None:
        if not isinstance(name, str) or not name.strip():
            return
        clean = basename_any(name.strip())
        key = (kind, clean)
        if key not in base_seen:
            base_seen.add(key)
            result.base_models.append(BaseModelRef(kind=kind, name=clean))

    for nid in order:
        node = graph.nodes[nid]
        lowered = node.class_type.lower()
        if lowered in CHECKPOINT_CLASSES:
            if "ckpt_name" in node.inputs:
                add_base("checkpoint", node.inputs.get("ckpt_name"))
            elif "unet_name" in node.inputs:
                kind = "checkpoint" if "checkpoint" in lowered else "unet"
                add_base(kind, node.inputs.get("unet_name"))
            elif "model_name" in node.inputs:
                add_base("unet", node.inputs.get("model_name"))
        elif lowered in VAE_CLASSES:
            add_base("vae", node.inputs.get("vae_name"))
        elif lowered in TEXT_ENCODER_CLASSES or ("clip" in lowered and "loader" in lowered):
            for key in (
                "clip_name",
                "clip_name1",
                "clip_name2",
                "clip_name3",
                "clip_name4",
                "clip_name_g",
                "clip_name_l",
            ):
                if key in node.inputs:
                    add_base("text_encoder", node.inputs.get(key))
    return result
