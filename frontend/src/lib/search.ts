import MiniSearch from 'minisearch';
import type { SearchDocument } from '@/types/data';

export interface SearchIndex {
  engine: MiniSearch<Record<string, unknown>>;
}

export function buildSearchIndex(documents: SearchDocument[]): SearchIndex {
  const engine = new MiniSearch<Record<string, unknown>>({
    fields: ['title', 'author', 'text', 'models'],
    storeFields: ['id'],
    searchOptions: {
      boost: { title: 3, author: 2, models: 2 },
      prefix: true,
      fuzzy: 0.2,
      combineWith: 'OR',
    },
  });
  engine.addAll(
    documents.map((doc) => ({
      id: doc.id,
      title: doc.title,
      author: doc.author,
      text: doc.text,
      models: doc.models.join(' '),
    })),
  );
  return { engine };
}

/** Return ordered document ids for a query; empty query returns null (= no restriction). */
export function searchIds(index: SearchIndex | null, query: string): string[] | null {
  const q = query.trim();
  if (!q) return null;
  if (!index) return [];
  return index.engine.search(q).map((result) => String(result.id));
}