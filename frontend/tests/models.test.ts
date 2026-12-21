import { describe, expect, it } from 'vitest';
import { filterArticles, filterModels, collectBaseModels, collectUsageAuthors } from '@/lib/filter';
import { buildArticleCards, buildModelRows, countAuthors, totalWorkflowImages } from '@/lib/models';
import {
  authorsFixture,
  detailsFixture,
  modelsFixture,
  summariesFixture,
} from './fixtures';

const cards = buildArticleCards(summariesFixture, authorsFixture);
const rows = buildModelRows(modelsFixture, detailsFixture, authorsFixture);

describe('article data transformation', () => {
  it('supports multiple UIDs and attaches author names', () => {
    expect(cards).toHaveLength(2);
    expect(cards.map((c) => c.author_name)).toEqual(['Synthetic Author One', 'Synthetic Author Two']);
    expect(countAuthors(cards)).toBe(2);
    expect(totalWorkflowImages(cards)).toBe(2);
    expect(cards[0].author_profile_url).toContain('900000000001');
  });

  it('filters by author, keyword and their combination', () => {
    expect(filterArticles(cards, { authorUid: '900000000001', query: '' })).toHaveLength(1);
    expect(filterArticles(cards, { authorUid: '', query: 'beta' }).map((c) => c.article_id)).toEqual(['1000002']);
    expect(filterArticles(cards, { authorUid: '900000000001', query: 'beta' })).toEqual([]);
    expect(filterArticles(cards, { authorUid: '', query: '  ' })).toHaveLength(2);
  });
});

describe('model reverse lookup and filters', () => {
  it('maps models to articles, images and weights per usage', () => {
    const alpha = rows.find((m) => m.model_key === 'lora_sha256_aaa')!;
    expect(alpha.base_model).toBe('SDXL');
    expect(alpha.usages).toHaveLength(2);
    expect(alpha.usages.map((u) => u.article_title)).toEqual([
      'Alpha Synthetic Column',
      'Beta Synthetic Column',
    ]);
    expect(alpha.usages.map((u) => u.image_ordinal)).toEqual([0, 0]);
    expect(alpha.usages.map((u) => [u.strength_model, u.strength_clip])).toEqual([
      [0.8, 0.8],
      [0.5, 0.5],
    ]);
  });

  it('does not mix weights between images for the same model', () => {
    const beta = rows.find((m) => m.model_key === 'lora_name_beta-lora')!;
    expect(beta.usages[0].strength_model).toBe(0.6);
    expect(beta.usages[0].strength_clip).toBe(0.4);
    expect(beta.usages[0].author_name).toBe('Synthetic Author Two');
  });

  it('filters by query, author, local status, civitai status and base model', () => {
    expect(filterModels(rows, { query: 'alpha model', authorUid: '', localStatus: '', civitaiStatus: '', baseModel: '' }).map((m) => m.marker)).toEqual(['alpha-lora']);
    expect(filterModels(rows, { query: '', authorUid: '900000000002', localStatus: '', civitaiStatus: '', baseModel: '' })).toHaveLength(2);
    expect(filterModels(rows, { query: '', authorUid: '', localStatus: 'missing', civitaiStatus: '', baseModel: '' }).map((m) => m.marker)).toEqual(['gamma-lora']);
    expect(filterModels(rows, { query: '', authorUid: '', localStatus: '', civitaiStatus: 'query_failed', baseModel: '' }).map((m) => m.marker)).toEqual(['gamma-lora']);
    expect(filterModels(rows, { query: '', authorUid: '', localStatus: '', civitaiStatus: '', baseModel: 'SDXL' }).map((m) => m.marker)).toEqual(['alpha-lora']);
    expect(filterModels(rows, { query: 'c'.repeat(16), authorUid: '900000000001', localStatus: '', civitaiStatus: '', baseModel: '' })).toEqual([]);
    expect(filterModels(rows, { query: 'a'.repeat(16), authorUid: '', localStatus: '', civitaiStatus: '', baseModel: '' }).map((m) => m.marker)).toEqual(['alpha-lora']);
  });

  it('collects filter option values deterministically', () => {
    expect(collectBaseModels(rows)).toEqual(['SDXL']);
    expect(collectUsageAuthors(rows)).toEqual([
      { uid: '900000000001', name: 'Synthetic Author One' },
      { uid: '900000000002', name: 'Synthetic Author Two' },
    ]);
  });

  it('keeps models without usages or missing data visible', () => {
    const gamma = rows.find((m) => m.marker === 'gamma-lora')!;
    expect(gamma.usages).toEqual([]);
    expect(gamma.local_status).toBe('missing');
    expect(gamma.civitai_status).toBe('query_failed');
  });
});