import { intlLocale } from '@/i18n';

/**
 * Fixed contract between pages and the side rail navigation.
 * Every page decides how to slice itself; PageRail only needs these items.
 */
export interface RailItem {
  /** Element id of the scroll target on the current page. */
  id: string;
  /** Short label shown in the hover/focus tooltip and read by assistive tech. */
  label: string;
  /** Optional secondary line (counts, etc.). */
  hint?: string;
}

export interface MonthBucket<T> {
  /** Stable key, e.g. "2026-12" or "unknown". */
  key: string;
  /** DOM id of the month section, e.g. "month-2026-12". */
  id: string;
  /** Locale-aware label, e.g. "2026年12月" / "December 2026". */
  label: string;
  items: T[];
}

export interface InitialBucket<T> {
  key: string;
  id: string;
  label: string;
  rows: T[];
}

/** Parse dates coming from published_at ("2026/12/21 19:46:25") or ISO strings. */
export function parseDateValue(value: string | null | undefined): Date | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

/**
 * Calendar month key in YYYY-MM form.
 * `timeZone` omitted → the runtime's own zone (the browser's, on the client).
 */
export function monthKey(date: Date, timeZone?: string): string {
  if (!timeZone) {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
  }
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
  }).formatToParts(date);
  const year = parts.find((part) => part.type === 'year')?.value ?? '';
  const month = parts.find((part) => part.type === 'month')?.value ?? '';
  return `${year}-${month}`;
}

/** Locale-aware month label, e.g. "2026年12月" / "December 2026". */
export function monthLabel(locale: string, date: Date, timeZone?: string): string {
  return new Intl.DateTimeFormat(intlLocale(locale), {
    year: 'numeric',
    month: 'long',
    ...(timeZone ? { timeZone } : {}),
  }).format(date);
}

export function monthItemId(key: string): string {
  return `month-${key}`;
}

/**
 * Group items by calendar month, preserving the order in which months first appear.
 * Used by the home archive (articles) and the changelog (commits).
 * `timeZone` omitted → the runtime's own zone, so browser-side grouping follows the visitor.
 */
export function groupByMonth<T>(
  items: T[],
  getDate: (item: T) => string | null | undefined,
  locale: string,
  timeZone?: string,
): MonthBucket<T>[] {
  const buckets = new Map<string, MonthBucket<T>>();
  for (const item of items) {
    const date = parseDateValue(getDate(item));
    const key = date ? monthKey(date, timeZone) : 'unknown';
    let bucket = buckets.get(key);
    if (!bucket) {
      bucket = {
        key,
        id: monthItemId(key),
        label: date ? monthLabel(locale, date, timeZone) : '—',
        items: [],
      };
      buckets.set(key, bucket);
    }
    bucket.items.push(item);
  }
  return [...buckets.values()];
}

/** Alphabetical initial for directory-style grouping; non Latin letters go to "#". */
export function modelInitial(marker: string): string {
  const first = (marker.trim()[0] ?? '').toUpperCase();
  return /^[A-Z]$/.test(first) ? first : '#';
}

/**
 * Group model rows by the first Latin letter of their marker.
 * Letters sort A→Z and the "#" bucket (non Latin / symbols) goes last.
 */
export function groupModelsByInitial<T extends { marker: string }>(models: T[]): InitialBucket<T>[] {
  const buckets = new Map<string, T[]>();
  for (const model of models) {
    const key = modelInitial(model.marker);
    const rows = buckets.get(key);
    if (rows) rows.push(model);
    else buckets.set(key, [model]);
  }
  const keys = [...buckets.keys()].sort((a, b) => {
    if (a === '#') return 1;
    if (b === '#') return -1;
    return a.localeCompare(b);
  });
  return keys.map((key) => ({
    key,
    id: `models-${key}`,
    label: key,
    rows: [...(buckets.get(key) ?? [])].sort((a, b) =>
      a.marker.localeCompare(b.marker, undefined, { sensitivity: 'base' }),
    ),
  }));
}