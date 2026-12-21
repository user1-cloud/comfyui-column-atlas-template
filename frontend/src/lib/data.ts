import fs from 'node:fs';
import path from 'node:path';
import type {
  ArticleDetail,
  ArticlesIndexFile,
  AuthorsFile,
  BuildInfo,
  Manifest,
  ModelsIndexFile,
  Report,
  SearchFile,
} from '@/types/data';

/** Build-time helpers: read the generated public data bundle from disk. */
export function getSiteDir(explicit?: string): string {
  if (explicit) return path.resolve(explicit);
  if (process.env.ATLAS_SITE_DIR) return path.resolve(process.env.ATLAS_SITE_DIR);
  return path.resolve(process.cwd(), '..');
}

export function readJsonFile<T>(filePath: string): T {
  const text = fs.readFileSync(filePath, 'utf-8');
  return JSON.parse(text) as T;
}

function requireFile(siteDir: string, rel: string): string {
  const filePath = path.join(siteDir, rel);
  if (!fs.existsSync(filePath)) {
    throw new Error(`Required generated data file is missing: ${rel} (site dir: ${siteDir})`);
  }
  return filePath;
}

export function loadManifest(siteDir: string): Manifest {
  const manifest = readJsonFile<Manifest>(requireFile(siteDir, 'data/manifest.json'));
  const major = String(manifest.schema_version || '').split('.')[0];
  if (major !== '1') {
    throw new Error(`Unsupported data schema version: ${manifest.schema_version}`);
  }
  return manifest;
}

export function loadAuthors(siteDir: string): AuthorsFile {
  return readJsonFile<AuthorsFile>(requireFile(siteDir, 'data/authors.json'));
}

export function loadArticlesIndex(siteDir: string): ArticlesIndexFile {
  return readJsonFile<ArticlesIndexFile>(requireFile(siteDir, 'data/articles.index.json'));
}

export function loadModelsIndex(siteDir: string): ModelsIndexFile {
  return readJsonFile<ModelsIndexFile>(requireFile(siteDir, 'data/models.index.json'));
}

export function loadReport(siteDir: string): Report {
  return readJsonFile<Report>(requireFile(siteDir, 'data/report.json'));
}

export function loadBuildInfo(siteDir: string): BuildInfo | null {
  const filePath = path.join(siteDir, 'build-info.json');
  if (!fs.existsSync(filePath)) return null;
  return readJsonFile<BuildInfo>(filePath);
}

export function loadArticleDetail(
  siteDir: string,
  authorUid: string,
  articleId: string,
): ArticleDetail {
  return readJsonFile<ArticleDetail>(
    requireFile(siteDir, `data/articles/${authorUid}/${articleId}.json`),
  );
}

export function loadAllArticleDetails(siteDir: string, manifest: Manifest): ArticleDetail[] {
  return manifest.files.article_files.map((rel) =>
    readJsonFile<ArticleDetail>(requireFile(siteDir, `data/${rel}`)),
  );
}

export function loadSearchFile(siteDir: string, locale: string): SearchFile {
  return readJsonFile<SearchFile>(requireFile(siteDir, `data/search/${locale}.json`));
}

export function loadAboutMarkdown(siteDir: string, locale: string): string {
  const filePath = path.join(siteDir, 'content', locale, 'about.md');
  if (!fs.existsSync(filePath)) {
    throw new Error(`Missing site content for locale ${locale}: content/${locale}/about.md`);
  }
  const text = fs.readFileSync(filePath, 'utf-8').trim();
  if (!text) {
    throw new Error(`Site content for locale ${locale} is empty: content/${locale}/about.md`);
  }
  return text;
}