import { describe, expect, it } from 'vitest';
import { buildSearchIndex, searchIds } from '@/lib/search';
import type { SearchDocument } from '@/types/data';

const documents: SearchDocument[] = [
  {
    id: '900000000001:1000001',
    title: 'Alpha Synthetic Column',
    author: 'Synthetic Author One',
    text: 'Alpha Synthetic Column Synthetic Author One alpha-lora synthetic prompt',
    models: ['alpha-lora'],
    author_uid: '900000000001',
    article_id: '1000001',
    published_at: '2000-01-01T00:00:00+08:00',
    thumbnail_path: 'media/thumb/img_aaa.webp',
  },
  {
    id: '900000000002:1000002',
    title: 'Beta Synthetic Column',
    author: 'Synthetic Author Two',
    text: 'Beta Synthetic Column beta-lora another prompt',
    models: ['beta-lora'],
    author_uid: '900000000002',
    article_id: '1000002',
    published_at: '2000-01-02T00:00:00+08:00',
    thumbnail_path: null,
  },
];

describe('client search index', () => {
  const index = buildSearchIndex(documents);

  it('returns null for an empty query (no restriction)', () => {
    expect(searchIds(index, '')).toBeNull();
    expect(searchIds(index, '   ')).toBeNull();
  });

  it('finds documents by title, prompt text and model name', () => {
    expect(searchIds(index, 'beta')).toEqual(['900000000002:1000002']);
    expect(searchIds(index, 'alpha-lora')).toContain('900000000001:1000001');
    expect(searchIds(index, 'another prompt')).toContain('900000000002:1000002');
  });

  it('supports prefix search and returns no ids for unmatched terms', () => {
    expect(searchIds(index, 'synth')).not.toHaveLength(0);
    expect(searchIds(index, 'zzzz-nothing')).toEqual([]);
  });
});