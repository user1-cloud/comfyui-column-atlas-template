import { afterEach, describe, expect, it } from 'vitest';
import { formatDate, formatDateTime } from '@/i18n';
import { localizeTimes } from '@/lib/local-time';

describe('localizeTimes', () => {
  const previousLang = document.documentElement.lang;

  afterEach(() => {
    document.documentElement.lang = previousLang;
    document.body.innerHTML = '';
  });

  function makeTime(datetime: string, format: string, text: string): HTMLTimeElement {
    const el = document.createElement('time');
    el.setAttribute('datetime', datetime);
    el.setAttribute('data-local-format', format);
    el.textContent = text;
    document.body.appendChild(el);
    return el;
  }

  it('rewrites marked <time> elements with the runtime (browser) time zone and page locale', () => {
    document.documentElement.lang = 'zh-CN';
    const stamp = '2026-12-23T08:11:00Z';
    const dateOnly = '2026-05-01T16:30:00Z';
    const stampEl = makeTime(stamp, 'datetime', '2026年12月23日 16:11');
    const dateEl = makeTime(dateOnly, 'date', '2026年5月2日');

    localizeTimes();

    // No timeZone argument: the result follows the runtime's own zone.
    expect(stampEl.textContent).toBe(formatDateTime('zh-CN', stamp));
    expect(dateEl.textContent).toBe(formatDate('zh-CN', dateOnly));
    expect(stampEl.getAttribute('datetime')).toBe(stamp);
  });

  it('follows the page locale and leaves unmarked <time> elements alone', () => {
    document.documentElement.lang = 'en';
    const stamp = '2026-12-23T08:11:00Z';
    const marked = makeTime(stamp, 'datetime', 'stale fallback');
    const unmarked = document.createElement('time');
    unmarked.setAttribute('datetime', stamp);
    unmarked.textContent = 'keep me';
    document.body.appendChild(unmarked);

    localizeTimes();

    expect(marked.textContent).toBe(formatDateTime('en', stamp));
    expect(unmarked.textContent).toBe('keep me');
  });

  it('ignores unparsable datetime values', () => {
    document.documentElement.lang = 'zh-CN';
    const bad = makeTime('not-a-date', 'datetime', '原文');
    localizeTimes();
    expect(bad.textContent).toBe('原文');
  });
});