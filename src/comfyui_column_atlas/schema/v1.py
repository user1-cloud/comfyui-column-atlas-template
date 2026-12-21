from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from comfyui_column_atlas import SCHEMA_VERSION

LocalStatus = Literal["present", "missing", "not_checked"]
CivitaiStatus = Literal["exact", "derived", "unmatched", "not_checked", "query_failed"]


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
    source_node_id: str


class LoraUsageModel(SchemaModel):
    model_key: str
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
    original_url: str
    width: int | None = None
    height: int | None = None
    has_workflow: bool = False
    parse_status: str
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
    published_at: str | None = None
    updated_at: str | None = None
    cover_image_id: str | None = None
    workflow_image_count: int = 0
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
    workflow_image_count: int = 0
    image_count: int = 0
    thumbnail: DerivativeInfo | None = None
    preview: DerivativeInfo | None = None


class ArticlesIndexFile(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    articles: list[ArticleSummary] = Field(default_factory=list)


class CivitaiInfoModel(SchemaModel):
    model_name: str
    version_name: str
    model_url: str
    version_url: str
    base_model: str | None = None


class LoraUsageRecord(SchemaModel):
    author_uid: str
    article_id: str
    image_id: str
    strength_model: float | None = None
    strength_clip: float | None = None


class ModelRecord(SchemaModel):
    model_key: str
    kind: Literal["lora"] = "lora"
    marker: str
    local_filename: str | None = None
    sha256: str | None = None
    local_status: LocalStatus = "not_checked"
    civitai_status: CivitaiStatus = "not_checked"
    civitai: CivitaiInfoModel | None = None
    usages: list[LoraUsageRecord] = Field(default_factory=list)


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


class Issue(SchemaModel):
    scope: str  # config | uid | article | image | model
    code: str
    retryable: bool = False
    author_uid: str | None = None
    article_id: str | None = None
    image_id: str | None = None
    model_key: str | None = None


class ReportCounts(SchemaModel):
    articles_published: int = 0
    articles_excluded_without_workflow: int = 0
    images_total: int = 0
    images_failed: int = 0
    models_total: int = 0
    models_not_checked: int = 0


class Report(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    status: Literal["complete", "partial", "degraded", "failed"]
    counts: ReportCounts = Field(default_factory=ReportCounts)
    issues: list[Issue] = Field(default_factory=list)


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
    report: str = "report.json"
    search: dict[str, str] = Field(default_factory=dict)
    article_files: list[str] = Field(default_factory=list)


class Manifest(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    site: ManifestSite
    counts: ReportCounts
    files: ManifestFiles


class BuildInfo(SchemaModel):
    generated_at: str
    template_version: str
    schema_version: str = SCHEMA_VERSION
