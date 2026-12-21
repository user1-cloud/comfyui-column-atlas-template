<script lang="ts">
  import { t } from '@/i18n';
  import {
    collectBaseModels,
    collectUsageAuthors,
    EMPTY_MODEL_FILTERS,
    filterModels,
    type ModelFilters,
  } from '@/lib/filter';
  import { describeWeights } from '@/lib/format';
  import { buildCivitaiSearchUrl } from '@/lib/models';
  import { articlePathWithoutLocale, localizedUrl } from '@/lib/paths';
  import {
    civitaiStatusDescriptor,
    localStatusDescriptor,
    toneClasses,
  } from '@/lib/status';
  import type { ModelRow } from '@/types/data';

  interface Props {
    locale: string;
    defaultLocale: string;
    models: ModelRow[];
  }

  let { locale, defaultLocale, models }: Props = $props();

  let query = $state('');
  let authorUid = $state('');
  let localStatus = $state('');
  let civitaiStatus = $state('');
  let baseModel = $state('');
  let expanded = $state<Record<string, boolean>>({});

  const authors = $derived(collectUsageAuthors(models));
  const baseModels = $derived(collectBaseModels(models));
  const filters = $derived<ModelFilters>({
    query,
    authorUid,
    localStatus,
    civitaiStatus,
    baseModel,
  });
  const filtered = $derived(filterModels(models, filters));
  const hasFilters = $derived(
    Boolean(query.trim() || authorUid || localStatus || civitaiStatus || baseModel),
  );

  const localOptions = ['present', 'missing', 'not_checked'];
  const civitaiOptions = ['exact', 'derived', 'unmatched', 'not_checked', 'query_failed'];

  function toggle(key: string): void {
    expanded = { ...expanded, [key]: !expanded[key] };
  }

  function clearFilters(): void {
    query = EMPTY_MODEL_FILTERS.query;
    authorUid = EMPTY_MODEL_FILTERS.authorUid;
    localStatus = EMPTY_MODEL_FILTERS.localStatus;
    civitaiStatus = EMPTY_MODEL_FILTERS.civitaiStatus;
    baseModel = EMPTY_MODEL_FILTERS.baseModel;
  }
</script>

