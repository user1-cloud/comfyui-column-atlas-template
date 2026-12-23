<script lang="ts">
  import { t } from '@/i18n';
  import CopyButton from './CopyButton.svelte';

  interface Props {
    /** Visible label: prompt role chip text or a field name such as "SHA256". */
    label: string;
    text?: string | null;
    locale: string;
    /** Render the label as an atlas chip (prompt role) instead of a muted caption. */
    chip?: boolean;
    /** Optional secondary header text, e.g. the node id of a prompt. */
    meta?: string;
    /** Text shown when `text` is blank or missing. */
    emptyHint?: string;
  }

  let {
    label,
    text = '',
    locale,
    chip = false,
    meta = '',
    emptyHint = '',
  }: Props = $props();

  let open = $state(false);

  const uid = $props.id();
  const panelId = `${uid}-panel`;
  const hasText = $derived(Boolean(text && text.trim()));
  const displayText = $derived(text ?? '');
</script>

<div class="overflow-hidden rounded-md border border-atlas-border bg-atlas-soft/60">
  <button
    type="button"
    class="flex w-full flex-wrap items-center gap-2 px-3 py-2 text-left transition-colors hover:bg-atlas-soft"
    aria-expanded={open}
    aria-controls={panelId}
    onclick={() => (open = !open)}
  >
    {#if chip}
      <span class="atlas-chip">{label}</span>
    {:else}
      <span class="text-xs font-medium tracking-wide text-atlas-muted">{label}</span>
    {/if}
    {#if meta}
      <span class="text-xs text-atlas-faint">{meta}</span>
    {/if}
    <span
      class="ml-auto inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-sm text-xs text-atlas-faint transition-transform duration-150 {open
        ? 'rotate-90'
        : ''}"
      aria-hidden="true"
    >
      ▸
    </span>
  </button>

  {#if open}
    <div id={panelId} class="border-t border-atlas-border px-3 py-3">
      {#if hasText}
        <div class="copy-box">
          <pre
            class="max-h-96 overflow-auto rounded-sm bg-atlas-surface p-3 pr-20 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap text-atlas-ink-soft">{displayText}</pre>
          <div class="copy-slot">
            <CopyButton text={displayText} {locale} compact class="bg-atlas-surface/95 shadow-sm" />
          </div>
        </div>
      {:else if emptyHint}
        <p class="text-sm text-atlas-faint">{emptyHint}</p>
      {/if}
    </div>
  {/if}
</div>

<style>
  .copy-box {
    position: relative;
  }

  .copy-slot {
    position: absolute;
    top: 0.375rem;
    right: 0.375rem;
    opacity: 0;
    visibility: hidden;
    pointer-events: none;
    transition:
      opacity 0.15s ease,
      visibility 0.15s ease;
  }

  .copy-box:hover .copy-slot,
  .copy-box:focus-within .copy-slot {
    opacity: 1;
    visibility: visible;
    pointer-events: auto;
  }

  /* Touch devices have no hover: keep the copy action reachable. */
  @media (hover: none) {
    .copy-slot {
      opacity: 1;
      visibility: visible;
      pointer-events: auto;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .copy-slot {
      transition: none;
    }
  }
</style>