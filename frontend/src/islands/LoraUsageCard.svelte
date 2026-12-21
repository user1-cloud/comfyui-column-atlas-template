<script lang="ts">
  import { t } from '@/i18n';
  import { describeWeights } from '@/lib/format';
  import { buildCivitaiSearchUrl, isSha256Hash } from '@/lib/models';
  import { localizedUrl } from '@/lib/paths';
  import type { LoraUsage, ModelMini } from '@/types/data';

  interface Props {
    usage: LoraUsage;
    model: ModelMini | null;
    locale: string;
    defaultLocale: string;
  }

  let { usage, model, locale, defaultLocale }: Props = $props();

  const weights = $derived(describeWeights(usage.strength_model, usage.strength_clip, locale));
  const marker = $derived(model?.marker || usage.marker || usage.model_key);
  const filename = $derived(model?.filename ?? usage.filename ?? null);
  const sha256 = $derived(model?.sha256 ?? usage.sha256 ?? null);
  const modelHref = $derived(
    localizedUrl(locale, defaultLocale, `models/#model-${encodeURIComponent(usage.model_key)}`),
  );
  const hasHash = $derived(isSha256Hash(sha256));
  const civitaiHref = $derived(buildCivitaiSearchUrl(marker, sha256));
</script>

<article class="rounded-md border border-atlas-border bg-atlas-soft/50 px-3 py-2.5" aria-label={marker}>
  <div class="flex flex-wrap items-start justify-between gap-x-2 gap-y-0.5">
    <div class="min-w-0">
      <h4 class="text-sm leading-snug font-semibold break-all text-atlas-ink">{marker}</h4>
      {#if filename}
        <p class="mt-0.5 font-mono text-[11px] leading-snug break-all text-atlas-faint">{filename}</p>
      {/if}
    </div>
    <a href={modelHref} class="shrink-0 text-xs font-medium">
      {t(locale, 'detail.modelDetails')}
    </a>
  </div>

  <div class="mt-1.5 flex flex-wrap gap-1.5">
    {#each weights as weight}
      <span class="atlas-chip bg-atlas-surface font-mono">{weight}</span>
    {/each}
    <span class="atlas-chip bg-atlas-surface">{t(locale, 'detail.stackOrder', { order: usage.stack_order })}</span>
    {#if usage.source_node_id}
      <span class="atlas-chip bg-atlas-surface">{t(locale, 'detail.node', { node: usage.source_node_id })}</span>
    {/if}
  </div>

  <div class="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
    <a href={civitaiHref} target="_blank" rel="noopener noreferrer" class="font-medium">
      {hasHash ? t(locale, 'models.civitaiHashSearch') : t(locale, 'models.civitaiSearch')} <span aria-hidden="true">↗</span>
    </a>
    {#if sha256}
      <details class="group/sha min-w-0 open:basis-full">
        <summary class="inline-flex cursor-pointer list-none items-center gap-1 text-atlas-faint hover:text-atlas-body">
          <span class="font-medium text-atlas-muted">{t(locale, 'models.thHash')}</span>
          <span aria-hidden="true" class="inline-block transition-transform group-open/sha:rotate-90">▸</span>
        </summary>
        <code class="mt-1 block break-all rounded-sm bg-atlas-surface px-2 py-1 font-mono text-[11px] leading-snug text-atlas-muted">{sha256}</code>
      </details>
    {:else}
      <span class="text-atlas-faint">
        <span class="font-medium text-atlas-muted">{t(locale, 'models.thHash')}:</span>
        {t(locale, 'models.hashNone')}
      </span>
    {/if}
  </div>
  <p class="mt-1 text-[11px] leading-snug text-atlas-faint">
    {hasHash ? t(locale, 'models.civitaiHashNote') : t(locale, 'models.civitaiComputedNote')}
  </p>
</article>