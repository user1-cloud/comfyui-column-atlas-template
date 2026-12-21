import { describe, expect, it } from 'vitest';
import { renderMarkdown } from '@/lib/markdown';
import {
  articlePathWithoutLocale,
  localePath,
  localizedUrl,
  normalizeBase,
  withBase,
} from '@/lib/paths';
import { validateCatalog } from '@/i18n';
import zhCN from '@/i18n/zh-CN';

describe('base path handling', () => {
  it('normalizes bases for root, repository sub-path and custom domains', () => {
    expect(normalizeBase('/')).toBe('/');
    expect(normalizeBase('repo')).toBe('/repo/');
    expect(normalizeBase('/repo')).toBe('/repo/');
    expect(normalizeBase('/custom/path/')).toBe('/custom/path/');
    expect(normalizeBase('')).toBe('/');
  });

  it('prefixes relative assets and pages through withBase', () => {
    expect(withBase('media/thumb/a.webp', '/')).toBe('/media/thumb/a.webp');
    expect(withBase('media/thumb/a.webp', '/repo/')).toBe('/repo/media/thumb/a.webp');
    expect(withBase('/media/a.webp', '/repo/')).toBe('/repo/media/a.webp');
    expect(withBase('https://example.invalid/x', '/repo/')).toBe('https://example.invalid/x');
    expect(withBase('#report', '/repo/')).toBe('#report');
    expect(withBase('', '/repo/')).toBe('/repo/');
  });

  it('builds locale paths with default locale at root and others under sub-paths', () => {
    expect(localePath('zh-CN', 'zh-CN', 'models/')).toBe('/models/');
    expect(localePath('en', 'zh-CN', 'models/')).toBe('/en/models/');
    expect(localePath('en', 'zh-CN', '')).toBe('/en/');
    expect(articlePathWithoutLocale('900000000001', '1000001')).toBe('articles/900000000001/1000001/');
    expect(localizedUrl('en', 'zh-CN', 'articles/1/2/', '/repo/')).toBe('/repo/en/articles/1/2/');
    expect(localizedUrl('zh-CN', 'zh-CN', 'articles/1/2/', '/repo/')).toBe('/repo/articles/1/2/');
  });
});

describe('markdown renderer', () => {
  it('renders headings, lists, emphasis and safe links', () => {
    const html = renderMarkdown(
      '## 标题\n\n第一段 **加粗** 和 `code` 以及 [链接](https://example.invalid/a)。\n\n- 项目一\n- 项目二',
    );
    expect(html).toContain('<h2>标题</h2>');
    expect(html).toContain('<strong>加粗</strong>');
    expect(html).toContain('<code>code</code>');
    expect(html).toContain('target="_blank" rel="noopener noreferrer"');
    expect(html).toContain('<ul><li>项目一</li><li>项目二</li></ul>');
  });

  it('renders all ATX heading levels including a single #', () => {
    const html = renderMarkdown('# 一级\n\n## 二级\n\n###### 六级');
    expect(html).toContain('<h1>一级</h1>');
    expect(html).toContain('<h2>二级</h2>');
    expect(html).toContain('<h6>六级</h6>');
    expect(html).not.toContain('# 一级');
  });

  it('escapes raw HTML and rejects javascript links', () => {
    const html = renderMarkdown('<script>alert(1)</script>\n\n[bad](javascript:alert(1))');
    expect(html).not.toContain('<script>');
    expect(html).toContain('&lt;script&gt;');
    expect(html).not.toContain('href="javascript:');
  });
});

describe('catalog integration', () => {
  it('reference catalog has no validation problems against itself', () => {
    expect(validateCatalog(zhCN, zhCN)).toEqual([]);
  });
});