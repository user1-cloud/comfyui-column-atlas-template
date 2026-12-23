import zhCN from './zh-CN';
import en from './en';

export type MessageKey = keyof typeof zhCN;
export type MessageCatalog = Record<MessageKey, string>;
export type MessageParams = Record<string, string | number>;

export const messagesByLocale: Record<string, MessageCatalog> = {
  'zh-CN': zhCN,
  en,
};

export const localeNames: Record<string, string> = {
  'zh-CN': '中文',
  en: 'English',
};

export const supportedLocales = Object.keys(messagesByLocale);

const PLACEHOLDER_RE = /\{([A-Za-z_][A-Za-z0-9_]*)\}/g;

/** Return placeholders used by a template string, sorted and de-duplicated. */
export function extractPlaceholders(template: string): string[] {
  const found = new Set<string>();
  for (const match of template.matchAll(PLACEHOLDER_RE)) {
    found.add(match[1]);
  }
  return [...found].sort();
}

/** Return human-readable catalog problems: missing/extra keys and placeholder mismatches. */
export function validateCatalog(
  reference: MessageCatalog,
  candidate: Record<string, string>,
): string[] {
  const problems: string[] = [];
  const refKeys = Object.keys(reference);
  const candKeys = Object.keys(candidate);
  for (const key of refKeys) {
    if (!(key in candidate)) {
      problems.push(`missing key: ${key}`);
      continue;
    }
    const refRecord = reference as Record<string, string>;
    const a = extractPlaceholders(refRecord[key]).join(',');
    const b = extractPlaceholders(candidate[key] ?? '').join(',');
    if (a !== b) {
      problems.push(`placeholder mismatch for ${key}: expected [${a}] got [${b}]`);
    }
  }
  for (const key of candKeys) {
    if (!(key in reference)) {
      problems.push(`extra key: ${key}`);
    }
  }
  return problems;
}

/** Return a validated catalog for the locale; throws (fails the build) on missing keys. */
export function getMessages(locale: string): MessageCatalog {
  const catalog = messagesByLocale[locale];
  if (!catalog) {
    throw new Error(`Unsupported locale: ${locale}`);
  }
  const problems = validateCatalog(zhCN, catalog as Record<string, string>);
  if (problems.length > 0) {
    throw new Error(`i18n catalog for ${locale} is incomplete: ${problems.join('; ')}`);
  }
  return catalog;
}

export function t(locale: string, key: MessageKey, params?: MessageParams): string {
  const catalog = getMessages(locale);
  const template = catalog[key];
  if (template === undefined) {
    throw new Error(`Missing i18n key: ${key}`);
  }
  if (!params) return template;
  return template.replace(PLACEHOLDER_RE, (_whole, name: string) => {
    if (!(name in params)) {
      throw new Error(`Missing i18n parameter "${name}" for key ${key}`);
    }
    return String(params[name]);
  });
}

/** Build a locale-bound translator usable in islands. */
export function createTranslator(locale: string) {
  return (key: MessageKey, params?: MessageParams): string => t(locale, key, params);
}

const intlLocaleMap: Record<string, string> = {
  'zh-CN': 'zh-CN',
  en: 'en',
};

export function intlLocale(locale: string): string {
  return intlLocaleMap[locale] ?? locale;
}

/**
 * Time zone used when timestamps are rendered into static HTML at build time.
 * It is only the pre-hydration / no-JS fallback: the browser re-renders every
 * timestamp in the visitor's own time zone, and pinning the build zone keeps
 * the generated HTML identical no matter which machine ran the build.
 */
export const FALLBACK_TIME_ZONE = 'Asia/Shanghai';

/** Split a catalog message around one placeholder: "发布于 {date}" → ["发布于 ", ""]. */
export function splitPlaceholder(
  locale: string,
  key: MessageKey,
  name = 'date',
): [string, string] {
  const template = getMessages(locale)[key];
  const marker = `{${name}}`;
  const index = template.indexOf(marker);
  if (index < 0) {
    throw new Error(`Missing i18n parameter "${name}" for key ${key}`);
  }
  return [template.slice(0, index), template.slice(index + marker.length)];
}

/** `timeZone` omitted → the runtime's own zone (the browser's, on the client). */
export function formatDate(
  locale: string,
  iso: string | null | undefined,
  timeZone?: string,
): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(intlLocale(locale), {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    ...(timeZone ? { timeZone } : {}),
  }).format(date);
}

/** `timeZone` omitted → the runtime's own zone (the browser's, on the client). */
export function formatDateTime(
  locale: string,
  iso: string | null | undefined,
  timeZone?: string,
): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(intlLocale(locale), {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    ...(timeZone ? { timeZone } : {}),
  }).format(date);
}

export function formatNumber(locale: string, value: number): string {
  return new Intl.NumberFormat(intlLocale(locale)).format(value);
}

export function formatWeightValue(locale: string, value: number): string {
  return new Intl.NumberFormat(intlLocale(locale), {
    minimumFractionDigits: 0,
    maximumFractionDigits: 3,
  }).format(value);
}