<section class="space-y-5" aria-label={t(locale, 'models.title')}>
  <div class="atlas-card grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
    <div class="sm:col-span-2">
      <label for="model-query" class="mb-1 block text-xs font-medium text-slate-600">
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
      <label for="model-author" class="mb-1 block text-xs font-medium text-slate-600">
        {t(locale, 'models.authorLabel')}
      </label>
      <select id="model-author" class="atlas-input" bind:value={authorUid}>
        <option value="">{t(locale, 'models.all')}</option>
        {#each authors as author (author.uid)}
          <option value={author.uid}>{author.name} · UID {author.uid}</option>
        {/each}
      </select>
    </div>
    <div>
      <label for="model-local" class="mb-1 block text-xs font-medium text-slate-600">
        {t(locale, 'models.localLabel')}
      </label>
      <select id="model-local" class="atlas-input" bind:value={localStatus}>
        <option value="">{t(locale, 'models.all')}</option>
        {#each localOptions as status (status)}
          <option value={status}>{t(locale, localStatusDescriptor(status).key)}</option>
        {/each}
      </select>
    </div>
    <div>
      <label for="model-civitai" class="mb-1 block text-xs font-medium text-slate-600">
        {t(locale, 'models.civitaiLabel')}
      </label>
      <select id="model-civitai" class="atlas-input" bind:value={civitaiStatus}>
        <option value="">{t(locale, 'models.all')}</option>
        {#each civitaiOptions as status (status)}
          <option value={status}>{t(locale, civitaiStatusDescriptor(status).key)}</option>
        {/each}
      </select>
    </div>
    <div>
      <label for="model-base" class="mb-1 block text-xs font-medium text-slate-600">
        {t(locale, 'models.baseModelLabel')}
      </label>
      <select id="model-base" class="atlas-input" bind:value={baseModel}>
        <option value="">{t(locale, 'models.all')}</option>
        {#each baseModels as name (name)}
          <option value={name}>{name}</option>
        {/each}
      </select>
    </div>
  </div>

  <div class="flex flex-wrap items-center gap-3 text-sm">
    <span class="font-medium text-slate-800" aria-live="polite">
      {t(locale, 'models.results', { count: filtered.length })}
    </span>
    <button type="button" class="atlas-btn px-2 py-1 text-xs" onclick={clearFilters} disabled={!hasFilters}>
      {t(locale, 'models.clear')}
    </button>
    <span class="text-xs text-slate-500 md:hidden">{t(locale, 'models.mobileHint')}</span>
  </div>

  {#if filtered.length === 0}
    <div class="atlas-card p-8 text-center">
      <p class="font-medium text-slate-800">{t(locale, 'models.noResults')}</p>
      <p class="mt-1 text-sm text-slate-500">{t(locale, 'models.noResultsHint')}</p>
    </div>
  {:else}
    <div class="atlas-card overflow-x-auto">
      <table class="w-full min-w-[980px] border-collapse text-left text-sm">
        <thead class="bg-atlas-soft text-xs text-slate-600 uppercase">
          <tr>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thModel')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thMarker')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thFile')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thHash')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thLocal')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thCivitai')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thBaseModel')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thUsages')}</th>
            <th scope="col" class="px-3 py-2.5 font-semibold">{t(locale, 'models.thActions')}</th>
          </tr>
        </thead>
        <tbody>
          {#each filtered as model (model.model_key)}
            {@const local = localStatusDescriptor(model.local_status)}
            {@const civitai = civitaiStatusDescriptor(model.civitai_status)}
            {@const verifiedCivitaiHref = model.civitai?.version_url ?? model.civitai?.model_url ?? null}
            {@const civitaiHref = verifiedCivitaiHref ?? buildCivitaiSearchUrl(model.marker)}
            {@const isOpen = Boolean(expanded[model.model_key])}
            <tr id={`model-${encodeURIComponent(model.model_key)}`} class="border-t border-atlas-border align-top">
              <td class="max-w-[240px] px-3 py-3">
                <p class="font-semibold break-words text-slate-900">
                  {model.civitai?.model_name || model.marker}
                </p>
                {#if model.civitai?.version_name}
                  <p class="mt-0.5 text-xs text-slate-500">
                    {t(locale, 'models.civitaiVersion')}: {model.civitai.version_name}
                  </p>
                {/if}
                {#if civitaiHref}
                  <a href={civitaiHref} target="_blank" rel="noopener noreferrer" class="mt-1 inline-block text-xs">
                    {t(locale, 'models.civitaiOpen')} <span aria-hidden="true">↗</span>
                  </a>
                  {#if !verifiedCivitaiHref}
                    <p class="mt-0.5 text-[11px] leading-snug text-slate-500">
                      {t(locale, 'models.civitaiComputedNote')}
                    </p>
                  {/if}
                {/if}
              </td>
              <td class="px-3 py-3 font-mono text-xs break-all text-slate-700">{model.marker}</td>
              <td class="px-3 py-3 font-mono text-xs break-all text-slate-700">
                {model.local_filename ?? t(locale, 'models.fileNone')}
              </td>
              <td class="px-3 py-3">
                {#if model.sha256}
                  <code class="text-[11px] break-all text-slate-600" title={model.sha256}>{model.sha256.slice(0, 16)}…</code>
                {:else}
                  <span class="text-xs text-slate-500">{t(locale, 'models.hashNone')}</span>
                {/if}
              </td>
              <td class="px-3 py-3">
                <span class={(['inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-xs font-medium whitespace-nowrap', toneClasses(local.tone)]).join(' ')}>
                  <span aria-hidden="true">{local.glyph}</span>{t(locale, local.key)}
                </span>
              </td>
              <td class="px-3 py-3">
                <span class={(['inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-xs font-medium whitespace-nowrap', toneClasses(civitai.tone)]).join(' ')}>
                  <span aria-hidden="true">{civitai.glyph}</span>{t(locale, civitai.key)}
                </span>
              </td>
              <td class="px-3 py-3 text-xs text-slate-700">
                {model.base_model ?? t(locale, 'models.fileNone')}
              </td>
              <td class="px-3 py-3 text-sm tabular-nums text-slate-800">{model.usages.length}</td>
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
                  <span class="text-xs text-slate-500">{t(locale, 'models.noUsages')}</span>
                {/if}
              </td>
            </tr>
            {#if isOpen}
              <tr id={`usages-${model.model_key}`} class="border-t border-atlas-border bg-atlas-soft/40">
                <td colspan="9" class="px-3 py-3">
                  <ul class="space-y-2">
                    {#each model.usages as usage (`${usage.author_uid}:${usage.article_id}:${usage.image_id}:${usage.stack_order}:${usage.source_node_id ?? ''}`)}
                      {@const weights = describeWeights(usage.strength_model, usage.strength_clip, locale)}
                      <li class="grid gap-2 rounded-md border border-atlas-border bg-atlas-surface p-3 text-xs sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_auto] sm:items-center">
                        <div class="min-w-0">
                          <p class="text-slate-500">{t(locale, 'models.usageArticle')}</p>
                          <a
                            href={localizedUrl(locale, defaultLocale, `${articlePathWithoutLocale(usage.author_uid, usage.article_id)}#image-${(usage.image_ordinal ?? 0) + 1}`)}
                            class="font-medium break-words"
                          >
                            {usage.article_title}
                          </a>
                          <p class="mt-0.5 text-slate-500">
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
                        <div class="text-slate-600 sm:text-right">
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
        </tbody>
      </table>
    </div>
  {/if}
</section>