export interface DerivativeInfo {
  path: string;
  width: number;
  height: number;
}

export interface Derivatives {
  thumbnail: DerivativeInfo | null;
  preview: DerivativeInfo | null;
}

export interface PromptEntry {
  role: string;
  text: string;
  source_node_id: string;
}

export interface LoraUsage {
  model_key: string;
  marker: string;
  filename: string | null;
  sha256: string | null;
  enabled: boolean;
  stack_order: number;
  strength_model: number | null;
  strength_clip: number | null;
  source_node_id: string;
}

export interface BaseModelEntry {
  kind: string;
  name: string;
}

export interface ImageEntry {
  image_id: string;
  ordinal: number;
  original_url: string;
  width: number | null;
  height: number | null;
  derivatives: Derivatives | null;
  prompt_entries: PromptEntry[];
  lora_usages: LoraUsage[];
  base_models: BaseModelEntry[];
}

export interface ArticleSummary {
  article_id: string;
  author_uid: string;
  title: string;
  url: string;
  published_at: string | null;
  updated_at: string | null;
  cover_image_id: string | null;
  image_count: number;
  thumbnail: DerivativeInfo | null;
  preview: DerivativeInfo | null;
  has_workflow: boolean;
  workflow_image_count: number;
}

export interface ArticleDetail {
  schema_version: string;
  article_id: string;
  author_uid: string;
  author_name?: string;
  title: string;
  url: string;
  opus_id?: string | null;
  published_at: string | null;
  updated_at: string | null;
  cover_image_id: string | null;
  image_count: number;
  images: ImageEntry[];
}

export interface Author {
  uid: string;
  name: string;
  profile_url: string;
  avatar_url: string | null;
}

export interface ModelUsage {
  author_uid: string;
  article_id: string;
  image_id: string;
  stack_order: number;
  strength_model: number | null;
  strength_clip: number | null;
  source_node_id?: string;
}

export interface ModelRecord {
  model_key: string;
  kind: string;
  marker: string;
  filename: string | null;
  sha256: string | null;
  usages: ModelUsage[];
}

export interface ManifestCounts {
  articles: number;
  images: number;
  models: number;
  authors: number;
}

export interface ManifestSite {
  default_locale: string;
  locales: string[];
  base: string;
  title: string;
  description: string;
}

export interface Manifest {
  schema_version: string;
  site: ManifestSite;
  counts: ManifestCounts;
  files: {
    search: Record<string, string>;
    article_files: string[];
  };
}

export interface AuthorsFile {
  schema_version: string;
  authors: Author[];
}

export interface ArticlesIndexFile {
  schema_version: string;
  articles: ArticleSummary[];
}

export interface ModelsIndexFile {
  schema_version: string;
  models: ModelRecord[];
}

export interface SearchDocument {
  id: string;
  title: string;
  author: string;
  text: string;
  models: string[];
  author_uid: string;
  article_id: string;
  published_at: string | null;
  thumbnail_path: string | null;
}

export interface SearchFile {
  schema_version: string;
  locale: string;
  documents: SearchDocument[];
}

export interface BuildInfo {
  schema_version: string;
  generated_at: string;
  template_version: string;
}

export interface AtlasArticleCard extends ArticleSummary {
  author_name: string;
  author_profile_url: string;
}

export interface ModelUsageRow extends ModelUsage {
  author_name: string;
  article_title: string;
  image_ordinal: number | null;
}

export interface ModelRow extends Omit<ModelRecord, 'usages'> {
  usages: ModelUsageRow[];
}

export interface ModelMini {
  model_key: string;
  marker: string;
  filename: string | null;
  sha256: string | null;
}