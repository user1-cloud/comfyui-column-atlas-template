import { formatDate, formatDateTime } from '@/i18n';

/**
 * Static pages are built on machines that may live in another time zone (CI runs in UTC).
 * Timestamps are therefore emitted as `<time datetime="…" data-local-format="date|datetime">`
 * with a build-time fallback text, and rewritten here in the visitor's own zone.
 */
export function localizeTimes(root: ParentNode = document): void {
  const locale = document.documentElement.lang || 'zh-CN';
  const nodes = root.querySelectorAll<HTMLTimeElement>('time[datetime][data-local-format]');
  for (const node of nodes) {
    const iso = node.getAttribute('datetime');
    if (!iso) continue;
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) continue;
    // No timeZone argument: formatDate/formatDateTime fall back to the browser's zone.
    const text =
      node.getAttribute('data-local-format') === 'date'
        ? formatDate(locale, iso)
        : formatDateTime(locale, iso);
    if (text) node.textContent = text;
  }
}