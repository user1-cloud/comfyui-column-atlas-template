<script lang="ts">
  import { t } from '@/i18n';
  import CopyButton from './CopyButton.svelte';

  interface Props {
    /** Visible label: prompt role chip text or a field name such as "SHA256". */
    label: string;
    text?: string | null;
    locale: string;
    /** Render the label as an atlas chip (prompt role) instead of a field caption. */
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

<div
  class="disclosure min-w-0 w-full max-w-full overflow-hidden rounded-lg border border-atlas-border-strong/80 bg-atlas-soft/60 shadow-sm"
  class:is-open={open}
>
  <button
    type="button"
    class="disclosure-header flex w-full min-w-0 items-center gap-2 px-3 py-2 text-left"
    aria-expanded={open}
    aria-controls={panelId}
    onclick={() => (open = !open)}
  >
    {#if chip}
      <span class="atlas-chip shrink-0">{label}</span>
    {:else}
      <span class="min-w-0 text-[13px] font-semibold tracking-wide text-atlas-ink">{label}</span>
    {/if}
    {#if meta}
      <span class="min-w-0 truncate text-xs text-atlas-faint">{meta}</span>
    {/if}
    <span class="disclosure-chevron ml-auto" aria-hidden="true">
      <svg
        viewBox="0 0 20 20"
        class="h-3.5 w-3.5"
        fill="none"
        stroke="currentColor"
        stroke-width="2.2"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <path d="m5 7.5 5 5 5-5" />
      </svg>
    </span>
  </button>

  {#if open}
    <div id={panelId} class="disclosure-panel min-w-0 border-t border-atlas-border px-3 py-2.5">
      {#if hasText}
        <div class="copy-box min-w-0">
          <pre
            class="disclosure-text max-h-80 w-full max-w-full overflow-auto rounded-md border border-atlas-border/70 bg-atlas-surface p-2.5 pr-20 font-mono text-xs leading-relaxed whitespace-pre-wrap text-atlas-ink-soft">{displayText}</pre>
          <div class="copy-slot">
            <CopyButton
              text={displayText}
              {locale}
              compact
              class="bg-atlas-surface/95 shadow-sm backdrop-blur-sm"
            />
          </div>
        </div>
      {:else if emptyHint}
        <p class="text-sm text-atlas-faint">{emptyHint}</p>
      {/if}
    </div>
  {/if}
</div>

<style>
  .disclosure {
    transition:
      border-color 0.15s ease,
      box-shadow 0.15s ease;
  }

  .disclosure:hover,
  .disclosure.is-open {
    border-color: var(--atlas-accent);
  }

  .disclosure.is-open {
    box-shadow: 0 0 0 3px var(--atlas-accent-soft);
  }

  .disclosure-header {
    cursor: pointer;
    transition: background-color 0.15s ease;
  }

  .disclosure-header:hover {
    background: var(--atlas-soft);
  }

  .disclosure-header:focus-visible {
    outline: 2px solid var(--atlas-accent);
    outline-offset: -2px;
  }

  .disclosure-chevron {
    display: inline-flex;
    width: 1.5rem;
    height: 1.5rem;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    border-radius: 999px;
    background: var(--atlas-accent-soft);
    color: var(--atlas-accent);
    transition:
      transform 0.18s ease,
      color 0.15s ease,
      background-color 0.15s ease;
  }

  .disclosure:hover .disclosure-chevron,
  .disclosure-header:focus-visible .disclosure-chevron {
    background: var(--atlas-accent);
    color: var(--atlas-on-accent);
  }

  .disclosure.is-open .disclosure-chevron {
    background: var(--atlas-accent);
    color: var(--atlas-on-accent);
    transform: rotate(180deg);
  }

  .disclosure-panel {
    animation: disclosure-reveal 0.14s ease-out;
  }

  @keyframes disclosure-reveal {
    from {
      opacity: 0;
      transform: translateY(-2px);
    }
    to {
      opacity: 1;
      transform: none;
    }
  }

  /* Long unbroken strings such as SHA256 hashes must wrap instead of widening the page. */
  .disclosure-text {
    overflow-wrap: anywhere;
    word-break: break-word;
  }

  .copy-box {
    position: relative;
  }

  .copy-slot {
    position: absolute;
    top: 0.5rem;
    right: 0.5rem;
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
    .disclosure,
    .disclosure-header,
    .disclosure-chevron,
    .copy-slot {
      transition: none;
    }

    .disclosure-panel {
      animation: none;
    }
  }
</style>