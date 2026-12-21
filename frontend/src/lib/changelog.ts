import { execFileSync } from 'node:child_process';
import fs from 'node:fs';

export interface ChangelogCommit {
  sha: string;
  message: string;
  author: string;
  date: string;
  url: string;
}

export interface ChangelogRelease {
  tag: string;
  name: string;
  date: string | null;
  url: string;
}

export interface ChangelogData {
  repo: string | null;
  repoUrl: string | null;
  commits: ChangelogCommit[];
  releases: ChangelogRelease[];
  unavailable: boolean;
}

/** Resolve the GitHub repository of the site (env override or git origin remote). */
export function detectGithubRepo(siteDir: string): string | null {
  const envRepo = (process.env.ATLAS_GITHUB_REPO || '').trim();
  if (/^[\w.-]+\/[\w.-]+$/.test(envRepo)) return envRepo;
  try {
    const remote = execFileSync('git', ['-C', siteDir, 'remote', 'get-url', 'origin'], {
      encoding: 'utf-8',
      stdio: ['ignore', 'pipe', 'ignore'],
    }).trim();
    const match = remote.match(/github\.com[:/]+([^/]+)\/([^/]+?)(?:\.git)?$/);
    if (match) return `${match[1]}/${match[2]}`;
  } catch {
    // Not a git checkout or git is unavailable: the changelog page degrades gracefully.
  }
  return null;
}

async function fetchGithubJson(url: string, headers: Record<string, string>): Promise<unknown> {
  const response = await fetch(url, {
    headers,
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) throw new Error(`GitHub API HTTP ${response.status}`);
  return response.json();
}

function readPrebuiltChangelog(): ChangelogData | null {
  const file = (process.env.ATLAS_CHANGELOG_FILE || '').trim();
  if (!file || !fs.existsSync(file)) return null;
  try {
    const raw = JSON.parse(fs.readFileSync(file, 'utf-8')) as Partial<ChangelogData>;
    if (!raw || typeof raw !== 'object') return null;
    return {
      repo: raw.repo ?? null,
      repoUrl: raw.repoUrl ?? null,
      commits: Array.isArray(raw.commits) ? raw.commits : [],
      releases: Array.isArray(raw.releases) ? raw.releases : [],
      unavailable: Boolean(raw.unavailable),
    };
  } catch {
    return null;
  }
}

/** Build-time loader: reads commits/releases from GitHub, never fails the site build. */
export async function loadChangelog(siteDir: string): Promise<ChangelogData> {
  const prebuilt = readPrebuiltChangelog();
  if (prebuilt) return prebuilt;
  const repo = detectGithubRepo(siteDir);
  if (!repo) {
    return { repo: null, repoUrl: null, commits: [], releases: [], unavailable: true };
  }
  const repoUrl = `https://github.com/${repo}`;
  const headers: Record<string, string> = {
    Accept: 'application/vnd.github+json',
    'User-Agent': 'comfyui-column-atlas',
  };
  const token = process.env.GITHUB_TOKEN || process.env.GH_TOKEN;
  if (token) headers.Authorization = `Bearer ${token}`;

  try {
    const [commitsRaw, releasesRaw] = await Promise.all([
      fetchGithubJson(`https://api.github.com/repos/${repo}/commits?per_page=40`, headers),
      fetchGithubJson(`https://api.github.com/repos/${repo}/releases?per_page=10`, headers).catch(
        () => [],
      ),
    ]);
    const commits: ChangelogCommit[] = (Array.isArray(commitsRaw) ? commitsRaw : [])
      .map((entry) => {
        const item = entry as Record<string, unknown>;
        const commit = (item.commit ?? {}) as Record<string, unknown>;
        const author = (commit.author ?? {}) as Record<string, unknown>;
        const ghAuthor = (item.author ?? {}) as Record<string, unknown>;
        return {
          sha: String(item.sha ?? ''),
          message:
            String(commit.message ?? '')
              .split('\n')[0]
              .trim(),
          author: String(author.name ?? ghAuthor.login ?? ''),
          date: String(author.date ?? ''),
          url: String(item.html_url ?? ''),
        };
      })
      .filter((commit) => commit.sha && commit.message);

    const releases: ChangelogRelease[] = (Array.isArray(releasesRaw) ? releasesRaw : [])
      .map((entry) => {
        const item = entry as Record<string, unknown>;
        return {
          tag: String(item.tag_name ?? ''),
          name: String(item.name ?? item.tag_name ?? ''),
          date: item.published_at ? String(item.published_at) : null,
          url: String(item.html_url ?? ''),
        };
      })
      .filter((release) => release.tag);

    return { repo, repoUrl, commits, releases, unavailable: false };
  } catch {
    return { repo, repoUrl, commits: [], releases: [], unavailable: true };
  }
}