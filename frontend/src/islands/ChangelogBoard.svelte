<script lang="ts">
  import { onMount } from 'svelte';
  import PageRail from './PageRail.svelte';
  import { t, formatDateTime, FALLBACK_TIME_ZONE } from '@/i18n';
  import { groupByMonth, type RailItem } from '@/lib/rail';
  import type { ChangelogCommit, ChangelogRelease } from '@/lib/changelog';

  interface Props {
    locale: string;
    commits: ChangelogCommit[];
    releases: ChangelogRelease[];
    unavailable: boolean;
  }

  let { locale, commits, releases, unavailable }: Props = $props();

  // 静态 HTML 固定用回退时区渲染，保证构建结果与构建机器无关；
  // 浏览器挂载后改为访客本机时区，提交时间与“按月份分段”一起跟着访客时区走。
  let timeZone = $state<string | undefined>(FALLBACK_TIME_ZONE);
  onMount(() => {
    timeZone = undefined;
  });

  // 更新日志按“版本发布 + 提交所在月份”切分。
  const commitGroups = $derived(groupByMonth(commits, (commit) => commit.date, locale, timeZone));
  const railItems = $derived<RailItem[]>([
    ...(releases.length > 0
      ? [{ id: 'changelog-releases', label: t(locale, 'changelog.releases') }]
      : []),
    ...commitGroups.map((group) => ({
      id: group.id,
      label: group.label,
      hint: t(locale, 'changelog.groupCount', { count: group.items.length }),
    })),
  ]);
</script>

{#if releases.length > 0}
  <section id="changelog-releases" class="scroll-mt-24 space-y-3">
    <h2 class="text-lg font-semibold text-atlas-ink">{t(locale, 'changelog.releases')}</h2>
    <ul class="atlas-card divide-y divide-atlas-border">
      {#each releases as release (release.tag)}
        <li class="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 text-sm">
          <a
            href={release.url}
            target="_blank"
            rel="noopener noreferrer"
            class="font-medium"
          >
            {release.name || release.tag}
          </a>
          {#if release.date}
            <time class="text-xs text-atlas-faint" datetime={release.date}>
              {formatDateTime(locale, release.date, timeZone)}
            </time>
          {/if}
        </li>
      {/each}
    </ul>
  </section>
{/if}

{#if unavailable}
  <div class="atlas-card p-6 text-sm text-atlas-muted">{t(locale, 'changelog.unavailable')}</div>
{/if}

{#if commits.length > 0}
  <div class="space-y-6">
    {#each commitGroups as group (group.key)}
      <section id={group.id} class="scroll-mt-24 space-y-3">
        <div class="flex items-baseline gap-2">
          <h2 class="text-sm font-semibold text-atlas-ink-soft">{group.label}</h2>
          <span class="text-xs text-atlas-faint">
            {t(locale, 'changelog.groupCount', { count: group.items.length })}
          </span>
        </div>
        <ol class="atlas-card divide-y divide-atlas-border">
          {#each group.items as commit (commit.sha)}
            <li class="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-4 py-3 text-sm">
              <time class="shrink-0 text-xs text-atlas-faint" datetime={commit.date}>
                {formatDateTime(locale, commit.date, timeZone)}
              </time>
              <a
                href={commit.url}
                target="_blank"
                rel="noopener noreferrer"
                class="min-w-0 font-medium text-atlas-ink"
                aria-label={t(locale, 'changelog.commitLabel', { sha: commit.sha.slice(0, 7) })}
              >
                {commit.message}
              </a>
              <span class="text-xs text-atlas-faint">
                {commit.author} · {commit.sha.slice(0, 7)}
              </span>
            </li>
          {/each}
        </ol>
      </section>
    {/each}
  </div>
{/if}

{#if !unavailable && commits.length === 0 && releases.length === 0}
  <div class="atlas-card p-6 text-sm text-atlas-muted">{t(locale, 'changelog.empty')}</div>
{/if}

<PageRail items={railItems} {locale} />