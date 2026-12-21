/** Pure client-side filter logic shared by islands and tests. */
import type {
  AtlasArticleCard,
  ModelRecord,
  ModelRow,
} from '@/types/data';

export interface ArticleFilters {
  authorUid: string;
  query: string;
}

export function filterArticles(
  cards: AtlasArticleCard[],
  filters: ArticleFilters,
): AtlasArticleCard[] {
  const q = filters.query.trim().toLowerCase();
  return cards.filter((card) => {
    if (filters.authorUid && card.author_uid !== filters.authorUid) return false;
    if (!q) return true;
    const haystack = [card.title, card.author_name, card.author_uid, card.article_id]
      .join(' ')
      .toLowerCase();
    return haystack.includes(q);
  });
}

export interface ModelFilters {
  query: string;
  authorUid: string;
  localStatus: string;
  civitaiStatus: string;
  baseModel: string;
}

export const EMPTY_MODEL_FILTERS: ModelFilters = {
  query: '',
  authorUid: '',
  localStatus: '',
  civitaiStatus: '',
  baseModel: '',
};

export function modelMatchesQuery(model: ModelRecord | ModelRow, rawQuery: string): boolean {
  const q = rawQuery.trim().toLowerCase();
  if (!q) return true;
  const civitai = model.civitai;
  const parts: Array<string | null | undefined> = [
    model.model_key,
    model.marker,
    model.local_filename,
    model.sha256,
    civitai?.model_name,
    civitai?.version_name,
    civitai?.base_model,
  ];
  return parts.some((part) => typeof part === 'string' && part.toLowerCase().includes(q));
}

export function filterModels(models: ModelRow[], filters: ModelFilters): ModelRow[] {
  return models.filter((model) => {
    if (!modelMatchesQuery(model, filters.query)) return false;
    if (filters.authorUid && !model.usages.some((u) => u.author_uid === filters.authorUid)) {
      return false;
    }
    if (filters.localStatus && model.local_status !== filters.localStatus) return false;
    if (filters.civitaiStatus && model.civitai_status !== filters.civitaiStatus) return false;
    if (filters.baseModel && (model.base_model ?? '') !== filters.baseModel) return false;
    return true;
  });
}

export function collectBaseModels(models: ModelRow[]): string[] {
  const set = new Set<string>();
  for (const model of models) {
    if (model.base_model) set.add(model.base_model);
  }
  return [...set].sort((a, b) => a.localeCompare(b));
}

export function collectUsageAuthors(models: ModelRow[]): Array<{ uid: string; name: string }> {
  const map = new Map<string, string>();
  for (const model of models) {
    for (const usage of model.usages) {
      if (!map.has(usage.author_uid)) map.set(usage.author_uid, usage.author_name);
    }
  }
  return [...map.entries()]
    .map(([uid, name]) => ({ uid, name }))
    .sort((a, b) => a.uid.localeCompare(b.uid));
}