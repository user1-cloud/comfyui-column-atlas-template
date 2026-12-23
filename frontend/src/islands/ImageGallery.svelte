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

  // 桌面上图片不再固定不动：卡片滚动时，图片的屏幕纵坐标由滚动进度
  // 经分段 Hermite 平滑曲线插值得到——以约 14% 的滚动速度从视口中下部
  // 缓慢上漂到中上部，首尾缓入缓出并自然衔接普通滚动。
  const DRIFT_SPEED = 0.14; // 缓慢漂移时相对滚动的速度
  const BLEND = 0.16; // 首尾缓入、缓出段在全程中的占比
  const EDGE_TOP = 80; // 避开吸顶导航（5rem）
  const EDGE_BOTTOM = 16;
  const DESKTOP_QUERY = '(min-width: 64rem)';
  const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';
  const CURVE_SLOPE = 1 / (1 - BLEND); // 中段 offset 对归一路程的斜率
  const ROOM_RATIO = (1 - DRIFT_SPEED) * (1 - BLEND); // 可用余量占整段滚动距离的比例

  let figures: (HTMLElement | undefined)[] = [];
  let pins: (HTMLElement | undefined)[] = [];
  let frame = 0;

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

  function clamp01(value: number): number {
    return value < 0 ? 0 : value > 1 ? 1 : value;
  }

  // 归一路程 u∈[0,1] → 位移比例 F(u)。
  // 首尾段为二次缓入缓出（斜率 0→CURVE_SLOPE 与 CURVE_SLOPE→0），中段斜率恒定，
  // 因此屏幕位置对滚动是一阶连续（C1）的，且全程单调向上、不回头、不顿挫。
  function curve(u: number): number {
    if (u <= 0) return 0;
    if (u >= 1) return 1;
    if (u < BLEND) return (CURVE_SLOPE * u * u) / (2 * BLEND);
    if (u <= 1 - BLEND) return CURVE_SLOPE * (BLEND / 2 + (u - BLEND));
    const rest = 1 - u;
    return 1 - (CURVE_SLOPE * rest * rest) / (2 * BLEND);
  }

  function updateGallery(): void {
    frame = 0;
    if (typeof window === 'undefined') return;
    const matches =
      typeof window.matchMedia === 'function'
        ? (query: string) => window.matchMedia(query).matches
        : () => false;
    const animate = matches(DESKTOP_QUERY) && !matches(REDUCED_MOTION_QUERY);
    const viewport = window.innerHeight;
    const scrollY = window.scrollY || 0;

    for (const pin of pins) {
      if (!pin) continue;
      if (!animate) {
        if (pin.style.transform) pin.style.transform = '';
        continue;
      }
      const cell = pin.parentElement;
      const media = pin.querySelector<HTMLElement>('[data-gallery-media]');
      if (!cell || !media) continue;

      const imgHeight = media.offsetHeight;
      const pinHeight = pin.offsetHeight;
      const cellRect = cell.getBoundingClientRect();
      const room = cellRect.height - pinHeight;
      if (imgHeight <= 0 || pinHeight <= 0 || room <= 24) {
        if (pin.style.transform) pin.style.transform = '';
        continue;
      }

      const trip = room / ROOM_RATIO; // 缓漂段的滚动路程
      const fullDrift = trip - room;
      const maxDrift = Math.min(
        viewport - 2 * EDGE_BOTTOM + imgHeight - 2 * pinHeight,
        viewport - imgHeight - 2 * EDGE_TOP,
      );
      const drift = Math.min(fullDrift, maxDrift);
      if (drift <= 16) {
        if (pin.style.transform) pin.style.transform = '';
        continue;
      }
      const offsetRoom = trip - drift;
      const startTop = viewport / 2 + drift / 2 - imgHeight / 2; // 缓漂开始时块顶的屏幕位置
      const startScroll = cellRect.top + scrollY - startTop;
      const u = clamp01((scrollY - startScroll) / trip);
      const offset = u >= 1 ? offsetRoom : offsetRoom * curve(u);
      pin.style.transform = offset > 0.01 ? `translate3d(0, ${offset.toFixed(2)}px, 0)` : '';
    }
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
          <div class="gallery-pin space-y-2" {@attach trackPin(i)}>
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
  .gallery-pin {
    will-change: transform;
  }

  @media (prefers-reduced-motion: reduce) {
    .gallery-pin {
      transform: none !important;
      will-change: auto;
    }
  }
</style>