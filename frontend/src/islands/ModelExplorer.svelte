<script lang="ts">
  import { t } from '@/i18n';
  import SelectMenu from '@/components/SelectMenu.svelte';
  import PageRail from './PageRail.svelte';
  import {
    collectUsageAuthors,
    EMPTY_MODEL_FILTERS,
    filterModels,
    type ModelFilters,
  } from '@/lib/filter';
  import { describeWeights } from '@/lib/format';
  import { buildCivitaiSearchUrl, isSha256Hash } from '@/lib/models';
  import { articlePathWithoutLocale, localizedUrl } from '@/lib/paths';
  import { groupModelsByInitial } from '@/lib/rail';
  import type { ModelRow } from '@/types/data';

  interface Props {
    locale: string;
    defaultLocale: string;
    models: ModelRow[];
  }

  let { locale, defaultLocale, models }: Props = $props();

  let query = $state('');
  let authorUid = $state('');
  let expanded = $state<Record<string, boolean>>({});

  const authors = $derived(collectUsageAuthors(models));
  const authorOptions = $derived([
    { value: '', label: t(locale, 'models.all') },
    ...authors.map((author) => ({
      value: author.uid,
      label: `${author.name} · UID ${author.uid}`,
    })),
  ]);
  const filters = $derived<ModelFilters>({
    query,
    authorUid,
  });
  const filtered = $derived(filterModels(models, filters));
  // 模型总表按名称首字母分段，侧边导览按字母跳转。
  const groups = $derived(groupModelsByInitial(filtered));
  const railItems = $derived(
    groups.map((group) => ({
      id: group.id,
      label: group.label,
      hint: t(locale, 'models.groupCount', { count: group.rows.length }),
    })),
  );
  const hasFilters = $derived(Boolean(query.trim() || authorUid));

  function toggle(key: string): void {
    expanded = { ...expanded, [key]: !expanded[key] };
  }

  function clearFilters(): void {
    query = EMPTY_MODEL_FILTERS.query;
    authorUid = EMPTY_MODEL_FILTERS.authorUid;
  }
</script>

