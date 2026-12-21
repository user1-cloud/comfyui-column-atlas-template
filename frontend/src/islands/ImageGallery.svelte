<script lang="ts">
  import { t } from '@/i18n';
  import { withBase } from '@/lib/paths';
  import { parseStatusDescriptor, toneClasses } from '@/lib/status';
  import type { ImageEntry, ModelMini } from '@/types/data';
  import Lightbox from './Lightbox.svelte';
  import LoraUsageCard from './LoraUsageCard.svelte';
  import PromptDisclosure from './PromptDisclosure.svelte';

  interface Props {
    locale: string;
    defaultLocale: string;
    title: string;
    images: ImageEntry[];
    models: Record<string, ModelMini>;
  }

  let { locale, defaultLocale, title, images, models }: Props = $props();
  let activeIndex = $state<number | null>(null);
</script>

<div class="space-y-4">
  <p class="text-sm text-slate-500">{t(locale, 'image.dialogHint')}</p>
  {#each images as image, i (image.image_id)}
    {@const status = parseStatusDescriptor(image.parse_status)}
    {@const preview = image.derivatives?.preview ?? null}
    {@const thumb = image.derivatives?.thumbnail ?? null}
    {@const shown = preview ?? thumb}
    <figure class="atlas-card overflow-hidden" id={`image-${image.ordinal + 1}`}>
      <div class="flex flex-wrap items-center gap-2 border-b border-atlas-border px-4 py-3">
        <h3 class="text-sm font-semibold text-slate-900">
          {t(locale, 'models.imageOrdinal', { index: image.ordinal + 1 })}
        </h3>
        <span class={(['inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-xs font-medium', toneClasses(status.tone)]).join(' ')}>
          <span aria-hidden="true">{status.glyph}</span>{t(locale, status.key)}
        </span>
        {#if image.has_workflow}
          <span class="atlas-chip">✓ {t(locale, 'detail.workflowImage')}</span>
        {:else}
          <span class="atlas-chip">– {t(locale, 'detail.plainImage')}</span>
        {/if}
        {#if !image.has_workflow}
          <span class="text-xs text-slate-500">{t(locale, 'detail.noWorkflow')}</span>
        {/if}
        <span class="ml-auto text-xs text-slate-500">
          {t(locale, 'detail.parseStatus', { status: t(locale, status.key) })}
        </span>
      </div>

      <div class="grid gap-4 p-4 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <div class="space-y-2">
          {#if shown}
            <button
              type="button"
              class="group block w-full overflow-hidden rounded-md border border-atlas-border bg-atlas-soft text-left"
              onclick={() => (activeIndex = i)}
              aria-label={t(locale, 'image.openPreview')}
            >
              <img
                src={withBase(shown.path)}
                alt={t(locale, 'image.alt', { title, index: image.ordinal + 1 })}
                width={shown.width}
                height={shown.height}
                loading="lazy"
                decoding="async"
                class="mx-auto h-auto max-h-[520px] w-auto max-w-full object-contain transition group-hover:opacity-95"
              />
            </button>
          {:else}
            <div class="flex h-40 items-center justify-center rounded-md border border-dashed border-atlas-border bg-atlas-soft text-sm text-slate-500">
              {t(locale, 'detail.noDerivative')}
            </div>
          {/if}
          <div class="flex flex-wrap items-center gap-2 text-xs text-slate-600">
            <a
              href={image.original_url}
              target="_blank"
              rel="noopener noreferrer"
              class="atlas-btn px-2 py-1 text-xs no-underline"
            >
              <span aria-hidden="true">↗</span>
              <span>{t(locale, 'detail.originalLink')}</span>
            </a>
            <span class="text-slate-400">{t(locale, 'a11y.bilibiliSource')}</span>
          </div>
          <p class="text-xs text-slate-500">{t(locale, 'detail.originalNote')}</p>
        </div>

        <div class="space-y-4">
          <section aria-label={t(locale, 'detail.promptTitle')}>
            <h4 class="mb-2 text-sm font-semibold text-slate-900">{t(locale, 'detail.promptTitle')}</h4>
            {#if image.prompt_entries.length > 0}
              <div class="space-y-2">
                {#each image.prompt_entries as entry, entryIndex (`${entry.role}-${entry.source_node_id}-${entryIndex}`)}
                  <PromptDisclosure
                    role={entry.role}
                    text={entry.text}
                    nodeId={entry.source_node_id}
                    {locale}
                  />
                {/each}
              </div>
            {:else}
              <p class="text-sm text-slate-500">{t(locale, 'detail.noWorkflow')}</p>
            {/if}
          </section>

          <section aria-label={t(locale, 'detail.loraTitle')}>
            <h4 class="mb-2 text-sm font-semibold text-slate-900">{t(locale, 'detail.loraTitle')}</h4>
            {#if image.lora_usages.length > 0}
              <div class="grid gap-2">
                {#each image.lora_usages as usage (usage.source_node_id + '-' + usage.stack_order + '-' + usage.model_key)}
                  <LoraUsageCard
                    {usage}
                    model={models[usage.model_key] ?? null}
                    {locale}
                    {defaultLocale}
                  />
                {/each}
              </div>
            {:else}
              <p class="text-sm text-slate-500">{t(locale, 'detail.loraNone')}</p>
            {/if}
          </section>

          <section aria-label={t(locale, 'detail.baseModels')}>
            <h4 class="mb-2 text-sm font-semibold text-slate-900">{t(locale, 'detail.baseModels')}</h4>
            {#if image.base_models.length > 0}
              <ul class="flex flex-wrap gap-2">
                {#each image.base_models as model (`${model.kind}-${model.name}`)}
                  <li class="atlas-chip bg-atlas-soft">
                    <span class="text-slate-500">{model.kind}</span>
                    <span class="font-mono text-slate-800 break-all">{model.name}</span>
                  </li>
                {/each}
              </ul>
            {:else}
              <p class="text-sm text-slate-500">{t(locale, 'detail.baseModelsNone')}</p>
            {/if}
          </section>
        </div>
      </div>
    </figure>
  {/each}
</div>

<Lightbox images={images} bind:index={activeIndex} {locale} {title} />