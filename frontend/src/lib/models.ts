import type {
  ArticleDetail,
  ArticleSummary,
  AtlasArticleCard,
  Author,
  ModelRecord,
  ModelRow,
  ModelUsageRow,
} from '@/types/data';

/** Attach author names and profile URLs to article summaries. */
export function buildArticleCards(
  summaries: ArticleSummary[],
  authors: Author[],
): AtlasArticleCard[] {
  const authorMap = new Map(authors.map((a) => [a.uid, a]));
  return summaries.map((summary) => {
    const author = authorMap.get(summary.author_uid);
    return {
      ...summary,
      author_name: author?.name ?? summary.author_uid,
      author_profile_url: author?.profile_url ?? `https://space.bilibili.com/${summary.author_uid}`,
    };
  });
}

export function countAuthors(cards: AtlasArticleCard[]): number {
  return new Set(cards.map((c) => c.author_uid)).size;
}

export function totalImages(cards: AtlasArticleCard[]): number {
  return cards.reduce((sum, card) => sum + card.image_count, 0);
}

const SHA256_RE = /^[0-9a-f]{64}$/i;

/** Whether a value is a complete SHA-256 hash usable by CivitAI's hash lookup. */
export function isSha256Hash(value: string | null | undefined): value is string {
  return typeof value === 'string' && SHA256_RE.test(value.trim());
}

/**
 * Build a best-effort CivitAI lookup URL.
 * Prefer the official model-version hash lookup when a full SHA-256 is known,
 * because local model names are often renamed. Only fall back to a name search
 * when no usable hash exists.
 */
export function buildCivitaiSearchUrl(marker: string, sha256?: string | null): string {
  if (isSha256Hash(sha256)) {
    return `https://civitai.com/api/v1/model-versions/by-hash/${sha256.trim().toLowerCase()}`;
  }
  const query = marker.replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim() || marker;
  return `https://civitai.com/search/models?query=${encodeURIComponent(query)}&sortBy=models_v9`;
}

interface ArticleLookupEntry {
  title: string;
  images: Map<string, number>;
}

export function buildArticleLookup(
  details: ArticleDetail[],
): Map<string, ArticleLookupEntry> {
  const map = new Map<string, ArticleLookupEntry>();
  for (const detail of details) {
    const images = new Map<string, number>();
    for (const image of detail.images) {
      images.set(image.image_id, image.ordinal);
    }
    map.set(`${detail.author_uid}:${detail.article_id}`, { title: detail.title, images });
  }
  return map;
}

/**
 * Reverse lookup: model -> usages -> column -> image -> weight.
 * Each usage row keeps its own weights so rows never drift between images.
 */
export function buildModelRows(
  models: ModelRecord[],
  details: ArticleDetail[],
  authors: Author[],
): ModelRow[] {
  const authorNames = new Map(authors.map((a) => [a.uid, a.name]));
  const articleLookup = buildArticleLookup(details);
  return models.map((model) => {
    const usages: ModelUsageRow[] = model.usages.map((usage) => {
      const key = `${usage.author_uid}:${usage.article_id}`;
      const article = articleLookup.get(key);
      return {
        ...usage,
        author_name: authorNames.get(usage.author_uid) ?? usage.author_uid,
        article_title: article?.title ?? usage.article_id,
        image_ordinal: article?.images.get(usage.image_id) ?? null,
      };
    });
    usages.sort((a, b) => {
      return (
        a.author_uid.localeCompare(b.author_uid) ||
        a.article_id.localeCompare(b.article_id) ||
        (a.image_ordinal ?? 0) - (b.image_ordinal ?? 0) ||
        a.stack_order - b.stack_order
      );
    });
    return {
      ...model,
      usages,
    };
  });
}