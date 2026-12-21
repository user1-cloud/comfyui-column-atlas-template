"""Collector layer (layer 3): fetch the author's Bilibili columns and download originals.

The collector never parses workflow metadata. It records column metadata and the
image list in the site database and stores original bytes in the private
originals store, so the parser layer can pick them up by original URL.
"""

from comfyui_column_atlas.collector.archive import collect_archive
from comfyui_column_atlas.collector.bilibili import (
    BilibiliApi,
    BilibiliCollector,
    CollectorError,
    collect_bilibili,
    parse_article_detail,
    parse_dynamic_item,
    parse_opus_detail,
)
from comfyui_column_atlas.collector.common import (
    CollectedImage,
    CollectorReport,
    upsert_column,
)
from comfyui_column_atlas.collector.sync import (
    SyncResult,
    load_parse_state,
    pending_columns,
    run_sync,
    save_parse_state,
)

__all__ = [
    "BilibiliApi",
    "BilibiliCollector",
    "CollectedImage",
    "CollectorError",
    "CollectorReport",
    "SyncResult",
    "collect_archive",
    "collect_bilibili",
    "load_parse_state",
    "parse_article_detail",
    "parse_dynamic_item",
    "parse_opus_detail",
    "pending_columns",
    "run_sync",
    "save_parse_state",
    "upsert_column",
]
