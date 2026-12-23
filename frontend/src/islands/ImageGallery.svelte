<script lang="ts">
  import { onMount } from 'svelte';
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

  // 图片在卡片里滚动时固定在视口正中（而不是吸在顶部），
  // 并用一条随滚动进度平滑插值的细线提示当前读到这张卡片的哪里。
  const PIN_MIN_TOP = 80; // 避开顶部吸顶导航（5rem）
  const PIN_BOTTOM_GAP = 16;
  const PIN_SETTLE = 0.16;
  const DESKTOP_QUERY = '(min-width: 64rem)';
  const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

  let figures: (HTMLElement | undefined)[] = [];
  let pins: (HTMLElement | undefined)[] = [];
  let fills: (HTMLElement | undefined)[] = [];
  let frame = 0;
  const pinTops = new Map<number, number>();
  const shownProgress = new Map<number, number>();

  function trackFigure(index: number) {
    return (node: HTMLElement): void => {
      figures[index] = node;
    };
  }

  function trackPin(index: number) {
    return (node: HTMLElement): void => {
      pins[index] = node;
    };
  }

  function trackFill(index: number) {
    return (node: HTMLElement): void => {
      fills[index] = node;
    };
  }

  function clamp01(value: number): number {
    return value < 0 ? 0 : value > 1 ? 1 : value;
  }

  function smoothCurve(value: number): number {
    // 平滑曲线插值（smoothstep）：进度线加速→减速，而不是生硬地线性推进。
    return value * value * (3 - 2 * value);
  }

  function updateGallery(): void {
    frame = 0;
    if (typeof window === 'undefined') return;
    const matches =
      typeof window.matchMedia === 'function'
        ? (query: string) => window.matchMedia(query).matches
        : () => false;
    if (!matches(DESKTOP_QUERY)) return;

    const reduceMotion = matches(REDUCED_MOTION_QUERY);
    const viewport = window.innerHeight;
    let animating = false;

    for (let index = 0; index < figures.length; index += 1) {
      const figure = figures[index];
      const pin = pins[index];
      const fill = fills[index];
      if (!figure || !pin || !fill) continue;
      const cell = pin.parentElement;
      if (!cell) continue;

      const media = pin.querySelector<HTMLElement>('[data-gallery-media]');
      const focusHeight = media?.offsetHeight ?? pin.offsetHeight;
      const pinHeight = pin.offsetHeight;
      const upper = Math.max(0, viewport - PIN_BOTTOM_GAP - pinHeight);
      let top = viewport / 2 - focusHeight / 2;
      top = Math.min(Math.max(top, Math.min(PIN_MIN_TOP, upper)), upper);
      const rounded = Math.round(top);
      if (pinTops.get(index) !== rounded) {
        pinTops.set(index, rounded);
        pin.style.setProperty('--pin-top', `${rounded}px`);
      }

      const bar = fill.parentElement;
      const rect = cell.getBoundingClientRect();
      const room = rect.height - pinHeight;
      const hasRoom = room > 8;
      if (bar) bar.style.opacity = hasRoom ? '1' : '0';

      // 图片中心到达视口中心后开始吸住，并在卡片读完时自然离开。
      const raw = hasRoom ? clamp01((rounded - rect.top) / room) : 0;
      const target = smoothCurve(raw);
      const current = shownProgress.get(index) ?? 0;
      const next = reduceMotion ? target : current + (target - current) * PIN_SETTLE;
      const settled = Math.abs(target - next) < 0.001;
      const value = settled ? target : next;
      shownProgress.set(index, value);
      if (!settled) animating = true;
      fill.style.transform = `scaleX(${value.toFixed(4)})`;
    }

    if (animating) frame = requestAnimationFrame(updateGallery);
  }

  function requestUpdate(): void {
    if (frame) return;
    frame = requestAnimationFrame(updateGallery);
  }

  onMount(() => {
    updateGallery();
    window.addEventListener('scroll', requestUpdate, { passive: true });
    window.addEventListener('resize', requestUpdate);
    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(requestUpdate);
      for (const figure of figures) if (figure) observer.observe(figure);
      for (const pin of pins) if (pin) observer.observe(pin);
    }
    return () => {
      window.removeEventListener('scroll', requestUpdate);
      window.removeEventListener('resize', requestUpdate);
      observer?.disconnect();
      if (frame) cancelAnimationFrame(frame);
    };
  });
</script>

<div class="space-y-4">
  <p class="text-sm text-atlas-faint">{t(locale, 'image.dialogHint')}</p>
  {#each images as image, i (image.image_id)}
    {@const shown = image.derivatives?.preview ?? null}
    <figure class="atlas-card scroll-mt-24" id={`image-${image.ordinal + 1}`} {@attach trackFigure(i)}>
      <div class="flex flex-wrap items-center gap-2 border-b border-atlas-border px-4 py-3">
        <h3 class="text-sm font-semibold text-atlas-ink">
          {t(locale, 'models.imageOrdinal', { index: image.ordinal + 1 })}
        </h3>
      </div>

      <div class="grid gap-4 p-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] lg:items-start">
        <div class="min-w-0 lg:self-stretch">
          <div class="gallery-pin space-y-2 lg:sticky lg:self-start" {@attach trackPin(i)}>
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
                  data-gallery-media
                  class="mx-auto h-auto max-h-[calc(100vh-12rem)] w-auto max-w-full object-contain transition group-hover:opacity-95"
                />
              </button>
            {:else}
              <div
                class="flex h-40 items-center justify-center rounded-md border border-dashed border-atlas-border bg-atlas-soft text-sm text-atlas-faint"
                data-gallery-media
              >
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
            <div
              class="gallery-progress hidden h-[3px] w-full overflow-hidden rounded-full bg-atlas-border lg:block"
              aria-hidden="true"
            >
              <span class="gallery-progress-fill" {@attach trackFill(i)}></span>
            </div>
          </div>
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

<style>
  /* Desktop: the pin sticks with its centre at the viewport centre once the image reaches it. */
  .gallery-pin {
    top: var(--pin-top, 5rem);
  }

  .gallery-progress {
    transition: opacity 0.2s ease;
  }

  .gallery-progress-fill {
    display: block;
    width: 100%;
    height: 100%;
    border-radius: inherit;
    background: var(--atlas-accent);
    transform: scaleX(0);
    transform-origin: 0 50%;
    will-change: transform;
  }

  @media (prefers-reduced-motion: reduce) {
    .gallery-progress {
      transition: none;
    }
  }
</style>