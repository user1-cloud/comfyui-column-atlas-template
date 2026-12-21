from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class GraphNode:
    node_id: str
    class_type: str
    inputs: dict[str, Any] = field(default_factory=dict)
    mode: int = 0
    title: str | None = None


@dataclass
class NormalizedGraph:
    nodes: dict[str, GraphNode] = field(default_factory=dict)
    warnings: list[dict[str, str]] = field(default_factory=list)
    source_kind: str = "prompt"  # prompt | ui_workflow


OUTPUT_NODE_TYPES = {
    "SaveImage",
    "PreviewImage",
    "SaveAnimatedWEBP",
    "SaveAnimatedPNG",
    "SaveVideo",
    "VHS_VideoCombine",
    "SaveImageWebp",
    "PreviewAny",
    "SaveLatent",
}

DISABLED_MODES = {2, 4}  # 2 = muted, 4 = bypassed

# Best-effort widget order for common nodes when UI exports omit per-input widget metadata.
UI_WIDGET_NAMES: dict[str, list[str]] = {
    "CheckpointLoaderSimple": ["ckpt_name"],
    "VAELoader": ["vae_name"],
    "CLIPLoader": ["clip_name", "type", "device"],
    "DualCLIPLoader": ["clip_name1", "clip_name2", "type", "device"],
    "LoraLoader": ["lora_name", "strength_model", "strength_clip"],
    "LoraLoaderModelOnly": ["lora_name", "strength_model"],
    "CLIPTextEncode": ["text"],
    "EmptyLatentImage": ["width", "height", "batch_size"],
    "SaveImage": ["filename_prefix"],
    "UpscaleModelLoader": ["model_name"],
}


def is_link(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], (str, int))
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def link_target(value: Any) -> str | None:
    if is_link(value):
        return str(value[0])
    return None


def normalize_prompt_graph(prompt: dict[str, Any]) -> NormalizedGraph:
    graph = NormalizedGraph(source_kind="prompt")
    for raw_id, raw_node in prompt.items():
        node_id = str(raw_id)
        if not isinstance(raw_node, dict):
            graph.warnings.append({"code": "MALFORMED_NODE", "node_id": node_id})
            continue
        class_type = raw_node.get("class_type")
        inputs = raw_node.get("inputs")
        if not isinstance(class_type, str) or not class_type or not isinstance(inputs, dict):
            graph.warnings.append({"code": "MALFORMED_NODE", "node_id": node_id})
            continue
        mode = raw_node.get("mode", 0)
        mode_int = int(mode) if isinstance(mode, int) and not isinstance(mode, bool) else 0
        meta = raw_node.get("_meta") if isinstance(raw_node.get("_meta"), dict) else {}
        title = str(meta.get("title")) if meta.get("title") else None
        graph.nodes[node_id] = GraphNode(
            node_id=node_id, class_type=class_type, inputs=inputs, mode=mode_int, title=title
        )
    # Drop links that point to non-existent nodes and record them.
    for node in graph.nodes.values():
        for key, value in list(node.inputs.items()):
            target = link_target(value)
            if target is not None and target not in graph.nodes:
                graph.warnings.append(
                    {
                        "code": "MISSING_LINK_TARGET",
                        "node_id": node.node_id,
                        "input": key,
                        "target": target,
                    }
                )
    return graph


