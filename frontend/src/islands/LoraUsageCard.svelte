<script lang="ts">
  import { t } from '@/i18n';
  import { describeWeights } from '@/lib/format';
  import { buildCivitaiSearchUrl } from '@/lib/models';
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
  const civitaiHref = $derived(buildCivitaiSearchUrl(marker));
</script>

<article class="rounded-md border border-atlas-border bg-atlas-soft/50 p-3" aria-label={marker}>
  <div class="flex flex-wrap items-start justify-between gap-2">
    <div class="min-w-0">
      <h4 class="text-sm font-semibold break-all text-slate-900">{marker}</h4>
      {#if filename}
        <p class="mt-0.5 font-mono text-xs break-all text-slate-500">{filename}</p>
      {/if}
    </div>
    <a href={modelHref} class="shrink-0 text-xs font-medium">
      {t(locale, 'detail.modelDetails')}
    </a>
  </div>

  <div class="mt-1.5 space-y-1 text-xs">
    <p class="text-slate-500">
      <span class="font-medium text-slate-600">{t(locale, 'models.thHash')}:</span>
      {#if sha256}
        <code class="break-all font-mono text-[11px] text-slate-600">{sha256}</code>
      {:else}
        <span>{t(locale, 'models.hashNone')}</span>
      {/if}
    </p>
    <p>
      <a href={civitaiHref} target="_blank" rel="noopener noreferrer" class="font-medium">
        {t(locale, 'models.civitaiSearch')} <span aria-hidden="true">↗</span>
      </a>
    </p>
    <p class="text-[11px] leading-snug text-slate-500">
      {t(locale, 'models.civitaiComputedNote')}
    </p>
  </div>

  <div class="mt-2 flex flex-wrap gap-1.5">
    {#each weights as weight}
      <span class="atlas-chip bg-atlas-surface font-mono">{weight}</span>
    {/each}
    <span class="atlas-chip bg-atlas-surface">{t(locale, 'detail.stackOrder', { order: usage.stack_order })}</span>
    {#if usage.source_node_id}
      <span class="atlas-chip bg-atlas-surface">{t(locale, 'detail.node', { node: usage.source_node_id })}</span>
    {/if}
  </div>
</article>