<script lang="ts">
  import { tick } from 'svelte';
  import { t } from '@/i18n';
  import { withBase } from '@/lib/paths';
  import type { ImageEntry } from '@/types/data';

  interface Props {
    images: ImageEntry[];
    index: number | null;
    locale: string;
    title: string;
  }

  let { images, index = $bindable(), locale, title }: Props = $props();
  let dialogEl: HTMLDivElement | undefined = $state();
  let closeEl: HTMLButtonElement | undefined = $state();
  let previouslyFocused: HTMLElement | null = null;

  const current = $derived(index !== null && index >= 0 && index < images.length ? images[index] : null);
  const previewPath = $derived(
    current ? current.derivatives?.preview?.path ?? current.derivatives?.thumbnail?.path ?? null : null,
  );
  const displayWidth = $derived(
    current ? current.derivatives?.preview?.width ?? current.width ?? undefined : undefined,
  );
  const displayHeight = $derived(
    current ? current.derivatives?.preview?.height ?? current.height ?? undefined : undefined,
  );

  function close(): void {
    index = null;
  }

  function step(delta: number): void {
    if (index === null || images.length === 0) return;
    index = (index + delta + images.length) % images.length;
  }

  function onKeydown(event: KeyboardEvent): void {
    if (index === null) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
      return;
    }
    if (event.key === 'ArrowLeft') {
      event.preventDefault();
      step(-1);
      return;
    }
    if (event.key === 'ArrowRight') {
      event.preventDefault();
      step(1);
      return;
    }
    if (event.key === 'Tab' && dialogEl) {
      const focusables = Array.from(
        dialogEl.querySelectorAll<HTMLElement>(
          'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
        ),
      );
      if (focusables.length === 0) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  }

  $effect(() => {
    if (index === null) return;
    previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const onWindowKeydown = (event: KeyboardEvent) => onKeydown(event);
    window.addEventListener('keydown', onWindowKeydown);
    tick().then(() => closeEl?.focus());
    return () => {
      window.removeEventListener('keydown', onWindowKeydown);
      previouslyFocused?.focus?.();
    };
  });
</script>

{#if current && index !== null}
  <div
    class="fixed inset-0 z-50 flex items-center justify-center bg-atlas-overlay p-3 sm:p-6"
    role="presentation"
    onclick={(event) => {
      if (event.target === event.currentTarget) close();
    }}
  >
    <div
      bind:this={dialogEl}
      role="dialog"
      aria-modal="true"
      aria-label={t(locale, 'lightbox.dialogLabel', { title })}
      class="flex max-h-full w-full max-w-5xl flex-col overflow-hidden rounded-lg border border-atlas-border bg-atlas-surface shadow-xl"
    >
      <div class="flex flex-wrap items-center gap-2 border-b border-atlas-border bg-atlas-surface px-4 py-3">
        <p class="text-sm font-medium text-atlas-ink-soft">
          {t(locale, 'lightbox.counter', { current: index + 1, total: images.length })}
        </p>
        <div class="ml-auto flex items-center gap-2">
          <button type="button" class="atlas-btn px-2 py-1 text-xs" onclick={() => step(-1)} aria-label={t(locale, 'lightbox.prev')}>
            <span aria-hidden="true">←</span>
            <span>{t(locale, 'lightbox.prev')}</span>
          </button>
          <button type="button" class="atlas-btn px-2 py-1 text-xs" onclick={() => step(1)} aria-label={t(locale, 'lightbox.next')}>
            <span>{t(locale, 'lightbox.next')}</span>
            <span aria-hidden="true">→</span>
          </button>
          <button
            type="button"
            bind:this={closeEl}
            class="atlas-btn px-2 py-1 text-xs"
            onclick={close}
            aria-label={t(locale, 'lightbox.close')}
          >
            <span aria-hidden="true">✕</span>
            <span>{t(locale, 'lightbox.close')}</span>
          </button>
        </div>
      </div>
      <div class="flex min-h-0 flex-1 items-center justify-center overflow-auto bg-atlas-soft p-3">
        {#if previewPath}
          <a
            href={current.original_url}
            target="_blank"
            rel="noopener noreferrer"
            title={t(locale, 'lightbox.original')}
            aria-label={t(locale, 'lightbox.original')}
            class="block cursor-pointer"
          >
            <img
              src={withBase(previewPath)}
              alt={t(locale, 'image.alt', { title, index: index + 1 })}
              width={displayWidth}
              height={displayHeight}
              class="max-h-[70vh] w-auto max-w-full rounded-md object-contain"
            />
          </a>
        {:else}
          <p class="p-8 text-sm text-atlas-faint">{t(locale, 'detail.noDerivative')}</p>
        {/if}
      </div>
      <div class="flex flex-wrap items-center gap-3 border-t border-atlas-border bg-atlas-surface px-4 py-3 text-xs text-atlas-muted">
        <a href={current.original_url} target="_blank" rel="noopener noreferrer" class="font-medium">
          {t(locale, 'lightbox.original')}
          <span aria-hidden="true">↗</span>
        </a>
      </div>
    </div>
  </div>
{/if}