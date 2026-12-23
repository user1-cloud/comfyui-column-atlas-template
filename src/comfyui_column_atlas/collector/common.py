from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from comfyui_column_atlas.models.hashing import sha256_bytes, sha256_text
from comfyui_column_atlas.schema.v2 import ArticleDetail, ImageEntry
from comfyui_column_atlas.site.store import ColumnStore


@dataclass
class CollectedImage:
    url: str
    width: int | None = None
    height: int | None = None
    sha256: str | None = None  # set when the original bytes are available locally


@dataclass
class CollectorReport:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    images_downloaded: int = 0
    images_reused: int = 0
    images_skipped: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def changed(self) -> list[str]:
        return [*self.added, *self.updated]

    def to_dict(self) -> dict[str, Any]:
        return {
            "added": list(self.added),
            "updated": list(self.updated),
            "unchanged_count": len(self.unchanged),
            "images_downloaded": self.images_downloaded,
            "images_reused": self.images_reused,
            "images_skipped": self.images_skipped,
            "errors": list(self.errors),
        }


def _image_id_for(collected: CollectedImage) -> str:
    if collected.sha256:
        return f"img_{collected.sha256[:12]}"
    return f"img_{sha256_text(collected.url)[:12]}"


def upsert_column(
    *,
    store: ColumnStore,
    uid: str,
    author_name: str,
    article_id: str,
    title: str,
    url: str,
    published_at: str | None,
    updated_at: str | None,
    images: list[CollectedImage],
    opus_id: str | None = None,
) -> str:
    """Create or update a column record, keeping parsed data of unchanged images.

    Returns ``"added"``, ``"updated"`` or ``"unchanged"``.
    """
    if author_name:
        store.upsert_author(uid, author_name)

    prior = store.load_column(uid, article_id)
    if not opus_id and prior is not None:
        opus_id = prior.opus_id
    prior_by_url: dict[str, ImageEntry] = {}
    if prior is not None:
        for image in prior.images:
            if image.original_url:
                prior_by_url[image.original_url] = image

    used_ids: set[str] = set()
    new_images: list[ImageEntry] = []
    for ordinal, item in enumerate(images):
        old = prior_by_url.get(item.url)
        if old is not None:
            image_id = old.image_id
            if image_id in used_ids:
                image_id = _image_id_for(item)
        else:
            image_id = _image_id_for(item)
        base_id = image_id
        counter = 2
        while image_id in used_ids:
            image_id = f"{base_id}_{counter}"
            counter += 1
        used_ids.add(image_id)

        if old is not None:
            new_images.append(
                ImageEntry(
                    image_id=image_id,
                    ordinal=ordinal,
                    original_url=item.url,
                    width=item.width if item.width is not None else old.width,
                    height=item.height if item.height is not None else old.height,
                    derivatives=old.derivatives,
                    prompt_entries=list(old.prompt_entries),
                    lora_usages=list(old.lora_usages),
                    base_models=list(old.base_models),
                )
            )
        else:
            new_images.append(
                ImageEntry(
                    image_id=image_id,
                    ordinal=ordinal,
                    original_url=item.url,
                    width=item.width,
                    height=item.height,
                )
            )

    if prior is None:
        cover_image_id = new_images[0].image_id if new_images else None
        detail = ArticleDetail(
            article_id=str(article_id),
            author_uid=str(uid),
            title=title,
            url=url,
            opus_id=opus_id,
            published_at=published_at,
            updated_at=updated_at,
            cover_image_id=cover_image_id,
            image_count=len(new_images),
            images=new_images,
        )
        store.save_column(detail)
        return "added"

    old_dump = prior.model_dump(mode="json")
    # Preserve an existing cover choice when it still points at a present image.
    ids = {i.image_id for i in new_images}
    cover_image_id = (
        prior.cover_image_id
        if prior.cover_image_id in ids
        else (new_images[0].image_id if new_images else None)
    )
    detail = ArticleDetail(
        article_id=str(article_id),
        author_uid=str(uid),
        title=title,
        url=url,
        opus_id=opus_id,
        published_at=published_at,
        updated_at=updated_at,
        cover_image_id=cover_image_id,
        image_count=len(new_images),
        images=new_images,
    )
    if detail.model_dump(mode="json") == old_dump:
        return "unchanged"
    store.save_column(detail)
    return "updated"


def image_sha_from_bytes(data: bytes) -> str:
    return sha256_bytes(data)
