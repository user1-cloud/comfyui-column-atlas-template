<script lang="ts">
  import { t } from '@/i18n';
  import { withBase } from '@/lib/paths';
  import type { ImageEntry, ModelMini } from '@/types/data';
  import Lightbox from './Lightbox.svelte';
  import LoraUsageCard from './LoraUsageCard.svelte';
  import TextDisclosure from './TextDisclosure.svelte';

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
  <p class="text-sm text-atlas-faint">{t(locale, 'image.dialogHint')}</p>
  {#each images as image, i (image.image_id)}
    {@const shown = image.derivatives?.preview ?? null}
    <figure class="atlas-card scroll-mt-24" id={`image-${image.ordinal + 1}`}>
      <div class="flex flex-wrap items-center gap-2 border-b border-atlas-border px-4 py-3">
        <h3 class="text-sm font-semibold text-atlas-ink">
          {t(locale, 'models.imageOrdinal', { index: image.ordinal + 1 })}
        </h3>
      </div>

      <div class="grid gap-4 p-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] lg:items-start">
        <div class="space-y-2 lg:sticky lg:top-20 lg:self-start">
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
                class="mx-auto h-auto max-h-[calc(100vh-12rem)] w-auto max-w-full object-contain transition group-hover:opacity-95"
              />
            </button>
          {:else}
            <div class="flex h-40 items-center justify-center rounded-md border border-dashed border-atlas-border bg-atlas-soft text-sm text-atlas-faint">
              {t(locale, 'detail.noDerivative')}
            </div>
          {/if}
          <div class="flex flex-wrap items-center gap-2 text-xs text-atlas-muted">
            <a
              href={image.original_url}
              target="_blank"
              rel="noopener noreferrer"
              class="atlas-btn px-2 py-1 text-xs no-underline"
            >
              <span aria-hidden="true">↗</span>
              <span>{t(locale, 'detail.originalLink')}</span>
            </a>
          </div>
          <p class="text-xs text-atlas-faint">{t(locale, 'detail.originalNote')}</p>
        </div>

        <div class="min-w-0 space-y-4">
          <section aria-label={t(locale, 'detail.promptTitle')}>
            <h4 class="mb-2 text-sm font-semibold text-atlas-ink">{t(locale, 'detail.promptTitle')}</h4>
            {#if image.prompt_entries.length > 0}
              <div class="space-y-2">
                {#each image.prompt_entries as entry, entryIndex (`${entry.role}-${entry.source_node_id}-${entryIndex}`)}
                  {@const roleLabel =
                    entry.role === 'positive'
                      ? t(locale, 'detail.promptPositive')
                      : entry.role === 'negative'
                        ? t(locale, 'detail.promptNegative')
                        : t(locale, 'detail.promptOther')}
                  <TextDisclosure
                    label={roleLabel}
                    text={entry.text}
                    meta={entry.source_node_id
                      ? t(locale, 'detail.node', { node: entry.source_node_id })
                      : undefined}
                    emptyHint={t(locale, 'detail.promptEmpty')}
                    chip
                    {locale}
                  />
                {/each}
              </div>
            {:else}
              <p class="text-sm text-atlas-faint">{t(locale, 'detail.promptNone')}</p>
            {/if}
          </section>

          <section aria-label={t(locale, 'detail.loraTitle')}>
            <h4 class="mb-2 text-sm font-semibold text-atlas-ink">{t(locale, 'detail.loraTitle')}</h4>
            {#if image.lora_usages.length > 0}
              <p class="mb-2 text-xs text-atlas-faint">{t(locale, 'models.civitaiComputedNote')}</p>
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
              <p class="text-sm text-atlas-faint">{t(locale, 'detail.loraNone')}</p>
            {/if}
          </section>

          <section aria-label={t(locale, 'detail.baseModels')}>
            <h4 class="mb-2 text-sm font-semibold text-atlas-ink">{t(locale, 'detail.baseModels')}</h4>
            {#if image.base_models.length > 0}
              <ul class="flex flex-wrap gap-2">
                {#each image.base_models as model (`${model.kind}-${model.name}`)}
                  <li class="atlas-chip bg-atlas-soft">
                    <span class="text-atlas-faint">{model.kind}</span>
                    <span class="font-mono text-atlas-ink-soft break-all">{model.name}</span>
                  </li>
                {/each}
              </ul>
            {:else}
              <p class="text-sm text-atlas-faint">{t(locale, 'detail.baseModelsNone')}</p>
            {/if}
          </section>
        </div>
      </div>
    </figure>
  {/each}
</div>

<Lightbox images={images} bind:index={activeIndex} {locale} {title} />