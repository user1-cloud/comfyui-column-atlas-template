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
  has_workflow: boolean;
  parse_status: string;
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
  workflow_image_count: number;
  image_count: number;
  thumbnail: DerivativeInfo | null;
  preview: DerivativeInfo | null;
}

export interface ArticleDetail {
  schema_version: string;
  article_id: string;
  author_uid: string;
  author_name?: string;
  title: string;
  url: string;
  published_at: string | null;
  updated_at: string | null;
  cover_image_id: string | null;
  workflow_image_count: number;
  image_count: number;
  images: ImageEntry[];
}

export interface Author {
  uid: string;
  name: string;
  profile_url: string;
  avatar_url: string | null;
}

export interface CivitaiInfo {
  model_name: string | null;
  version_name: string | null;
  model_url: string | null;
  version_url: string | null;
  base_model: string | null;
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
  local_filename: string | null;
  sha256: string | null;
  local_status: 'present' | 'missing' | 'not_checked';
  civitai_status: 'exact' | 'derived' | 'unmatched' | 'not_checked' | 'query_failed';
  civitai: CivitaiInfo | null;
  usages: ModelUsage[];
}

export interface ReportIssue {
  scope: string;
  code: string;
  retryable: boolean;
  author_uid?: string | null;
  article_id?: string | null;
  image_id?: string | null;
  model_key?: string | null;
}

export interface ReportCounts {
  articles_published: number;
  articles_excluded_without_workflow: number;
  images_total?: number;
  images_failed: number;
  models_total?: number;
  models_not_checked: number;
}

export interface Report {
  schema_version: string;
  status: 'complete' | 'partial' | 'degraded' | 'failed';
  counts: ReportCounts;
  issues: ReportIssue[];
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
  counts: ReportCounts;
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
  base_model: string | null;
}

export interface ModelMini {
  model_key: string;
  marker: string;
  local_status: ModelRecord['local_status'];
  civitai_status: ModelRecord['civitai_status'];
  local_filename: string | null;
  sha256: string | null;
  base_model: string | null;
  civitai_url: string | null;
  civitai_model_name: string | null;
}