<section class="space-y-5" aria-label={t(locale, 'models.title')}>
  <div class="atlas-card grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3">
    <div>
      <label for="model-query" class="mb-1 block text-xs font-medium text-atlas-muted">
        {t(locale, 'models.searchLabel')}
      </label>
      <input
        id="model-query"
        type="search"
        class="atlas-input"
        placeholder={t(locale, 'models.searchPlaceholder')}
        bind:value={query}
        autocomplete="off"
      />
    </div>
    <div>
      <label for="model-author" class="mb-1 block text-xs font-medium text-atlas-muted">
        {t(locale, 'models.authorLabel')}
      </label>
      <SelectMenu
        id="model-author"
        ariaLabel={t(locale, 'models.authorLabel')}
        options={authorOptions}
        bind:value={authorUid}
      />
    </div>
  </div>

  <div class="flex flex-wrap items-center gap-3 text-sm">
    <span data-model-results class="font-medium text-atlas-ink-soft" aria-live="polite">
      {t(locale, 'models.results', { count: filtered.length })}
    </span>
    <button type="button" class="atlas-btn px-2 py-1 text-xs" onclick={clearFilters} disabled={!hasFilters}>
      {t(locale, 'models.clear')}
    </button>
    <span class="text-xs text-atlas-faint md:hidden">{t(locale, 'models.mobileHint')}</span>
  </div>

  {#if filtered.length === 0}
    <div class="atlas-card p-8 text-center">
      <p class="font-medium text-atlas-ink-soft">{t(locale, 'models.noResults')}</p>
      <p class="mt-1 text-sm text-atlas-faint">{t(locale, 'models.noResultsHint')}</p>
    </div>
  {:else}
    <div class="atlas-card overflow-x-auto">
      <table class="w-full min-w-[720px] border-collapse text-left text-sm">
        <thead class="bg-atlas-soft text-xs text-atlas-muted uppercase">
          <tr>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thModel')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thFile')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thHash')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thUsages')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thActions')}</th>
          </tr>
        </thead>
        <tbody>
          {#each groups as group (group.key)}
            <tr id={group.id} class="scroll-mt-24 border-t border-atlas-border bg-atlas-soft/70">
              <th colspan="5" scope="colgroup" class="px-3 py-1.5 text-left text-xs font-semibold text-atlas-muted">
                <span class="font-mono tracking-wide text-atlas-ink-soft">{group.label}</span>
                <span class="ml-1.5 font-normal text-atlas-faint">
                  {t(locale, 'models.groupCount', { count: group.rows.length })}
                </span>
              </th>
            </tr>
            {#each group.rows as model (model.model_key)}
            {@const hasHash = isSha256Hash(model.sha256)}
            {@const civitaiHref = buildCivitaiSearchUrl(model.marker, model.sha256)}
            {@const isOpen = Boolean(expanded[model.model_key])}
            <tr id={`model-${encodeURIComponent(model.model_key)}`} class="border-t border-atlas-border align-top">
              <td class="max-w-[240px] px-3 py-3">
                <p class="font-semibold break-words text-atlas-ink">
                  {model.marker}
                </p>
                <a href={civitaiHref} target="_blank" rel="noopener noreferrer" class="mt-1 inline-block text-xs">
                  {hasHash ? t(locale, 'models.civitaiHashSearch') : t(locale, 'models.civitaiSearch')} <span aria-hidden="true">↗</span>
                </a>
                <p class="mt-0.5 text-[11px] leading-snug text-atlas-faint">
                  {hasHash ? t(locale, 'models.civitaiHashNote') : t(locale, 'models.civitaiComputedNote')}
                </p>
              </td>
              <td class="px-3 py-3 font-mono text-xs break-all text-atlas-body">
                {model.filename ?? t(locale, 'models.fileNone')}
              </td>
              <td class="px-3 py-3">
                {#if model.sha256}
                  <code class="text-[11px] break-all text-atlas-muted" title={model.sha256}>{model.sha256.slice(0, 16)}…</code>
                {:else}
                  <span class="text-xs text-atlas-faint">{t(locale, 'models.hashNone')}</span>
                {/if}
              </td>
              <td class="px-3 py-3 text-sm tabular-nums text-atlas-ink-soft">{model.usages.length}</td>
              <td class="px-3 py-3">
                {#if model.usages.length > 0}
                  <button
                    type="button"
                    class="atlas-btn px-2 py-1 text-xs whitespace-nowrap"
                    aria-expanded={isOpen}
                    aria-controls={`usages-${model.model_key}`}
                    onclick={() => toggle(model.model_key)}
                  >
                    <span aria-hidden="true">{isOpen ? '▾' : '▸'}</span>
                    <span>
                      {isOpen
                        ? t(locale, 'models.hideUsages')
                        : t(locale, 'models.showUsages', { count: model.usages.length })}
                    </span>
                  </button>
                {:else}
                  <span class="text-xs text-atlas-faint">{t(locale, 'models.noUsages')}</span>
                {/if}
              </td>
            </tr>
            {#if isOpen}
              <tr id={`usages-${model.model_key}`} class="border-t border-atlas-border bg-atlas-soft/40">
                <td colspan="5" class="px-3 py-3">
                  <ul class="space-y-2">
                    {#each model.usages as usage (`${usage.author_uid}:${usage.article_id}:${usage.image_id}:${usage.stack_order}:${usage.source_node_id ?? ''}`)}
                      {@const weights = describeWeights(usage.strength_model, usage.strength_clip, locale)}
                      <li class="grid gap-2 rounded-md border border-atlas-border bg-atlas-surface p-3 text-xs sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_auto] sm:items-center">
                        <div class="min-w-0">
                          <p class="text-atlas-faint">{t(locale, 'models.usageArticle')}</p>
                          <a
                            href={localizedUrl(locale, defaultLocale, `${articlePathWithoutLocale(usage.author_uid, usage.article_id)}#image-${(usage.image_ordinal ?? 0) + 1}`)}
                            class="font-medium break-words"
                          >
                            {usage.article_title}
                          </a>
                          <p class="mt-0.5 text-atlas-faint">
                            {t(locale, 'models.usageAuthor')}: {usage.author_name} · {t(locale, 'detail.uid', { uid: usage.author_uid })}
                          </p>
                        </div>
                        <div class="flex flex-wrap gap-1.5">
                          {#each weights as weight}
                            <span class="atlas-chip bg-atlas-surface font-mono">{weight}</span>
                          {/each}
                          <span class="atlas-chip bg-atlas-surface">
                            {t(locale, 'models.usageStack')}: {usage.stack_order}
                          </span>
                          {#if usage.source_node_id}
                            <span class="atlas-chip bg-atlas-surface">
                              {t(locale, 'detail.node', { node: usage.source_node_id })}
                            </span>
                          {/if}
                        </div>
                        <div class="text-atlas-muted sm:text-right">
                          {#if usage.image_ordinal !== null}
                            {t(locale, 'models.imageOrdinal', { index: usage.image_ordinal + 1 })}
                          {:else}
                            {usage.image_id}
                          {/if}
                        </div>
                      </li>
                    {/each}
                  </ul>
                </td>
              </tr>
            {/if}
            {/each}
          {/each}
        </tbody>
      </table>
    </div>
  {/if}

  <PageRail items={railItems} {locale} />
</section>