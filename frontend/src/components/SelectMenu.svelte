<script lang="ts">
  interface Option {
    value: string;
    label: string;
  }

  interface Props {
    id: string;
    options: Option[];
    value?: string;
    ariaLabel?: string;
  }

  let { id, options, value = $bindable(''), ariaLabel = '' }: Props = $props();

  let open = $state(false);
  let activeIndex = $state(0);
  let root: HTMLDivElement | undefined = $state();

  const selectedIndex = $derived(
    Math.max(
      0,
      options.findIndex((option) => option.value === value),
    ),
  );
  const selected = $derived(options[selectedIndex] ?? options[0]);
  const listboxId = $derived(`${id}-listbox`);

  function openMenu(): void {
    if (open) return;
    activeIndex = selectedIndex;
    open = true;
  }

  function closeMenu(): void {
    open = false;
  }

  function selectOption(nextValue: string): void {
    value = nextValue;
    open = false;
  }

  function moveActive(delta: number): void {
    if (options.length === 0) return;
    activeIndex = (activeIndex + delta + options.length) % options.length;
  }

  function handleWindowClick(event: MouseEvent): void {
    if (!open || !root) return;
    const target = event.target as Node | null;
    if (target && !root.contains(target)) closeMenu();
  }

  function handleKeydown(event: KeyboardEvent): void {
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      closeMenu();
      return;
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp' && event.key !== 'Enter' && event.key !== ' ') {
      return;
    }
    event.preventDefault();
    if (!open) {
      openMenu();
      return;
    }
    if (event.key === 'ArrowDown') {
      moveActive(1);
    } else if (event.key === 'ArrowUp') {
      moveActive(-1);
    } else {
      const option = options[activeIndex];
      if (option) selectOption(option.value);
    }
  }
</script>

<svelte:window onclick={handleWindowClick} />

<div class="relative" bind:this={root}>
  <button
    type="button"
    {id}
    class="atlas-select-trigger"
    aria-haspopup="listbox"
    aria-expanded={open}
    aria-controls={listboxId}
    aria-label={ariaLabel || undefined}
    aria-activedescendant={open ? `${id}-option-${activeIndex}` : undefined}
    onclick={() => (open ? closeMenu() : openMenu())}
    onkeydown={handleKeydown}
  >
    <span class="truncate">{selected?.label ?? ''}</span>
    <svg
      class={open ? 'h-4 w-4 shrink-0 rotate-180 text-atlas-faint transition-transform' : 'h-4 w-4 shrink-0 text-atlas-faint transition-transform'}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="m6 9 6 6 6-6" />
    </svg>
  </button>

  {#if open}
    <ul id={listboxId} class="atlas-select-menu" role="listbox" tabindex="-1" aria-labelledby={id}>
      {#each options as option, index (option.value)}
        <li
          id={`${id}-option-${index}`}
          role="option"
          aria-selected={option.value === value}
          class={`atlas-select-option ${index === activeIndex ? 'is-active' : ''} ${option.value === value ? 'is-selected' : ''}`.trim()}
          onmouseenter={() => (activeIndex = index)}
          onclick={() => selectOption(option.value)}
          onkeydown={(event) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              selectOption(option.value);
            }
          }}
        >
          <span class="truncate">{option.label}</span>
          {#if option.value === value}
            <svg
              class="h-4 w-4 shrink-0 text-atlas-accent"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M20 6 9 17l-5-5" />
            </svg>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
</div>