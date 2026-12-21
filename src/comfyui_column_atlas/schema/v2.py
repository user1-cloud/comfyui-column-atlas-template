"""Site database schema (v2).

The site database stores final, display-ready data only. It never records parse
status, errors, warnings or "missing/not checked" flags: when a value is not
available it is simply empty (``[]`` / ``None``).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from comfyui_column_atlas import SCHEMA_VERSION


class SchemaModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Author(SchemaModel):
    uid: str
    name: str
    profile_url: str
    avatar_url: str | None = None


class AuthorsFile(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    authors: list[Author] = Field(default_factory=list)


class DerivativeInfo(SchemaModel):
    path: str
    width: int
    height: int


class Derivatives(SchemaModel):
    thumbnail: DerivativeInfo | None = None
    preview: DerivativeInfo | None = None


class PromptEntryModel(SchemaModel):
    role: Literal["positive", "negative"]
    text: str
    source_node_id: str = ""


class LoraUsageModel(SchemaModel):
    """A LoRA usage together with everything known about the model itself."""

    model_key: str
    marker: str = ""
    filename: str | None = None
    sha256: str | None = None
    enabled: bool = True
    stack_order: int = 0
    strength_model: float | None = None
    strength_clip: float | None = None
    source_node_id: str = ""


class BaseModelEntry(SchemaModel):
    kind: str
    name: str


class ImageEntry(SchemaModel):
    image_id: str
    ordinal: int
    original_url: str = ""
    width: int | None = None
    height: int | None = None
    derivatives: Derivatives | None = None
    prompt_entries: list[PromptEntryModel] = Field(default_factory=list)
    lora_usages: list[LoraUsageModel] = Field(default_factory=list)
    base_models: list[BaseModelEntry] = Field(default_factory=list)


class ArticleDetail(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    article_id: str
    author_uid: str
    title: str
    url: str
    # Bilibili opus (图文动态) id. cv-backed columns and pure-opus columns both
    # carry it so the collector can tell them apart and avoid duplicates.
    opus_id: str | None = None
    published_at: str | None = None
    updated_at: str | None = None
    cover_image_id: str | None = None
    image_count: int = 0
    images: list[ImageEntry] = Field(default_factory=list)


class ArticleSummary(SchemaModel):
    article_id: str
    author_uid: str
    title: str
    url: str
    published_at: str | None = None
    updated_at: str | None = None
    cover_image_id: str | None = None
    image_count: int = 0
    thumbnail: DerivativeInfo | None = None
    preview: DerivativeInfo | None = None
    # Derived convenience flags for the home-page "with workflow" filter/display:
    # counts images that have prompt/LoRA/base-model data.
    has_workflow: bool = False
    workflow_image_count: int = 0


class ArticlesIndexFile(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    articles: list[ArticleSummary] = Field(default_factory=list)


class ModelUsageRecord(SchemaModel):
    author_uid: str
    article_id: str
    image_id: str
    stack_order: int = 0
    strength_model: float | None = None
    strength_clip: float | None = None
    source_node_id: str = ""


class ModelRecord(SchemaModel):
    model_key: str
    kind: Literal["lora"] = "lora"
    marker: str
    filename: str | None = None
    sha256: str | None = None
    usages: list[ModelUsageRecord] = Field(default_factory=list)


class ModelsIndexFile(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    models: list[ModelRecord] = Field(default_factory=list)


class SearchDocument(SchemaModel):
    id: str
    type: Literal["article"] = "article"
    title: str
    author: str
    text: str
    models: list[str] = Field(default_factory=list)
    author_uid: str
    article_id: str
    published_at: str | None = None
    thumbnail_path: str | None = None


class SearchFile(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    locale: str
    documents: list[SearchDocument] = Field(default_factory=list)


class ManifestCounts(SchemaModel):
    articles: int = 0
    images: int = 0
    models: int = 0
    authors: int = 0


class ManifestSite(SchemaModel):
    default_locale: str
    locales: list[str]
    base: str
    title: str
    description: str


class ManifestFiles(SchemaModel):
    authors: str = "authors.json"
    articles_index: str = "articles.index.json"
    models_index: str = "models.index.json"
    search: dict[str, str] = Field(default_factory=dict)
    article_files: list[str] = Field(default_factory=list)


class Manifest(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    site: ManifestSite
    counts: ManifestCounts
    files: ManifestFiles


class BuildInfo(SchemaModel):
    generated_at: str
    template_version: str
    schema_version: str = SCHEMA_VERSION
