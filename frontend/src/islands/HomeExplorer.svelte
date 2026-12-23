<script lang="ts">
  import { onMount } from 'svelte';
  import SelectMenu from '@/components/SelectMenu.svelte';
  import PageRail from './PageRail.svelte';
  import { t, formatDate, FALLBACK_TIME_ZONE } from '@/i18n';
  import { filterArticles } from '@/lib/filter';
  import { articlePathWithoutLocale, localizedUrl, withBase } from '@/lib/paths';
  import { groupByMonth } from '@/lib/rail';
  import { buildSearchIndex, searchIds, type SearchIndex } from '@/lib/search';
  import type { AtlasArticleCard, SearchFile } from '@/types/data';

  interface Props {
    locale: string;
    defaultLocale: string;
    cards: AtlasArticleCard[];
    authors: Array<{ uid: string; name: string }>;
    searchUrl: string;
  }

  let { locale, defaultLocale, cards, authors, searchUrl }: Props = $props();

  let query = $state('');
  let authorUid = $state('');
  let onlyWorkflow = $state(true);
  let index = $state<SearchIndex | null>(null);
  let searchState = $state<'loading' | 'ready' | 'error'>('loading');
  // 静态 HTML 先按固定回退时区渲染（与构建机器无关）；挂载后改为访客本机时区。
  let timeZone = $state<string | undefined>(FALLBACK_TIME_ZONE);

  onMount(() => {
    timeZone = undefined;
  });

  onMount(async () => {
    try {
      const response = await fetch(searchUrl);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = (await response.json()) as SearchFile;
      index = buildSearchIndex(payload.documents ?? []);
      searchState = 'ready';
    } catch {
      searchState = 'error';
    }
  });

  let filtered = $derived.by(() => {
    const base = cards.filter(
      (card) =>
        (!onlyWorkflow || card.has_workflow) && (!authorUid || card.author_uid === authorUid),
    );
    const q = query.trim();
    if (!q) return base;
    if (index) {
      const ids = searchIds(index, q) ?? [];
      const order = new Map(ids.map((id, i) => [id, i]));
      return base
        .filter((card) => order.has(`${card.author_uid}:${card.article_id}`))
        .sort(
          (a, b) =>
            (order.get(`${a.author_uid}:${a.article_id}`) ?? 0) -
            (order.get(`${b.author_uid}:${b.article_id}`) ?? 0),
        );
    }
    if (searchState === 'error') {
      return filterArticles(base, { authorUid: '', query: q });
    }
    return base;
  });

  function clearFilters(): void {
    query = '';
    authorUid = '';
    onlyWorkflow = true;
  }

  // 首页按发布时间所在的月份分段（跟随访客本机时区），侧边导览随之跳转。
  const monthGroups = $derived(
    groupByMonth(filtered, (card) => card.published_at, locale, timeZone),
  );
  const railItems = $derived(
    monthGroups.map((group) => ({
      id: group.id,
      label: group.label,
      hint: t(locale, 'home.results', { count: group.items.length }),
    })),
  );

  const hasFilters = $derived(Boolean(query.trim() || authorUid || !onlyWorkflow));
  const authorOptions = $derived([
    { value: '', label: t(locale, 'home.allAuthors') },
    ...authors.map((author) => ({
      value: author.uid,
      label: `${author.name} · UID ${author.uid}`,
    })),
  ]);
</script>

