import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import {
  getSiteDir,
  loadAboutMarkdown,
  loadAllArticleDetails,
  loadArticleDetail,
  loadAuthors,
  loadBuildInfo,
  loadManifest,
  loadSearchFile,
} from '@/lib/data';

const dirs: string[] = [];

function makeSite(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'atlas-data-test-'));
  dirs.push(dir);
  fs.mkdirSync(path.join(dir, 'data', 'articles', '900000000001'), { recursive: true });
  fs.mkdirSync(path.join(dir, 'data', 'search'), { recursive: true });
  fs.mkdirSync(path.join(dir, 'content', 'zh-CN'), { recursive: true });
  fs.writeFileSync(
    path.join(dir, 'data', 'manifest.json'),
    JSON.stringify({
      schema_version: '1.0.0',
      generated_at: '2000-01-01T00:00:00+08:00',
      site: { default_locale: 'zh-CN', locales: ['zh-CN', 'en'], base: '/', title: 'Synthetic', description: '' },
      counts: {
        articles_published: 1,
        articles_excluded_without_workflow: 0,
        images_total: 1,
        images_failed: 0,
        models_total: 0,
        models_not_checked: 0,
      },
      files: {
        search: { 'zh-CN': 'search/zh-CN.json', en: 'search/en.json' },
        article_files: ['articles/900000000001/1000001.json'],
      },
    }),
  );
  fs.writeFileSync(
    path.join(dir, 'data', 'authors.json'),
    JSON.stringify({ schema_version: '1.0.0', authors: [] }),
  );
  fs.writeFileSync(
    path.join(dir, 'data', 'articles', '900000000001', '1000001.json'),
    JSON.stringify({
      schema_version: '1.0.0',
      article_id: '1000001',
      author_uid: '900000000001',
      author_name: 'Synthetic Author',
      title: 'Synthetic Column',
      url: 'https://www.bilibili.com/read/cv1000001',
      cover_image_id: null,
      workflow_image_count: 0,
      image_count: 0,
      images: [],
      published_at: null,
      updated_at: null,
    }),
  );
  fs.writeFileSync(
    path.join(dir, 'data', 'search', 'zh-CN.json'),
    JSON.stringify({ schema_version: '1.0.0', locale: 'zh-CN', documents: [] }),
  );
  fs.writeFileSync(path.join(dir, 'content', 'zh-CN', 'about.md'), '# About\n\nSynthetic content.\n');
  return dir;
}

afterEach(() => {
  for (const dir of dirs.splice(0)) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

describe('build-time data loader', () => {
  it('loads manifest, authors, article details and search files', () => {
    const site = makeSite();
    const manifest = loadManifest(site);
    expect(manifest.site.title).toBe('Synthetic');
    expect(loadAuthors(site).authors).toEqual([]);
    expect(loadArticleDetail(site, '900000000001', '1000001').title).toBe('Synthetic Column');
    expect(loadAllArticleDetails(site, manifest)).toHaveLength(1);
    expect(loadSearchFile(site, 'zh-CN').documents).toEqual([]);
    expect(loadAboutMarkdown(site, 'zh-CN')).toContain('Synthetic content');
    expect(loadBuildInfo(site)).toBeNull();
  });

  it('reports missing files and missing content clearly', () => {
    const site = makeSite();
    fs.rmSync(path.join(site, 'data', 'manifest.json'));
    expect(() => loadManifest(site)).toThrow(/Required generated data file is missing: data\/manifest\.json/);
    expect(() => loadAboutMarkdown(site, 'en')).toThrow(/Missing site content for locale en/);
    fs.writeFileSync(path.join(site, 'content', 'zh-CN', 'about.md'), '   \n');
    expect(() => loadAboutMarkdown(site, 'zh-CN')).toThrow(/is empty/);
  });

  it('rejects incompatible schema major versions', () => {
    const site = makeSite();
    const manifestPath = path.join(site, 'data', 'manifest.json');
    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8'));
    manifest.schema_version = '2.0.0';
    fs.writeFileSync(manifestPath, JSON.stringify(manifest));
    expect(() => loadManifest(site)).toThrow(/Unsupported data schema version: 2\.0\.0/);
  });

  it('reads optional build-info and resolves the site dir from explicit arg or env', () => {
    const site = makeSite();
    fs.writeFileSync(
      path.join(site, 'build-info.json'),
      JSON.stringify({ schema_version: '1.0.0', template_version: '1.0.0', generated_at: '2000-01-01T00:00:00+08:00' }),
    );
    expect(loadBuildInfo(site)?.template_version).toBe('1.0.0');
    expect(getSiteDir(site)).toBe(path.resolve(site));
    const previous = process.env.ATLAS_SITE_DIR;
    process.env.ATLAS_SITE_DIR = site;
    try {
      expect(getSiteDir()).toBe(path.resolve(site));
    } finally {
      if (previous === undefined) {
        delete process.env.ATLAS_SITE_DIR;
      } else {
        process.env.ATLAS_SITE_DIR = previous;
      }
    }
  });
});