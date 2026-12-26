<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { t } from '@/i18n';
  import type { RailItem } from '@/lib/rail';

  interface Props {
    items: RailItem[];
    locale: string;
  }

  let { items, locale }: Props = $props();

  // 布局断点（CSS 像素，已自动计入系统缩放）：与首页三列布局的 lg（1024px）对齐——
  // 达到三列时右侧就用常驻导轨（1024–1360px 由 #main 预留右侧留白避免遮挡），
  // 更窄时才改用贴边悬浮刻度并启用自动收起。提示浮层只取决于设备是否支持悬停。
  const DESKTOP_QUERY = '(min-width: 1024px)';
  const IDLE_DELAY = 2500;
  const FLASH_DELAY = 1800;

  let activeId = $state<string | null>(null);
  let frame = 0;
  let idleTimer: ReturnType<typeof setTimeout> | undefined;
  let flashTimer: ReturnType<typeof setTimeout> | undefined;
  let compact = $state(false);
  let idleHidden = $state(true);
  let railEl = $state<HTMLElement | null>(null);
  let tipId = $state<string | null>(null);
  let tipTop = $state(0);

  const total = $derived(items.length);
  const activeIndex = $derived(Math.max(0, items.findIndex((item) => item.id === activeId)));
  const tipItem = $derived(items.find((item) => item.id === tipId) ?? null);

  function pad(value: number): string {
    return String(value).padStart(2, '0');
  }

  function clearIdleTimer(): void {
    if (idleTimer !== undefined) {
      clearTimeout(idleTimer);
      idleTimer = undefined;
    }
  }

  // 窄屏悬浮导轨：停止滚动一小段时间后自动收起，重新滚动或触碰导轨时立即出现。
  function scheduleIdle(): void {
    clearIdleTimer();
    if (!compact) return;
    idleTimer = setTimeout(() => {
      idleHidden = true;
    }, IDLE_DELAY);
  }

  function reveal(): void {
    if (!compact) return;
    idleHidden = false;
    scheduleIdle();
  }

  function clearFlashTimer(): void {
    if (flashTimer !== undefined) {
      clearTimeout(flashTimer);
      flashTimer = undefined;
    }
  }

  // 提示浮层挂在导轨外层、按目标刻度的位置单独定位，避免被可滚动的刻度列表裁切。
  function showTip(itemId: string, link: EventTarget | null): void {
    if (link instanceof Element && railEl) {
      const linkRect = link.getBoundingClientRect();
      const navRect = railEl.getBoundingClientRect();
      tipTop = linkRect.top + linkRect.height / 2 - navRect.top;
    }
    tipId = itemId;
  }

  function hideTip(itemId?: string): void {
    if (itemId && tipId !== itemId) return;
    tipId = null;
  }

  // 点导轨之外的任何地方立即收起。
  function handleOutsidePointer(event: PointerEvent): void {
    if (!compact || idleHidden) return;
    const target = event.target;
    if (railEl && target instanceof Node && railEl.contains(target)) return;
    clearIdleTimer();
    clearFlashTimer();
    hideTip();
    idleHidden = true;
  }

  function handleLinkPointerDown(event: PointerEvent, item: RailItem): void {
    reveal();
    // 触屏没有悬停：点按刻度跳转时短暂显示该项文字，鼠标交给 :hover / pointerenter。
    if (event.pointerType && event.pointerType !== 'mouse') {
      clearFlashTimer();
      showTip(item.id, event.currentTarget);
      flashTimer = setTimeout(() => {
        flashTimer = undefined;
        hideTip(item.id);
      }, FLASH_DELAY);
    }
  }

  function handleLinkPointerEnter(event: PointerEvent, item: RailItem): void {
    if (event.pointerType && event.pointerType !== 'mouse') return;
    if (compact) clearIdleTimer();
    showTip(item.id, event.currentTarget);
  }

  function handleLinkPointerLeave(event: PointerEvent, item: RailItem): void {
    if (event.pointerType && event.pointerType !== 'mouse') return;
    hideTip(item.id);
  }

  function handleNavPointerEnter(event: PointerEvent): void {
    if (event.pointerType && event.pointerType !== 'mouse') return;
    if (compact && !idleHidden) clearIdleTimer();
  }

  function handleNavPointerLeave(): void {
    if (compact) scheduleIdle();
  }

  function resolveActive(): string | null {
    if (items.length === 0) return null;
    const doc = document.documentElement;
    if (window.innerHeight + window.scrollY >= doc.scrollHeight - 4) {
      return items[items.length - 1].id;
    }
    const threshold = Math.min(window.innerHeight * 0.35, 240);
    let current = items[0].id;
    for (const item of items) {
      const el = document.getElementById(item.id);
      if (el && el.getBoundingClientRect().top <= threshold) {
        current = item.id;
      }
    }
    return current;
  }

  function updateActive(): void {
    const next = resolveActive();
    if (next && next !== activeId) activeId = next;
  }

  function handleScroll(): void {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      updateActive();
      reveal();
    });
  }

  function handleJump(event: MouseEvent, item: RailItem): void {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    ) {
      return;
    }
    const el = document.getElementById(item.id);
    if (!el) return;
    event.preventDefault();
    activeId = item.id;
    reveal();
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
    history.replaceState(null, '', `#${item.id}`);
  }

  onMount(() => {
    const desktop = window.matchMedia(DESKTOP_QUERY);
    const applyMode = (isDesktop: boolean) => {
      compact = !isDesktop;
      clearIdleTimer();
      clearFlashTimer();
      hideTip();
      // 窄屏默认处于隐藏状态，等滚动或触碰导轨后才出现；桌面端始终显示。
      idleHidden = !isDesktop;
    };
    applyMode(desktop.matches);
    const handleModeChange = (event: MediaQueryListEvent) => applyMode(event.matches);
    desktop.addEventListener('change', handleModeChange);

    const hash = decodeURIComponent(window.location.hash.slice(1));
    if (hash && items.some((item) => item.id === hash)) {
      activeId = hash;
    }
    updateActive();
    window.addEventListener('scroll', handleScroll, { passive: true });
    window.addEventListener('resize', handleScroll);
    window.addEventListener('pointerdown', handleOutsidePointer, { passive: true });
    return () => {
      desktop.removeEventListener('change', handleModeChange);
      window.removeEventListener('scroll', handleScroll);
      window.removeEventListener('resize', handleScroll);
      window.removeEventListener('pointerdown', handleOutsidePointer);
      if (frame) cancelAnimationFrame(frame);
      clearIdleTimer();
      clearFlashTimer();
    };
  });

  // Pages such as the home archive and model index change their slices while filtering.
  $effect(() => {
    const ids = items.map((item) => item.id).join('|');
    void ids;
    tick().then(() => {
      if (!items.some((item) => item.id === activeId)) {
        activeId = items[0]?.id ?? null;
      }
      updateActive();
    });
  });
