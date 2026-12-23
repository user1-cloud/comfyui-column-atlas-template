import { describe, expect, it } from 'vitest';
import {
  extractPlaceholders,
  formatDate,
  formatDateTime,
  formatNumber,
  formatWeightValue,
  FALLBACK_TIME_ZONE,
  getMessages,
  messagesByLocale,
  splitPlaceholder,
  t,
  validateCatalog,
} from '@/i18n';
import zhCN from '@/i18n/zh-CN';

describe('i18n catalogs', () => {
  it('keeps every locale in sync with the reference catalog', () => {
    for (const [locale, catalog] of Object.entries(messagesByLocale)) {
      expect(validateCatalog(zhCN, catalog), `catalog ${locale}`).toEqual([]);
      expect(getMessages(locale)).toBe(catalog);
    }
  });

  it('detects missing keys, extra keys and placeholder mismatches', () => {
    const reference = { 'a.one': 'Hello {name}', 'a.two': 'Bye' } as unknown as typeof zhCN;
    const candidate = { 'a.one': 'Hallo {who}', 'a.three': 'Extra' } as Record<string, string>;
    const problems = validateCatalog(reference, candidate);
    expect(problems.some((p) => p.includes('missing key: a.two'))).toBe(true);
    expect(problems.some((p) => p.includes('extra key: a.three'))).toBe(true);
    expect(problems.some((p) => p.includes('placeholder mismatch for a.one'))).toBe(true);
  });

  it('rejects unknown locales and missing keys at runtime', () => {
    expect(() => getMessages('fr')).toThrow(/Unsupported locale/);
    expect(getMessages('zh-CN')['does.not.exist' as keyof typeof zhCN]).toBeUndefined();
    expect(() => t('zh-CN', 'does.not.exist' as keyof typeof zhCN)).toThrow(/Missing i18n key/);
    expect(() => t('en', 'home.results', {})).toThrow(/Missing i18n parameter/);
  });

  it('extracts placeholders without duplicates', () => {
    expect(extractPlaceholders('{a} and {b} then {a}')).toEqual(['a', 'b']);
  });

  it('interpolates values', () => {
    expect(t('zh-CN', 'home.results', { count: 3 })).toBe('共 3 篇专栏');
    expect(t('en', 'home.results', { count: 3 })).toBe('3 columns');
  });

  it('formats dates, numbers and weights with Intl', () => {
    // Mid-year noon so the calendar year is stable in every timezone (CI runs in UTC).
    expect(formatDate('en', '2000-06-15T12:00:00+08:00')).toContain('2000');
    expect(formatDate('zh-CN', '2000-06-15T12:00:00+08:00')).toContain('2000');
    expect(formatNumber('en', 12345)).toBe('12,345');
    expect(formatWeightValue('en', 0.8)).toBe('0.8');
    expect(formatWeightValue('en', 1)).toBe('1');
  });

  it('renders timestamps in the pinned time zone regardless of the machine running the tests', () => {
    // 2026-12-23 16:11 in Shanghai, but still 08:11 on a UTC CI runner.
    const iso = '2026-12-23T08:11:00Z';
    expect(FALLBACK_TIME_ZONE).toBe('Asia/Shanghai');
    expect(formatDateTime('zh-CN', iso, FALLBACK_TIME_ZONE)).toMatch(/2026年12月23日 16:11/);
    expect(formatDateTime('en', iso, 'UTC')).toMatch(/Dec 23, 2026,? 08:11|December 23, 2026 at 08:11/);
    // A late-evening UTC commit already belongs to the next month in Shanghai.
    expect(formatDate('en', '2026-11-30T17:30:00Z', FALLBACK_TIME_ZONE)).toContain('Dec');
  });

  it('splits a message around its date placeholder for inline <time> markup', () => {
    expect(splitPlaceholder('zh-CN', 'detail.published')).toEqual(['发布于 ', '']);
    expect(splitPlaceholder('en', 'detail.published')).toEqual(['Published ', '']);
    expect(splitPlaceholder('zh-CN', 'about.generatedAt')).toEqual(['构建时间：', '']);
    expect(splitPlaceholder('en', 'about.generatedAt')).toEqual(['Built at: ', '']);
  });

  it('has no hard-coded real UP names or UIDs in catalogs', () => {
    for (const catalog of Object.values(messagesByLocale)) {
      for (const value of Object.values(catalog)) {
        expect(value).not.toMatch(/9000000000\d\d/);
      }
    }
  });
});