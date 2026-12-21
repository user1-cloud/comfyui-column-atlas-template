/** Normalize a site base path to have a leading and trailing slash. */
export function normalizeBase(value: string | undefined | null): string {
  let base = String(value || '/').trim();
  if (!base.startsWith('/')) base = `/${base}`;
  if (!base.endsWith('/')) base = `${base}/`;
  return base.replace(/\/{2,}/g, '/');
}

export function isExternalUrl(value: string): boolean {
  return /^(?:https?:)?\/\//i.test(value) || value.startsWith('mailto:');
}

/**
 * Prefix a site-relative path with the configured base path.
 * Every asset or internal link must go through this helper so GitHub Pages
 * repository sub-paths work without scattered root-absolute URLs.
 */
export function withBase(path: string | null | undefined, base?: string): string {
  const raw = String(path ?? '');
  if (!raw) return base !== undefined ? normalizeBase(base) : normalizeBase(import.meta.env.BASE_URL || '/');
  if (isExternalUrl(raw) || raw.startsWith('#') || raw.startsWith('data:')) return raw;
  const normalized = normalizeBase(base ?? import.meta.env.BASE_URL ?? '/');
  const clean = raw.replace(/^\/+/, '');
  if (!clean) return normalized;
  return `${normalized}${clean}`;
}

/** Public path for a generated derivative, e.g. `media/thumb/x.webp`. */
export function mediaUrl(path: string, base?: string): string {
  return withBase(path, base);
}

/** Build a locale-aware locale-less path (no base prefix). */
export function localePath(
  locale: string,
  defaultLocale: string,
  pathWithoutLocale = '',
): string {
  const clean = pathWithoutLocale.replace(/^\/+/, '');
  if (locale === defaultLocale) {
    return `/${clean}`;
  }
  return clean ? `/${locale}/${clean}` : `/${locale}/`;
}

export function articlePathWithoutLocale(uid: string, articleId: string): string {
  return `articles/${encodeURIComponent(uid)}/${encodeURIComponent(articleId)}/`;
}

/** Full internal URL for a page in a given locale (includes base path). */
export function localizedUrl(
  locale: string,
  defaultLocale: string,
  pathWithoutLocale = '',
  base?: string,
): string {
  return withBase(localePath(locale, defaultLocale, pathWithoutLocale), base);
}