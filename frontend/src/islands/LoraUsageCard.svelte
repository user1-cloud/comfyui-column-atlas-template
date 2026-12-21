<script lang="ts">
  import { t } from '@/i18n';
  import { describeWeights } from '@/lib/format';
  import { buildCivitaiSearchUrl } from '@/lib/models';
  import { localizedUrl } from '@/lib/paths';
  import {
    civitaiStatusDescriptor,
    localStatusDescriptor,
    toneClasses,
  } from '@/lib/status';
  import type { LoraUsage, ModelMini } from '@/types/data';

  interface Props {
    usage: LoraUsage;
    model: ModelMini | null;
    locale: string;
    defaultLocale: string;
  }

  let { usage, model, locale, defaultLocale }: Props = $props();

  const weights = $derived(describeWeights(usage.strength_model, usage.strength_clip, locale));
  const title = $derived(
    model?.civitai_model_name || model?.marker || usage.model_key,
  );
  const localStatus = $derived(localStatusDescriptor(model?.local_status ?? 'not_checked'));
  const civitaiStatus = $derived(civitaiStatusDescriptor(model?.civitai_status ?? 'not_checked'));
  const modelHref = $derived(
    localizedUrl(locale, defaultLocale, `models/#model-${encodeURIComponent(usage.model_key)}`),
  );
  const verifiedCivitaiHref = $derived(model?.civitai_url ?? null);
  const civitaiHref = $derived(
    verifiedCivitaiHref ?? buildCivitaiSearchUrl(model?.marker ?? usage.model_key),
  );
</script>

<article class="rounded-md border border-atlas-border bg-atlas-soft/50 p-3" aria-label={title}>
  <div class="flex flex-wrap items-start justify-between gap-2">
    <div class="min-w-0">
      <h4 class="text-sm font-semibold break-all text-slate-900">{title}</h4>
      {#if model?.local_filename}
        <p class="mt-0.5 font-mono text-xs break-all text-slate-500">{model.local_filename}</p>
      {/if}
    </div>
    <a href={modelHref} class="shrink-0 text-xs font-medium">
      {t(locale, 'detail.modelDetails')}
    </a>
  </div>

  <div class="mt-1.5 space-y-1 text-xs">
    <p class="text-slate-500">
      <span class="font-medium text-slate-600">{t(locale, 'models.thHash')}:</span>
      {#if model?.sha256}
        <code class="break-all font-mono text-[11px] text-slate-600">{model.sha256}</code>
      {:else}
        <span>{t(locale, 'models.hashNone')}</span>
      {/if}
    </p>
    {#if model?.base_model}
      <p class="text-slate-500">
        <span class="font-medium text-slate-600">{t(locale, 'models.thBaseModel')}:</span>
        {model.base_model}
      </p>
    {/if}
    <p>
      <a href={civitaiHref} target="_blank" rel="noopener noreferrer" class="font-medium">
        {t(locale, 'models.civitaiOpen')} <span aria-hidden="true">↗</span>
      </a>
    </p>
    {#if !verifiedCivitaiHref}
      <p class="text-[11px] leading-snug text-slate-500">
        {t(locale, 'models.civitaiComputedNote')}
      </p>
    {/if}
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

  <div class="mt-2 flex flex-wrap gap-1.5">
    <span class={(['inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-xs font-medium', toneClasses(localStatus.tone)]).join(' ')}>
      <span aria-hidden="true">{localStatus.glyph}</span>{t(locale, localStatus.key)}
    </span>
    <span class={(['inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-xs font-medium', toneClasses(civitaiStatus.tone)]).join(' ')}>
      <span aria-hidden="true">{civitaiStatus.glyph}</span>{t(locale, civitaiStatus.key)}
    </span>
  </div>
</article>