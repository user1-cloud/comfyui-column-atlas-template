import { describe, expect, it } from 'vitest';
import { renderMarkdownWithSections } from '@/lib/markdown';
import {
  groupByMonth,
  groupModelsByInitial,
  modelInitial,
  monthKey,
  monthLabel,
} from '@/lib/rail';

describe('page rail grouping', () => {
  it('groups items by local calendar month in first-seen order', () => {
    const buckets = groupByMonth(
      [
        { id: 'a', published_at: '2026/12/21 19:46:25' },
        { id: 'b', published_at: '2026/12/02 08:00:00' },
        { id: 'c', published_at: '2026/11/30 23:59:59' },
        { id: 'd', published_at: null },
      ],
      (item) => item.published_at,
      'zh-CN',
    );
    expect(buckets.map((bucket) => bucket.key)).toEqual(['2026-12', '2026-11', 'unknown']);
    expect(buckets[0].id).toBe('month-2026-12');
    expect(buckets[0].label).toBe('2026年12月');
    expect(buckets[0].items.map((item) => item.id)).toEqual(['a', 'b']);
    expect(buckets[2].id).toBe('month-unknown');
  });

  it('formats month keys and labels from dates', () => {
    const date = new Date('2026-03-05T12:00:00');
    expect(monthKey(date)).toBe('2026-03');
    expect(monthLabel('en', date)).toBe('March 2026');
  });

  it('pins month keys and labels to an explicit time zone', () => {
    // 2026-11-30 17:00 UTC is already 2026-12-01 01:00 in Shanghai.
    const date = new Date('2026-11-30T17:00:00Z');
    expect(monthKey(date, 'UTC')).toBe('2026-11');
    expect(monthKey(date, 'Asia/Shanghai')).toBe('2026-12');
    expect(monthLabel('zh-CN', date, 'Asia/Shanghai')).toContain('12月');
    expect(monthLabel('zh-CN', date, 'UTC')).toContain('11月');
    const buckets = groupByMonth(
      [{ id: 'late', date: '2026-11-30T17:00:00Z' }],
      (item) => item.date,
      'zh-CN',
      'Asia/Shanghai',
    );
    expect(buckets.map((bucket) => bucket.key)).toEqual(['2026-12']);
  });

  it('groups models by initial, sorting letters A–Z and symbols last', () => {
    expect(modelInitial('anima_x')).toBe('A');
    expect(modelInitial('  krea2_Y')).toBe('K');
    expect(modelInitial('_hidden')).toBe('#');
    expect(modelInitial('潮汐')).toBe('#');

    const groups = groupModelsByInitial([
      { marker: 'typhoeus_v1' },
      { marker: 'add_b' },
      { marker: 'anima_a' },
      { marker: 'add_a' },
      { marker: '_misc' },
    ]);
    expect(groups.map((group) => group.key)).toEqual(['A', 'T', '#']);
    expect(groups[0].id).toBe('models-A');
    expect(groups[0].rows.map((row) => row.marker)).toEqual(['add_a', 'add_b', 'anima_a']);
  });
});

describe('markdown sections', () => {
  it('adds anchor ids to level-2 headings and returns them in order', () => {
    const { html, sections } = renderMarkdownWithSections(
      '## 数据 **来源**\n\n正文\n\n### 子标题\n\n## 更新方式',
      'about-section',
    );
    expect(sections).toEqual([
      { id: 'about-section-1', label: '数据 来源' },
      { id: 'about-section-2', label: '更新方式' },
    ]);
    expect(html).toContain('<h2 id="about-section-1">');
    expect(html).toContain('<h2 id="about-section-2">更新方式</h2>');
    expect(html).toContain('<h3>子标题</h3>');
  });
});