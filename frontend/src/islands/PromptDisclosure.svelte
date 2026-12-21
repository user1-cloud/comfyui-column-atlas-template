<script lang="ts">
  import { t } from '@/i18n';
  import CopyButton from './CopyButton.svelte';

  interface Props {
    role: string;
    text: string;
    nodeId?: string;
    locale: string;
  }

  let { role, text, nodeId = '', locale }: Props = $props();
  let open = $state(false);

  const roleLabel = $derived(
    role === 'positive'
      ? t(locale, 'detail.promptPositive')
      : role === 'negative'
        ? t(locale, 'detail.promptNegative')
        : t(locale, 'detail.promptOther'),
  );
  const panelId = $derived(`prompt-panel-${role}-${nodeId || 'x'}-${Math.random().toString(36).slice(2, 8)}`);
</script>

<div class="rounded-md border border-atlas-border bg-atlas-soft/60">
  <div class="flex flex-wrap items-center gap-2 px-3 py-2">
    <span class="atlas-chip">{roleLabel}</span>
    {#if nodeId}
      <span class="text-xs text-atlas-faint">{t(locale, 'detail.node', { node: nodeId })}</span>
    {/if}
    <button
      type="button"
      class="atlas-btn ml-auto px-2 py-1 text-xs"
      aria-expanded={open}
      aria-controls={panelId}
      onclick={() => (open = !open)}
    >
      <span aria-hidden="true">{open ? '▾' : '▸'}</span>
      <span>{open ? t(locale, 'detail.promptHide') : t(locale, 'detail.promptShow')}</span>
    </button>
  </div>
  {#if open}
    <div id={panelId} class="space-y-2 border-t border-atlas-border px-3 py-3">
      {#if text.trim()}
        <pre class="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-sm bg-atlas-surface p-3 font-mono text-xs leading-relaxed text-atlas-ink-soft">{text}</pre>
        <CopyButton text={text} {locale} compact />
      {:else}
        <p class="text-sm text-atlas-faint">{t(locale, 'detail.promptEmpty')}</p>
      {/if}
    </div>
  {/if}
</div>