<section class="space-y-5" aria-label={t(locale, 'home.title')}>
  <div class="atlas-card grid gap-3 p-4 md:grid-cols-[minmax(0,1fr)_220px_auto_auto] md:items-end">
    <div>
      <label for="home-search" class="mb-1 block text-xs font-medium text-atlas-muted">
        {t(locale, 'home.searchLabel')}
      </label>
      <input
        id="home-search"
        type="search"
        class="atlas-input"
        placeholder={t(locale, 'home.searchPlaceholder')}
        bind:value={query}
        autocomplete="off"
      />
    </div>
    <div>
      <label for="home-author" class="mb-1 block text-xs font-medium text-atlas-muted">
        {t(locale, 'home.authorLabel')}
      </label>
      <SelectMenu
        id="home-author"
        ariaLabel={t(locale, 'home.authorLabel')}
        options={authorOptions}
        bind:value={authorUid}
      />
    </div>
    <label
      for="home-only-workflow"
      class="flex h-9 cursor-pointer items-center gap-2 text-sm font-medium whitespace-nowrap text-atlas-body select-none"
    >
      <span class="relative inline-flex shrink-0 items-center justify-center">
        <input
          id="home-only-workflow"
          type="checkbox"
          class="atlas-checkbox peer"
          bind:checked={onlyWorkflow}
        />
        <svg
          class="pointer-events-none absolute h-3 w-3 text-atlas-on-accent opacity-0 transition-opacity peer-checked:opacity-100"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="3.5"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M20 6 9 17l-5-5" />
        </svg>
      </span>
      <span>{t(locale, 'home.onlyWorkflow')}</span>
    </label>
    <button type="button" class="atlas-btn h-9" onclick={clearFilters} disabled={!hasFilters}>
      {t(locale, 'home.clear')}
    </button>
  </div>

  <div class="flex flex-wrap items-center gap-3 text-sm text-atlas-muted" aria-live="polite">
    <span data-home-results class="font-medium text-atlas-ink-soft">{t(locale, 'home.results', { count: filtered.length })}</span>
    {#if searchState === 'loading'}
      <span class="atlas-chip">… {t(locale, 'home.loading')}</span>
    {:else if searchState === 'error'}
      <span class="atlas-chip border-atlas-warning-border bg-atlas-warning-bg text-atlas-warning-ink">! {t(locale, 'home.loadFailed')}</span>
    {/if}
  </div>

  {#if filtered.length === 0}
    <div class="atlas-card p-8 text-center">
      <p class="font-medium text-atlas-ink-soft">{t(locale, 'home.noResults')}</p>
      <p class="mt-1 text-sm text-atlas-faint">{t(locale, 'home.noResultsHint')}</p>
    </div>
  {:else}
    <div class="space-y-7">
      {#each monthGroups as group (group.key)}
        <section id={group.id} class="scroll-mt-24 space-y-3" aria-labelledby={`${group.id}-heading`}>
          <div class="flex items-baseline gap-2">
            <h2 id={`${group.id}-heading`} class="text-sm font-semibold text-atlas-ink-soft">
              {group.label}
            </h2>
            <span class="text-xs text-atlas-faint">
              {t(locale, 'home.results', { count: group.items.length })}
            </span>
          </div>
          <ul class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {#each group.items as card (card.author_uid + ':' + card.article_id)}
              {@const href = localizedUrl(
                locale,
                defaultLocale,
                articlePathWithoutLocale(card.author_uid, card.article_id),
              )}
              <li
                class="atlas-card group relative flex h-full flex-col overflow-hidden transition hover:border-atlas-border-strong hover:shadow-md focus-within:border-atlas-border-strong"
              >
                <div class="aspect-[16/10] overflow-hidden bg-atlas-soft" aria-hidden="true">
                  {#if card.preview}
                    <img
                      src={withBase(card.preview.path)}
                      alt=""
                      width={card.preview.width}
                      height={card.preview.height}
                      loading="lazy"
                      decoding="async"
                      class="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                    />
                  {:else}
                    <div class="flex h-full items-center justify-center text-xs text-atlas-subtle">
                      {t(locale, 'detail.noDerivative')}
                    </div>
                  {/if}
                </div>
                <div class="flex flex-1 flex-col gap-2 p-4">
                  <h3 class="text-base leading-snug font-semibold">
                    <a
                      {href}
                      class="text-atlas-ink no-underline after:absolute after:inset-0 after:content-[''] group-hover:underline"
                    >
                      {card.title}
                    </a>
                  </h3>
                  <p class="text-xs text-atlas-faint">
                    {card.author_name} · {t(locale, 'detail.uid', { uid: card.author_uid })}
                  </p>
                  {#if card.published_at}
                    <p class="text-xs text-atlas-faint">{t(locale, 'home.published', { date: formatDate(locale, card.published_at, timeZone) })}</p>
                  {/if}
                  <div class="mt-auto flex flex-wrap gap-1.5 pt-2">
                    <span class="atlas-chip">
                      {t(locale, 'home.cardWorkflowImages', { count: card.workflow_image_count })}
                    </span>
                    <span class="atlas-chip">
                      {t(locale, 'home.cardTotalImages', { count: card.image_count })}
                    </span>
                  </div>
                  <div class="flex items-center justify-between pt-1 text-xs">
                    <span class="font-medium text-atlas-accent group-hover:underline" aria-hidden="true">
                      {t(locale, 'home.readArticle')} <span aria-hidden="true">→</span>
                    </span>
                    <a
                      href={card.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      class="relative z-10 text-atlas-faint"
                    >
                      {t(locale, 'a11y.bilibiliSource')} <span aria-hidden="true">↗</span>
                    </a>
                  </div>
                </div>
              </li>
            {/each}
          </ul>
        </section>
      {/each}
    </div>
  {/if}

  <PageRail items={railItems} {locale} />
</section>