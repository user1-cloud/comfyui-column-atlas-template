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

  // 桌面上卡片滚动时，图片的屏幕纵坐标由滚动位置经分段 Hermite 平滑曲线
  // 插值得到：以约 14% 的滚动速度从视口中下部缓慢上漂到中上部，首尾缓入
  // 缓出并自然衔接普通滚动。
  //
  // 动画完全交给 CSS 滚动驱动动画（animation-timeline: scroll(root)），
  // 在合成器线程与滚动位置同帧更新，不会出现 JS 跟随滚动的位置滞后，
  // 停下即停；JS 只负责按布局测量每张卡片的区间与位移量。
  const DRIFT_SPEED = 0.14; // 默认缓慢漂移时相对滚动的速度
  const BLEND = 0.16; // 首尾缓入、缓出段在全程中的占比
  const EDGE_TOP = 80; // 漂移时图片块顶端至少离视口顶部这么远（避开吸顶导航）
  const EDGE_BOTTOM = 16;
  const MIN_DRIFT = 24; // 屏幕漂移距离太小就不做动画
  const MIN_MID_SPEED = 0.03; // 中段至少保留的向上速度，避免视口很矮时几乎不动或倒退
  const DESKTOP_QUERY = '(min-width: 64rem)';
  const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';
  const CURVE_SLOPE = 1 / (1 - BLEND); // 中段位移对归一路程的斜率
  const SLOW_RATIO = 1 - DRIFT_SPEED; // 中段屏幕速度 = 滚动速度 × SLOW_RATIO
  // 漂移量达到「卡片全部余量 room」时，中段速度 = 0.14 所需的屏幕漂移 D 与 room 之比
  const SHIFT_PER_DRIFT = SLOW_RATIO / (CURVE_SLOPE - SLOW_RATIO);
  const DRIFT_PER_ROOM = 1 / SHIFT_PER_DRIFT;
  // 中段速度不低于 MIN_MID_SPEED 所需的最小漂移 D / room
  const DRIFT_FOR_MIN_SPEED = CURVE_SLOPE / (1 - MIN_MID_SPEED) - 1;

  // 注意：animation-timeline / animation-range 写在内联 style 上而不是组件 CSS 里，
  // 因为构建期的 CSS 压缩器会把 animation-timeline 合并回 animation 简写，
  // 而浏览器不接受简写里带 scroll(root)，会导致整条动画声明失效。
  const VAR_SHIFT = '--gallery-shift';
  const DRIFT_CLASS = 'gallery-drift-on';

  let figures: (HTMLElement | undefined)[] = [];
  let pins: (HTMLElement | undefined)[] = [];
  let metas: ({ key: string; minRoom: number } | undefined)[] = [];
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

  function mediaMatches(query: string): boolean {
    return typeof window.matchMedia === 'function' && window.matchMedia(query).matches;
  }

  function supportsScrollTimeline(): boolean {
    return (
      typeof CSS !== 'undefined' &&
      typeof CSS.supports === 'function' &&
      CSS.supports('animation-timeline: scroll()')
    );
  }

  function readTranslateY(el: HTMLElement): number {
    try {
      const value = getComputedStyle(el).transform;
      if (!value || value === 'none') return 0;
      return new DOMMatrixReadOnly(value).m42 || 0;
    } catch {
      return 0;
    }
  }

  function clearDrift(pin: HTMLElement): void {
    if (pin.classList.contains(DRIFT_CLASS)) pin.classList.remove(DRIFT_CLASS);
    pin.style.removeProperty('animation-timeline');
    pin.style.removeProperty('animation-range-start');
    pin.style.removeProperty('animation-range-end');
    pin.style.removeProperty(VAR_SHIFT);
  }

  function updateGallery(): void {
    frame = 0;
    if (typeof window === 'undefined') return;
    const animate =
      mediaMatches(DESKTOP_QUERY) && !mediaMatches(REDUCED_MOTION_QUERY) && supportsScrollTimeline();

    if (!animate) {
      for (const pin of pins) if (pin) clearDrift(pin);
      return;
    }

    const viewport = window.innerHeight;
    const scrollY = window.scrollY || 0;

    pins.forEach((pin, index) => {
      if (!pin) return;
      const cell = pin.parentElement;
      const media = pin.querySelector<HTMLElement>('[data-gallery-media]');
      if (!cell || !media) {
        clearDrift(pin);
        return;
      }

      // 图片占位未就绪（无尺寸）时不启用
      const imgHeight = media.offsetHeight;
      const pinHeight = pin.offsetHeight;
      if (imgHeight <= 0 || pinHeight <= 0) {
        clearDrift(pin);
        return;
      }

      const cellRect = cell.getBoundingClientRect();
      const pinRect = pin.getBoundingClientRect();
      // 当前位移（CSS 动画可能正在应用）不影响自然布局位置，需要减掉
      const currentTy = readTranslateY(pin);
      const pinTopInCell = pinRect.top - cellRect.top - currentTy;
      // 可下移的最大距离：让图片块（含链接与说明）最终正好贴到卡片内容区底端
      const room = cellRect.height - pinTopInCell - pinHeight;

      // 同一宽度/视口高度下只记录出现过的最小余量：
      // 展开右侧提示词卡片只会让 room 变大，不应让图片突然跳位；收起后回到原值。
      const key = `${Math.round(cellRect.width)}|${viewport}`;
      let meta = metas[index];
      if (!meta || meta.key !== key) {
        meta = { key, minRoom: room };
        metas[index] = meta;
      } else if (room < meta.minRoom) {
        meta.minRoom = room;
      }
      const usableRoom = meta.minRoom;
      if (!(usableRoom >= MIN_DRIFT)) {
        clearDrift(pin);
        return;
      }

      const docTop = cellRect.top + scrollY + pinTopInCell;
      const scrollMax = Math.max(0, document.documentElement.scrollHeight - viewport);
      // 漂移开始瞬间块顶坐标（屏幕 px）的两个上限，都不能超过 docTop（否则起始滚动为负）：
      // - startMaxFull：整个块（图片 + 外链 + 说明）完整露在视口内；
      // - startMaxWide：浏览器放大后视口变矮时放宽，允许块底略低于视口，但图片至少 ~85% 可见。
      const startMaxFull = Math.min(viewport - EDGE_BOTTOM - pinHeight, docTop);
      const startMaxWide = Math.min(viewport - imgHeight * 0.15, docTop);
      const wideBand = startMaxWide - EDGE_TOP;
      if (wideBand <= 0) {
        clearDrift(pin);
        return;
      }

      // 块在漂移段结束时下移 shift = usableRoom，正好贴到卡片底端。
      // 屏幕位移 D 决定中段速度：默认 0.3843·room（中段 0.14×）。
      // 视口很矮（如浏览器放大到 150%+，但仍两列）时，为让图片在漂移开始时尽量完整可见，
      // 把 D 缩到「起点图片刚好贴视口底」的值，但绝不低于仍能保持正向慢速的下限。
      const preferredDrift = usableRoom * DRIFT_PER_ROOM;
      const minDriftForSpeed = usableRoom * DRIFT_FOR_MIN_SPEED;
      const visDrift = viewport - EDGE_TOP - imgHeight;
      const wantedDrift = Math.min(preferredDrift, Math.max(visDrift, minDriftForSpeed));
      // D 还受可用屏幕带与页面剩余滚动量限制（保证在页尾前走完）
      const pageAllowance = scrollMax - docTop + startMaxWide - usableRoom;
      const drift = Math.min(wantedDrift, wideBand, pageAllowance);
      if (!(drift >= MIN_DRIFT)) {
        clearDrift(pin);
        return;
      }
      // 只有页面剩余滚动量不足（接近页尾的极短页面）才会低于速度下限：
      // 此时保持 0.14× 速度并等比缩小位移量，避免出现几乎静止或倒退。
      let shift = usableRoom;
      if (drift < minDriftForSpeed) {
        shift = drift / DRIFT_PER_ROOM;
      }
      const travel = drift + shift; // 漂移段对应的滚动路程

      // 起点：块完整放得下时，在可用屏幕带内上下对称（漂移尽量围绕视口中部）；
      // 视口太矮放不下整个块时，取最靠上（图片最可见）的位置，即让终点块顶正好落在 EDGE_TOP。
      let startPinTop =
        startMaxFull >= EDGE_TOP + drift
          ? (startMaxFull + EDGE_TOP + drift) / 2
          : EDGE_TOP + drift;
      // 若卡片靠近页尾（对称/最上位置会来不及走完），把起点整体下移，使漂移正好在页尾收尾。
      const latestStartTop = docTop + travel - scrollMax;
      if (latestStartTop > startPinTop) startPinTop = latestStartTop;
      if (startPinTop > startMaxWide + 0.5) {
        clearDrift(pin);
        return;
      }

      const startScroll = docTop - startPinTop;
      if (startScroll < 0) {
        clearDrift(pin);
        return;
      }

      pin.style.setProperty('animation-timeline', 'scroll(root block)');
      pin.style.setProperty('animation-range-start', `${startScroll.toFixed(2)}px`);
      pin.style.setProperty('animation-range-end', `${(startScroll + travel).toFixed(2)}px`);
      pin.style.setProperty(VAR_SHIFT, `${shift.toFixed(2)}px`);
      if (!pin.classList.contains(DRIFT_CLASS)) pin.classList.add(DRIFT_CLASS);
    });
  }

  function requestUpdate(): void {
    if (frame) return;
    frame = requestAnimationFrame(updateGallery);
  }

  onMount(() => {
    requestUpdate();
    window.addEventListener('resize', requestUpdate);
    window.addEventListener('load', requestUpdate);

    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(requestUpdate);
      for (const figure of figures) if (figure) observer.observe(figure);
      for (const pin of pins) {
        if (!pin) continue;
        observer.observe(pin);
        if (pin.parentElement) observer.observe(pin.parentElement);
      }
    }
    if (document.fonts?.ready) void document.fonts.ready.then(requestUpdate);

    return () => {
      window.removeEventListener('resize', requestUpdate);
      window.removeEventListener('load', requestUpdate);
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
          <div class="gallery-pin gallery-drift-on space-y-2" {@attach trackPin(i)}>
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

  /* 分段二次 Hermite（C1）：0→16% 缓入（y=x²）、16%→84% 匀速、84%→100% 缓出（y=2x−x²），
     与 JS 里 curve() 的数学定义一致。位移量由每张卡片自己的 --gallery-shift 决定。 */
  @keyframes gallery-drift {
    0% {
      transform: translateY(0);
      animation-timing-function: cubic-bezier(0.3333, 0, 0.6667, 0.3333);
    }
    16% {
      transform: translateY(calc(var(--gallery-shift, 0px) * 0.095238));
      animation-timing-function: linear;
    }
    84% {
      transform: translateY(calc(var(--gallery-shift, 0px) * 0.904762));
      animation-timing-function: cubic-bezier(0.3333, 0.6667, 0.6667, 1);
    }
    100% {
      transform: translateY(var(--gallery-shift, 0px));
    }
  }

  @media (min-width: 64rem) and (prefers-reduced-motion: no-preference) {
    @supports (animation-timeline: scroll()) {
      /* 时间轴、区间与位移量由 JS 写入内联样式（见 updateGallery 的注释） */
      .gallery-pin.gallery-drift-on {
        animation: gallery-drift linear both;
      }
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .gallery-pin {
      transform: none !important;
      will-change: auto;
    }
  }
</style>