import { describe, expect, it } from 'vitest';
import {
  extractPlaceholders,
  formatDate,
  formatNumber,
  formatWeightValue,
  getMessages,
  messagesByLocale,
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

  it('has no hard-coded real UP names or UIDs in catalogs', () => {
    for (const catalog of Object.values(messagesByLocale)) {
      for (const value of Object.values(catalog)) {
        expect(value).not.toMatch(/9000000000\d\d/);
      }
    }
  });
});