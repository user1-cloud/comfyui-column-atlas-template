from __future__ import annotations

from dataclasses import dataclass

from comfyui_column_atlas.metadata.workflow import (
    NormalizedGraph,
    active_nodes,
    execution_order,
    link_target,
)

TEXT_KEYS = ("text", "prompt", "text_g", "text_l")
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


def _text_of(node_inputs: dict[str, object]) -> str | None:
    for key in TEXT_KEYS:
        value = node_inputs.get(key)
        if isinstance(value, str):
            return value
    return None


def _is_text_encoder(node_class: str, inputs: dict[str, object]) -> bool:
    lowered = node_class.lower()
    return (
        any(k in inputs and isinstance(inputs[k], str) for k in TEXT_KEYS)
        or "textencode" in lowered
    )


def _collect_role_texts(
    graph: NormalizedGraph, active: set[str], start_id: str, role: str, order_rank: dict[str, int]
) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    visited: set[str] = set()
    # (node_id, input_key_hint)
    stack: list[tuple[str, str | None]] = [(start_id, None)]
    while stack:
        nid, _hint = stack.pop()
        if nid in visited or nid not in active or nid not in graph.nodes:
            continue
        visited.add(nid)
        node = graph.nodes[nid]
        lowered = node.class_type.lower()
        if "zeroout" in lowered:
            continue
        if _is_text_encoder(node.class_type, node.inputs):
            text = _text_of(node.inputs)
            if text is not None:
                found.append((nid, text))
            # Still walk through nested encoders, but skip clip/model links.
        upstream: list[tuple[int, str, str]] = []
        for key, value in node.inputs.items():
            target = link_target(value)
            if target is None:
                continue
            key_lower = key.lower()
            if "positive" in node.inputs and "negative" in node.inputs:
                if key_lower != role:
                    continue
            elif key_lower in SKIP_UPSTREAM_KEYS:
                continue
            upstream.append((order_rank.get(target, 10**9), key, target))
        # Traverse in deterministic execution order (reversed for stack popping).
        for _, _key, target in sorted(upstream, reverse=True):
            if target not in visited:
                stack.append((target, None))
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