</script>

{#if items.length > 0}
  <nav
    bind:this={railEl}
    class="page-rail"
    class:is-idle={compact && idleHidden}
    aria-label={t(locale, 'rail.label')}
    data-page-rail
    onpointerenter={handleNavPointerEnter}
    onpointerleave={handleNavPointerLeave}
  >
    <p class="page-rail-counter" aria-hidden="true">
      <span class="page-rail-current">{pad(activeIndex + 1)}</span>
      <span class="page-rail-slash">/</span>
      <span class="page-rail-total">{pad(total)}</span>
    </p>
    <ol class="page-rail-list" style:--rail-count={total}>
      {#each items as item, index (item.id)}
        {@const active = item.id === activeId}
        <li>
          <a
            class="page-rail-link"
            class:is-active={active}
            href={`#${item.id}`}
            aria-current={active ? 'location' : undefined}
            aria-label={t(locale, 'rail.jumpTo', {
              index: index + 1,
              total,
              label: item.label,
            })}
            onclick={(event) => handleJump(event, item)}
            onpointerdown={(event) => handleLinkPointerDown(event, item)}
            onpointerenter={(event) => handleLinkPointerEnter(event, item)}
            onpointerleave={(event) => handleLinkPointerLeave(event, item)}
            onfocus={(event) => {
              reveal();
              showTip(item.id, event.currentTarget);
            }}
            onblur={() => hideTip(item.id)}
          >
            <span class="page-rail-bar" aria-hidden="true"></span>
          </a>
        </li>
      {/each}
    </ol>
    {#if tipItem}
      <p class="page-rail-tip" aria-hidden="true" style:top={`${tipTop}px`}>
        <span class="page-rail-tip-label">{tipItem.label}</span>
        {#if tipItem.hint}
          <span class="page-rail-tip-hint">{tipItem.hint}</span>
        {/if}
      </p>
    {/if}
  </nav>
{/if}

<style>
  /* 窄屏 / 手机：右侧贴边的悬浮刻度导轨（与桌面同款，不加底板），停止滚动后自动收起（.is-idle）。 */
  .page-rail {
    position: fixed;
    top: 50%;
    right: calc(0.375rem + env(safe-area-inset-right, 0px));
    z-index: 20;
    display: flex;
    width: auto;
    transform: translateY(-50%);
    flex-direction: column;
    align-items: flex-end;
    gap: 0.375rem;
    user-select: none;
    pointer-events: none;
    transition:
      opacity 0.2s ease,
      transform 0.2s ease,
      visibility 0s linear 0s;
  }

  .page-rail.is-idle {
    opacity: 0;
    visibility: hidden;
    transform: translate(0.75rem, -50%);
    transition:
      opacity 0.2s ease,
      transform 0.2s ease,
      visibility 0s linear 0.2s;
  }

  .page-rail-counter {
    display: flex;
    align-items: baseline;
    justify-content: flex-end;
    gap: 0.1rem;
    width: 100%;
    margin: 0;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 0.5625rem;
    font-variant-numeric: tabular-nums;
    letter-spacing: 0.04em;
    line-height: 1;
    color: var(--atlas-subtle);
    text-shadow:
      0 0 3px var(--atlas-bg),
      0 0 1px var(--atlas-bg);
  }

  .page-rail-current {
    font-size: 0.6875rem;
    font-weight: 700;
    color: var(--atlas-accent);
  }

  .page-rail-slash {
    opacity: 0.5;
  }

  .page-rail-list {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 0;
    width: 100%;
    max-height: calc(100dvh - 14rem);
    margin: 0;
    padding: 0;
    overflow-y: auto;
    overscroll-behavior: contain;
    list-style: none;
    scrollbar-width: none;
  }

  .page-rail-list::-webkit-scrollbar {
    display: none;
  }

  .page-rail-list li {
    display: flex;
    justify-content: flex-end;
    width: 100%;
  }

  .page-rail-link {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    width: 100%;
    /* 月份很多时自动压缩单条高度，尽量让整条导轨不超出视口；仍保留 16px 的最小点击高度。 */
    height: clamp(1rem, calc((100dvh - 14rem) / var(--rail-count, 12)), 1.5rem);
    padding: 0;
    text-decoration: none;
    pointer-events: auto;
  }

  .page-rail.is-idle .page-rail-link {
    pointer-events: none;
  }

  .page-rail-link:focus-visible {
    outline: none;
  }

  .page-rail-bar {
    display: block;
    width: 10px;
    height: 3px;
    border-radius: 999px;
    background: var(--atlas-subtle);
    opacity: 0.6;
    /* 无底板悬浮在卡片/图片上方时，用背景色细描边保证刻度可见。 */
    filter: drop-shadow(0 0 1px var(--atlas-bg)) drop-shadow(0 0 2px var(--atlas-bg));
    transition:
      width 0.18s ease,
      height 0.18s ease,
      background-color 0.18s ease,
      opacity 0.18s ease,
      box-shadow 0.18s ease;
  }

  .page-rail-link:hover .page-rail-bar,
  .page-rail-link:focus-visible .page-rail-bar {
    width: 14px;
    background: var(--atlas-muted);
    opacity: 0.95;
  }

  .page-rail-link:focus-visible .page-rail-bar {
    outline: 2px solid var(--atlas-accent);
    outline-offset: 3px;
  }

  .page-rail-link.is-active .page-rail-bar {
    width: 20px;
    height: 4px;
    background: var(--atlas-accent);
    opacity: 1;
    box-shadow: 0 0 0 2px var(--atlas-accent-soft);
  }

  /* 提示浮层：所有宽度共用，挂在刻度列表外层，按当前目标刻度垂直居中对齐、向左弹出。 */
  .page-rail-tip {
    position: absolute;
    right: calc(100% + 0.4rem);
    z-index: 1;
    display: flex;
    flex-direction: column;
    gap: 2px;
    max-width: 15rem;
    margin: 0;
    padding: 0.4rem 0.6rem;
    border: 1px solid var(--atlas-border);
    border-radius: 0.5rem;
    background: var(--atlas-surface);
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    transform: translateY(-50%);
    pointer-events: none;
    white-space: nowrap;
  }

  /* 桌面 / 三列及以上：固定在右侧留白里的刻度导轨（镜像原来的左侧样式），悬停提示向左弹出。 */
  @media (min-width: 1024px) {
    .page-rail {
      right: max(0.625rem, calc((100vw - 72rem) / 2 - 4.25rem));
      width: 3.5rem;
      max-width: none;
      padding: 0;
      border: 0;
      border-radius: 0;
      background: none;
      box-shadow: none;
      -webkit-backdrop-filter: none;
      backdrop-filter: none;
      transform: translateY(-50%);
      align-items: flex-start;
      gap: 0.625rem;
      transition: none;
    }

    .page-rail-counter {
      justify-content: flex-start;
      gap: 0.2rem;
      font-size: 0.6875rem;
      letter-spacing: 0.08em;
      text-shadow: none;
    }

    .page-rail-current {
      font-size: 0.8125rem;
    }

    .page-rail-list {
      align-items: flex-start;
      gap: 2px;
      max-height: none;
      overflow: visible;
    }

    .page-rail-list li {
      justify-content: flex-start;
    }

    .page-rail-link {
      justify-content: flex-start;
      height: 12px;
      padding: 0;
    }

    .page-rail-bar {
      width: 14px;
      opacity: 0.55;
      filter: none;
    }

    .page-rail-link:hover .page-rail-bar,
    .page-rail-link:focus-visible .page-rail-bar {
      width: 22px;
    }

    .page-rail-link.is-active .page-rail-bar {
      width: 32px;
      box-shadow: 0 0 0 3px var(--atlas-accent-soft);
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .page-rail,
    .page-rail.is-idle,
    .page-rail-bar {
      transition: none;
    }
  }
</style>