def normalize_ui_workflow(workflow: dict[str, Any]) -> NormalizedGraph:
    """Convert a ComfyUI UI workflow (nodes/links) into the normalized node graph."""
    graph = NormalizedGraph(source_kind="ui_workflow")
    raw_nodes = workflow.get("nodes")
    raw_links = workflow.get("links")
    if not isinstance(raw_nodes, list):
        graph.warnings.append({"code": "MALFORMED_WORKFLOW"})
        return graph
    link_origin: dict[int, tuple[str, int]] = {}
    if isinstance(raw_links, list):
        for link in raw_links:
            if isinstance(link, list) and len(link) >= 5:
                link_id, origin_id, origin_slot = link[0], link[1], link[2]
                if isinstance(link_id, int):
                    link_origin[link_id] = (
                        str(origin_id),
                        int(origin_slot) if isinstance(origin_slot, int) else 0,
                    )
            elif isinstance(link, dict):
                link_id = link.get("id")
                if isinstance(link_id, int) and link.get("origin_id") is not None:
                    link_origin[link_id] = (
                        str(link.get("origin_id")),
                        int(link.get("origin_slot", 0) or 0),
                    )

    seen_ids: set[str] = set()
    for raw in raw_nodes:
        if not isinstance(raw, dict):
            continue
        node_id = str(raw.get("id")) if raw.get("id") is not None else ""
        class_type = raw.get("type")
        if not node_id or not isinstance(class_type, str) or not class_type:
            graph.warnings.append({"code": "MALFORMED_NODE", "node_id": node_id or "?"})
            continue
        if node_id in seen_ids:
            graph.warnings.append({"code": "DUPLICATE_NODE_ID", "node_id": node_id})
            continue
        seen_ids.add(node_id)
        inputs: dict[str, Any] = {}
        raw_inputs = raw.get("inputs")
        widget_values = raw.get("widgets_values")
        if isinstance(raw_inputs, list):
            for item in raw_inputs:
                if not isinstance(item, dict):
                    continue
                name = item.get("name")
                if not isinstance(name, str):
                    continue
                link_id = item.get("link")
                if isinstance(link_id, int) and link_id in link_origin:
                    origin_id, origin_slot = link_origin[link_id]
                    inputs[name] = [origin_id, origin_slot]
        # Best-effort mapping of widget values onto named widget inputs.
        if isinstance(raw_inputs, list) and isinstance(widget_values, list):
            widget_names: list[str] = []
            for item in raw_inputs:
                if not isinstance(item, dict):
                    continue
                if item.get("link") is None and isinstance(item.get("widget"), dict):
                    name = item.get("name") or item["widget"].get("name")
                    if isinstance(name, str):
                        widget_names.append(name)
            if not widget_names:
                # UI exports without "widget" metadata: use unlinked input names in order,
                # then fall back to known widget orders for common loader/sampler nodes.
                widget_names = [
                    str(item.get("name"))
                    for item in raw_inputs
                    if isinstance(item, dict)
                    and item.get("link") is None
                    and isinstance(item.get("name"), str)
                ]
            if not widget_names:
                widget_names = list(UI_WIDGET_NAMES.get(class_type, []))
            for name, value in zip(widget_names, widget_values, strict=False):
                if name not in inputs:
                    inputs[name] = value
        elif isinstance(widget_values, dict):
            for name, value in widget_values.items():
                inputs.setdefault(str(name), value)
        mode = raw.get("mode", 0)
        graph.nodes[node_id] = GraphNode(
            node_id=node_id,
            class_type=class_type,
            inputs=inputs,
            mode=int(mode) if isinstance(mode, int) and not isinstance(mode, bool) else 0,
            title=str(raw.get("title")) if raw.get("title") else None,
        )
    for node in graph.nodes.values():
        for key, value in list(node.inputs.items()):
            target = link_target(value)
            if target is not None and target not in graph.nodes:
                graph.warnings.append(
                    {
                        "code": "MISSING_LINK_TARGET",
                        "node_id": node.node_id,
                        "input": key,
                        "target": target,
                    }
                )
    return graph


def normalize_workflow(
    prompt: dict[str, Any] | None, workflow: dict[str, Any] | None = None
) -> NormalizedGraph:
    if isinstance(prompt, dict) and prompt:
        return normalize_prompt_graph(prompt)
    if isinstance(workflow, dict) and workflow:
        return normalize_ui_workflow(workflow)
    return NormalizedGraph()


def _node_sort_key(node_id: str) -> tuple[int, int, str]:
    try:
        return (0, int(node_id), node_id)
    except ValueError:
        return (1, 0, node_id)


def active_nodes(graph: NormalizedGraph) -> set[str]:
    """Nodes reachable backwards from enabled output (sink) nodes."""
    consumers: dict[str, set[str]] = {nid: set() for nid in graph.nodes}
    for node in graph.nodes.values():
        if node.mode in DISABLED_MODES:
            continue
        for value in node.inputs.values():
            target = link_target(value)
            if target is not None and target in graph.nodes:
                consumers[target].add(node.node_id)

    roots = [
        nid
        for nid, node in graph.nodes.items()
        if node.mode not in DISABLED_MODES and node.class_type in OUTPUT_NODE_TYPES
    ]
    if not roots:
        roots = [
            nid
            for nid, node in graph.nodes.items()
            if node.mode not in DISABLED_MODES and not consumers.get(nid)
        ]
    roots.sort(key=_node_sort_key)

    active: set[str] = set()
    stack = list(roots)
    while stack:
        nid = stack.pop()
        if nid in active:
            continue
        node = graph.nodes.get(nid)
        if node is None or node.mode in DISABLED_MODES:
            continue
        active.add(nid)
        for value in node.inputs.values():
            target = link_target(value)
            if target is not None and target not in active:
                stack.append(target)
    return active


def execution_order(graph: NormalizedGraph, active: set[str] | None = None) -> list[str]:
    active_set = active_nodes(graph) if active is None else active
    order: list[str] = []
    visited: set[str] = set()

    def visit(nid: str) -> None:
        if nid in visited or nid not in active_set or nid not in graph.nodes:
            return
        visited.add(nid)
        node = graph.nodes[nid]
        deps = sorted(
            {link_target(v) for v in node.inputs.values() if link_target(v) in active_set},
            key=_node_sort_key,
        )
        for dep in deps:
            if dep is not None:
                visit(dep)
        order.append(nid)

    for nid in sorted(active_set, key=_node_sort_key):
        visit(nid)
    return order
