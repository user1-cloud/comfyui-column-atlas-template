<script lang="ts">
  import { onDestroy } from 'svelte';
  import { t } from '@/i18n';

  interface Props {
    text: string;
    locale: string;
    compact?: boolean;
    idleLabel?: string;
    ariaLabel?: string;
    class?: string;
  }

  let {
    text,
    locale,
    compact = false,
    idleLabel,
    ariaLabel,
    class: className = '',
  }: Props = $props();
  let state = $state<'idle' | 'copied' | 'failed'>('idle');
  let timer: ReturnType<typeof setTimeout> | undefined;

  onDestroy(() => {
    if (timer) clearTimeout(timer);
  });

  async function copy(): Promise<void> {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(text);
      } else {
        const area = document.createElement('textarea');
        area.value = text;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(area);
        if (!ok) throw new Error('copy command rejected');
      }
      state = 'copied';
    } catch {
      state = 'failed';
    }
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => {
      state = 'idle';
    }, 2000);
  }

  const label = $derived(
    state === 'copied'
      ? t(locale, 'common.copied')
      : state === 'failed'
        ? t(locale, 'common.copyFailed')
        : (idleLabel ?? t(locale, 'common.copy')),
  );
</script>

<button
  type="button"
  class={([
    'atlas-btn shrink-0',
    compact ? 'px-2 py-1 text-xs' : 'text-xs',
    state === 'copied' ? 'border-atlas-success-border bg-atlas-success-bg text-atlas-success-ink' : '',
    state === 'failed' ? 'border-atlas-danger-border bg-atlas-danger-bg text-atlas-danger-ink' : '',
    className,
  ]).join(' ')}
  aria-live="polite"
  aria-label={ariaLabel}
  title={ariaLabel}
  onclick={copy}
>
  <span aria-hidden="true">{state === 'copied' ? '✓' : state === 'failed' ? '!' : '⧉'}</span>
  <span>{label}</span>
</button>