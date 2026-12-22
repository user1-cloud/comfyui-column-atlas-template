import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/svelte';
import PromptDisclosure from '@/islands/PromptDisclosure.svelte';
import Lightbox from '@/islands/Lightbox.svelte';
import CopyButton from '@/islands/CopyButton.svelte';
import ImageGallery from '@/islands/ImageGallery.svelte';
import SelectMenu from '@/components/SelectMenu.svelte';
import type { ImageEntry } from '@/types/data';

function makeImage(imageId: string, ordinal: number): ImageEntry {
  return {
    image_id: imageId,
    ordinal,
    original_url: `https://example.invalid/${imageId}.png`,
    width: 640,
    height: 480,
    derivatives: {
      thumbnail: { path: `media/thumb/${imageId}.webp`, width: 320, height: 240 },
      preview: { path: `media/preview/${imageId}.webp`, width: 640, height: 480 },
    },
    prompt_entries: [],
    lora_usages: [],
    base_models: [],
  };
}

describe('PromptDisclosure', () => {
  it('keeps the prompt collapsed until toggled and uses accessible attributes', async () => {
    const { container } = render(PromptDisclosure, {
      props: { role: 'positive', text: 'a cinematic synthetic prompt', nodeId: '10', locale: 'zh-CN' },
    });
    expect(screen.getByText('正向')).toBeTruthy();
    expect(container.textContent).not.toContain('a cinematic synthetic prompt');
    const button = screen.getByRole('button');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    const panelId = button.getAttribute('aria-controls');
    expect(panelId).toBeTruthy();

    await fireEvent.click(button);
    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(container.textContent).toContain('a cinematic synthetic prompt');
    expect(container.querySelector(`[id="${panelId}"]`)?.tagName).toBe('DIV');
    expect(screen.getByText('收起提示词')).toBeTruthy();

    await fireEvent.click(button);
    expect(container.textContent).not.toContain('a cinematic synthetic prompt');
  });

  it('shows an empty hint for blank prompts and negative role label', async () => {
    const { container } = render(PromptDisclosure, {
      props: { role: 'negative', text: '   ', locale: 'en' },
    });
    expect(container.textContent).toContain('Negative');
    await fireEvent.click(screen.getByRole('button'));
    expect(container.textContent).toContain('(empty)');
  });
});

describe('CopyButton', () => {
  it('copies the exact text and confirms success', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    });
    render(CopyButton, { props: { text: 'keep   exact\nnewlines', locale: 'en', compact: true } });
    const button = screen.getByRole('button', { name: /Copy/ });
    await fireEvent.click(button);
    expect(writeText).toHaveBeenCalledWith('keep   exact\nnewlines');
    expect(await screen.findByText('Copied')).toBeTruthy();
  });
});

describe('ImageGallery', () => {
  it('renders neutral empty hints without any parse status wording', () => {
    const images = [makeImage('img_a', 0)];
    const { container } = render(ImageGallery, {
      props: { locale: 'zh-CN', defaultLocale: 'zh-CN', title: 'Synthetic Column', images, models: {} },
    });
    expect(container.textContent).toContain('暂无提示词');
    expect(container.textContent).toContain('暂无 LoRA');
    expect(container.textContent).toContain('暂无基础模型');
    expect(container.textContent).not.toMatch(/解析|失败|未检测|状态|工作流/);
  });
});

describe('SelectMenu', () => {
  it('renders a custom listbox trigger and selects an option', async () => {
    render(SelectMenu, {
      props: {
        id: 'test-author',
        options: [
          { value: '', label: '全部作者' },
          { value: '900000000001', label: 'Synthetic Author One · UID 900000000001' },
        ],
        value: '',
      },
    });
    const trigger = screen.getByRole('button');
    expect(trigger.className).toContain('atlas-select-trigger');
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
    await fireEvent.click(trigger);
    expect(trigger.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByRole('listbox')).toBeTruthy();
    await fireEvent.click(screen.getByText('Synthetic Author One · UID 900000000001'));
    expect(trigger.textContent).toContain('Synthetic Author One');
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
  });
});

describe('Lightbox', () => {
  it('renders the active image and navigates with buttons and keyboard', async () => {
    const images = [makeImage('img_a', 0), makeImage('img_b', 1)];
    const { container } = render(Lightbox, {
      props: { images, index: 0, locale: 'zh-CN', title: 'Synthetic Column' },
    });
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(container.textContent).toContain('第 1 / 2 张');
    const dialog = screen.getByRole('dialog');
    const img = dialog.querySelector('img');
    expect(img?.getAttribute('src')).toContain('media/preview/img_a.webp');
    expect(img?.getAttribute('alt')).toContain('Synthetic Column');
    const imageLink = img?.closest('a');
    expect(imageLink?.getAttribute('href')).toBe('https://example.invalid/img_a.png');
    expect(imageLink?.getAttribute('target')).toBe('_blank');
    expect(imageLink?.getAttribute('rel')).toContain('noopener');
    expect(imageLink?.getAttribute('rel')).toContain('noreferrer');

    await fireEvent.click(screen.getByRole('button', { name: '下一张' }));
    expect(container.textContent).toContain('第 2 / 2 张');
    await fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(container.textContent).toContain('第 1 / 2 张');
    await fireEvent.keyDown(window, { key: 'ArrowLeft' });
    expect(container.textContent).toContain('第 2 / 2 张');
    await fireEvent.keyDown(window, { key: 'Escape' });

    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('renders nothing when index is null and falls back to the thumbnail when preview is missing', () => {
    const images = [makeImage('img_a', 0)];
    images[0].derivatives = {
      thumbnail: images[0].derivatives!.thumbnail,
      preview: null,
    };
    const closed = render(Lightbox, {
      props: { images, index: null, locale: 'en', title: 'Synthetic Column' },
    });
    expect(closed.container.querySelector('[role="dialog"]')).toBeNull();

    const opened = render(Lightbox, {
      props: { images, index: 0, locale: 'en', title: 'Synthetic Column' },
    });
    expect(opened.container.querySelector('[role="dialog"] img')?.getAttribute('src')).toContain(
      'media/thumb/img_a.webp',
    );
  });
});