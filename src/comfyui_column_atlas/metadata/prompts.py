from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from comfyui_column_atlas.metadata.workflow import (
    NormalizedGraph,
    active_nodes,
    execution_order,
    link_target,
)

TEXT_KEYS = ("text", "prompt", "text_g", "text_l")
NEGATIVE_KEYS = ("negative_prompt", "negative", "negative_text")
DIRECT_TEXT_KEYS = ("text_0", "value", "string", "text", "prompt", "text_g", "text_l")
SKIP_UPSTREAM_KEYS = {
    "model",
    "clip",
    "vae",
    "image",
    "images",
    "latent",
    "latent_image",
    "samples",
    "control_net",
    "mask",
    "clip_vision",
    "style_model",
    "gligen",
    "upscale_model",
    "pixels",
    "audio",
    "video",
    "optional_positive",
    "optional_negative",
    "noise",
    "sigmas",
    "sampler",
    "guider",
}


@dataclass
class PromptEntry:
    role: str  # positive | negative
    text: str
    source_node_id: str


def _is_sampler(node_class: str, inputs: dict[str, object]) -> bool:
    lowered = node_class.lower()
    if "sampler" in lowered or "guider" in lowered:
        return True
    return "positive" in inputs and "negative" in inputs and "conditioning" in inputs


def _is_text_encoder(node_class: str, inputs: dict[str, object]) -> bool:
    lowered = node_class.lower()
    return (
        any(k in inputs and isinstance(inputs[k], str) for k in TEXT_KEYS)
        or "textencode" in lowered
    )


def _resolve_text_value(
    value: Any,
    graph: NormalizedGraph,
    active: set[str],
    visited: set[str],
) -> str | None:
    """Resolve a widget value or a linked primitive/ShowText node into text."""
    if isinstance(value, str):
        return value
    target = link_target(value)
    if target is None or target in visited or target not in graph.nodes or target not in active:
        return None
    visited.add(target)
    node = graph.nodes[target]
    inputs = node.inputs
    for key in DIRECT_TEXT_KEYS:
        candidate = inputs.get(key)
        if isinstance(candidate, str):
            return candidate
    # pysssss StringFunction: concatenate linked primitive chunks if no composed widget exists.
    lowered = node.class_type.lower()
    if "stringfunction" in lowered or "stringconcat" in lowered or "textconcat" in lowered:
        parts: list[str] = []
        for key in ("text_a", "text_b", "text_c", "text_d", "text_e"):
            if key not in inputs:
                continue
            part = _resolve_text_value(inputs[key], graph, active, set(visited))
            if part:
                parts.append(part)
        if parts:
            return "".join(parts)
    for key in ("text", "prompt", "value", "string", "text_0"):
        if key in inputs:
            part = _resolve_text_value(inputs[key], graph, active, set(visited))
            if part:
                return part
    return None


def _texts_of(
    node_inputs: dict[str, object],
    role: str,
    graph: NormalizedGraph,
    active: set[str],
) -> list[str]:
    texts: list[str] = []
    keys = list(NEGATIVE_KEYS if role == "negative" else ()) + list(TEXT_KEYS)
    for key in keys:
        if key not in node_inputs:
            continue
        resolved = _resolve_text_value(node_inputs[key], graph, active, set())
        if resolved is None:
            continue
        stripped = resolved.strip()
        if not stripped:
            continue
        # Some Qwen/API nodes carry a JSON envelope with role-specific prompt fields.
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                role_key = "positive_prompt" if role == "positive" else "negative_prompt"
                picked = parsed.get(role_key)
                if isinstance(picked, str):
                    if picked.strip():
                        texts.append(picked)
                    continue
        texts.append(resolved)
    return texts


def _collect_role_texts(
    graph: NormalizedGraph, active: set[str], start_id: str, role: str, order_rank: dict[str, int]
) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    visited: set[str] = set()
    stack: list[str] = [start_id]
    while stack:
        nid = stack.pop()
        if nid in visited or nid not in active or nid not in graph.nodes:
            continue
        visited.add(nid)
        node = graph.nodes[nid]
        lowered = node.class_type.lower()
        if "zeroout" in lowered:
            continue
        if _is_text_encoder(node.class_type, node.inputs):
            for text in _texts_of(node.inputs, role, graph, active):
                found.append((nid, text))
            # Still walk through nested encoders, but skip clip/model links.
        upstream: list[tuple[int, str, str]] = []
        for key, value in node.inputs.items():
            target = link_target(value)
            if target is None:
                continue
            key_lower = key.lower()
            if "positive" in node.inputs and "negative" in node.inputs:
                # If the node exposes explicit role inputs, only follow the matching one.
                if key_lower not in (role, f"{role}_prompt", f"{role}_conditioning"):
                    continue
            elif key_lower in SKIP_UPSTREAM_KEYS:
                continue
            upstream.append((order_rank.get(target, 10**9), key, target))
        # Traverse in deterministic execution order (reversed for stack popping).
        for _, _key, target in sorted(upstream, reverse=True):
            if target not in visited:
                stack.append(target)
    found.sort(key=lambda item: order_rank.get(item[0], 10**9))
    return found


def extract_prompts(graph: NormalizedGraph) -> list[PromptEntry]:
    active = active_nodes(graph)
    if not active:
        return []
    order = execution_order(graph, active)
    rank = {nid: i for i, nid in enumerate(order)}
    entries: list[PromptEntry] = []
    seen: set[tuple[str, str, str]] = set()
    samplers = [
        nid for nid in order if _is_sampler(graph.nodes[nid].class_type, graph.nodes[nid].inputs)
    ]
    for nid in samplers:
        node = graph.nodes[nid]
        for role in ("positive", "negative"):
            value = node.inputs.get(role)
            target = link_target(value)
            if target is None:
                continue
            for source_id, text in _collect_role_texts(graph, active, target, role, rank):
                key = (role, source_id, text)
                if key in seen:
                    continue
                seen.add(key)
                entries.append(PromptEntry(role=role, text=text, source_node_id=source_id))
    return entries
