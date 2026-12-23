<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { t } from '@/i18n';
  import type { RailItem } from '@/lib/rail';

  interface Props {
    items: RailItem[];
    locale: string;
  }

  let { items, locale }: Props = $props();

  let activeId = $state<string | null>(null);
  let frame = 0;

  const total = $derived(items.length);
  const activeIndex = $derived(Math.max(0, items.findIndex((item) => item.id === activeId)));

  function pad(value: number): string {
    return String(value).padStart(2, '0');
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
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
    history.replaceState(null, '', `#${item.id}`);
  }

  onMount(() => {
    const hash = decodeURIComponent(window.location.hash.slice(1));
    if (hash && items.some((item) => item.id === hash)) {
      activeId = hash;
    }
    updateActive();
    window.addEventListener('scroll', handleScroll, { passive: true });
    window.addEventListener('resize', handleScroll);
    return () => {
      window.removeEventListener('scroll', handleScroll);
      window.removeEventListener('resize', handleScroll);
      if (frame) cancelAnimationFrame(frame);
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
  <nav class="page-rail" aria-label={t(locale, 'rail.label')} data-page-rail>
    <p class="page-rail-counter" aria-hidden="true">
      <span class="page-rail-current">{pad(activeIndex + 1)}</span>
      <span class="page-rail-slash">/</span>
      <span class="page-rail-total">{pad(total)}</span>
    </p>
    <ol class="page-rail-list">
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
          >
            <span class="page-rail-tip" aria-hidden="true">
              <span class="page-rail-tip-label">{item.label}</span>
              {#if item.hint}
                <span class="page-rail-tip-hint">{item.hint}</span>
              {/if}
            </span>
            <span class="page-rail-bar" aria-hidden="true"></span>
          </a>
        </li>
      {/each}
    </ol>
  </nav>
{/if}

<style>
  .page-rail {
    position: fixed;
    top: 50%;
    left: max(0.625rem, calc((100vw - 72rem) / 2 - 4.25rem));
    z-index: 20;
    display: none;
    width: 3.5rem;
    transform: translateY(-50%);
    flex-direction: column;
    align-items: flex-end;
    gap: 0.625rem;
    user-select: none;
    pointer-events: none;
  }

  @media (min-width: 1280px) {
    .page-rail {
      display: flex;
    }
  }

  .page-rail-counter {
    display: flex;
    align-items: baseline;
    justify-content: flex-end;
    gap: 0.2rem;
    width: 100%;
    margin: 0;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 0.6875rem;
    font-variant-numeric: tabular-nums;
    letter-spacing: 0.08em;
    line-height: 1;
    color: var(--atlas-subtle);
  }

  .page-rail-current {
    font-size: 0.8125rem;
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
    gap: 2px;
    width: 100%;
    margin: 0;
    padding: 0;
    list-style: none;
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
    height: 12px;
    text-decoration: none;
    pointer-events: auto;
  }

  .page-rail-link:focus-visible {
    outline: none;
  }

  .page-rail-bar {
    display: block;
    width: 14px;
    height: 3px;
    border-radius: 999px;
    background: var(--atlas-subtle);
    opacity: 0.55;
    transition:
      width 0.18s ease,
      height 0.18s ease,
      background-color 0.18s ease,
      opacity 0.18s ease,
      box-shadow 0.18s ease;
  }

  .page-rail-link:hover .page-rail-bar,
  .page-rail-link:focus-visible .page-rail-bar {
    width: 22px;
    background: var(--atlas-muted);
    opacity: 0.95;
  }

  .page-rail-link:focus-visible .page-rail-bar {
    outline: 2px solid var(--atlas-accent);
    outline-offset: 3px;
  }

  .page-rail-link.is-active .page-rail-bar {
    width: 32px;
    height: 4px;
    background: var(--atlas-accent);
    opacity: 1;
    box-shadow: 0 0 0 3px var(--atlas-accent-soft);
  }

  .page-rail-tip {
    position: absolute;
    top: 50%;
    left: calc(100% + 0.4rem);
    display: flex;
    flex-direction: column;
    gap: 2px;
    max-width: 15rem;
    padding: 0.4rem 0.6rem;
    border: 1px solid var(--atlas-border);
    border-radius: 0.5rem;
    background: var(--atlas-surface);
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    opacity: 0;
    visibility: hidden;
    transform: translate(-4px, -50%);
    transition:
      opacity 0.15s ease,
      transform 0.15s ease,
      visibility 0.15s ease;
    pointer-events: none;
    white-space: nowrap;
  }

  .page-rail-link:hover .page-rail-tip,
  .page-rail-link:focus-visible .page-rail-tip {
    opacity: 1;
    visibility: visible;
    transform: translate(0, -50%);
  }

  .page-rail-tip-label {
    max-width: 14rem;
    overflow: hidden;
    font-size: 0.75rem;
    font-weight: 600;
    line-height: 1.3;
    color: var(--atlas-ink);
    text-overflow: ellipsis;
  }

  .page-rail-tip-hint {
    font-size: 0.6875rem;
    line-height: 1.3;
    color: var(--atlas-faint);
  }

  @media (prefers-reduced-motion: reduce) {
    .page-rail-bar,
    .page-rail-tip {
      transition: none;
    }
  }
</style>