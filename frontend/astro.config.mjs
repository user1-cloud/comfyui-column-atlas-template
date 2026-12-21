import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'astro/config';
import svelte from '@astrojs/svelte';
import tailwindcss from '@tailwindcss/vite';

const frontendDir = path.dirname(fileURLToPath(import.meta.url));

function normalizeBase(value) {
  let base = String(value || '/').trim();
  if (!base.startsWith('/')) base = '/' + base;
  if (!base.endsWith('/')) base += '/';
  return base;
}

const base = normalizeBase(process.env.ATLAS_BASE || '/');
const siteDir = path.resolve(process.env.ATLAS_SITE_DIR || path.join(frontendDir, '..'));
const outDir = path.resolve(process.env.ATLAS_OUT_DIR || path.join(frontendDir, 'dist'));
const publicDir = fs.existsSync(path.join(siteDir, 'public'))
  ? path.join(siteDir, 'public')
  : path.join(frontendDir, 'public');

function copyDir(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    const from = path.join(src, entry.name);
    const to = path.join(dst, entry.name);
    if (entry.isDirectory()) {
      copyDir(from, to);
    } else if (entry.isFile()) {
      fs.copyFileSync(from, to);
    }
  }
}

/** Copy the generated public data bundle next to the static build (for client-side search). */
function copyDataIntegration() {
  return {
    name: 'atlas-copy-data',
    hooks: {
      'astro:build:done': async ({ dir }) => {
        const dataSource = path.join(siteDir, 'data');
        if (!fs.existsSync(dataSource)) return;
        const target = path.join(fileURLToPath(dir), 'data');
        fs.rmSync(target, { recursive: true, force: true });
        copyDir(dataSource, target);
      },
    },
  };
}

export default defineConfig({
  base,
  outDir,
  publicDir,
  trailingSlash: 'always',
  // Astro 7 默认用 JSX 规则压缩空白（'jsx'），会吞掉内联元素间的空格；保持旧版行为。
  compressHTML: true,
  build: {
    format: 'directory',
  },
  integrations: [svelte(), copyDataIntegration()],
  vite: {
    plugins: [tailwindcss()],
  },
});