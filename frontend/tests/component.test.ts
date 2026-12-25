import { describe, expect, it, vi } from 'vitest';
import { tick } from 'svelte';
import { fireEvent, render, screen } from '@testing-library/svelte';
import TextDisclosure from '@/islands/TextDisclosure.svelte';
import Lightbox from '@/islands/Lightbox.svelte';
import CopyButton from '@/islands/CopyButton.svelte';
import ImageGallery from '@/islands/ImageGallery.svelte';
import HomeExplorer from '@/islands/HomeExplorer.svelte';
import ChangelogBoard from '@/islands/ChangelogBoard.svelte';
import PageRail from '@/islands/PageRail.svelte';
import SelectMenu from '@/components/SelectMenu.svelte';
import type { ImageEntry } from '@/types/data';
import { summariesFixture } from './fixtures';

function makeImage(imageId: string, ordinal: number): ImageEntry {
  return {
    image_id: imageId,
    ordinal,
    original_url: `https://example.invalid/${imageId}.png`,
    width: 640,
    height: 480,
    derivatives: {
      preview: { path: `media/preview/${imageId}.webp`, width: 640, height: 480 },
    },
    prompt_entries: [],
    lora_usages: [],
    base_models: [],
  };
}

describe('TextDisclosure', () => {
  it('expands from the whole header button and keeps the copy action inside the text box', async () => {
    const { container } = render(TextDisclosure, {
      props: {
        label: '正向',
        text: 'a cinematic synthetic prompt',
        meta: '节点 10',
        locale: 'zh-CN',
        chip: true,
      },
    });
    expect(screen.getByText('正向')).toBeTruthy();
    expect(container.textContent).not.toContain('a cinematic synthetic prompt');
    const button = screen.getByRole('button');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(button.textContent).toContain('节点 10');
    const panelId = button.getAttribute('aria-controls');
    expect(panelId).toBeTruthy();

    await fireEvent.click(button);
    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(container.textContent).toContain('a cinematic synthetic prompt');
    expect(container.querySelector(`[id="${panelId}"]`)?.tagName).toBe('DIV');
    const copy = screen.getByRole('button', { name: '复制' });
    expect(copy.closest('.copy-box')).toBeTruthy();

    await fireEvent.click(button);
    expect(container.textContent).not.toContain('a cinematic synthetic prompt');
  });

  it('uses the same component for SHA256 values and shows empty hints', async () => {
    const hash = render(TextDisclosure, {
      props: { label: 'SHA256', text: 'a'.repeat(64), locale: 'en' },
    });
    expect(hash.container.textContent).toContain('SHA256');
    expect(hash.container.textContent).not.toContain('a'.repeat(64));
    await fireEvent.click(hash.container.querySelector('button')!);
    expect(hash.container.textContent).toContain('a'.repeat(64));

    const empty = render(TextDisclosure, {
      props: { label: '负向', text: '   ', emptyHint: '（空）', locale: 'zh-CN', chip: true },
    });
    expect(empty.container.textContent).toContain('负向');
    await fireEvent.click(empty.container.querySelector('button')!);
    expect(empty.container.textContent).toContain('（空）');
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
    expect(container.querySelector('.gallery-pin')).toBeTruthy();
    expect(container.querySelector('.gallery-progress-fill')).toBeNull();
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

describe('HomeExplorer', () => {
  it('stretches the article link over the whole card and keeps only the external source link above it', () => {
    const card = {
      ...summariesFixture[0],
      author_name: 'Synthetic Author One',
      author_profile_url: 'https://example.invalid/profile',
    };
    const { container } = render(HomeExplorer, {
      props: {
        locale: 'zh-CN',
        defaultLocale: 'zh-CN',
        cards: [card],
        authors: [{ uid: card.author_uid, name: card.author_name }],
        searchUrl: '/search/index.json',
      },
    });
    const item = container.querySelector('li.atlas-card');
    expect(item?.className).toContain('relative');
    const links = Array.from(container.querySelectorAll('li.atlas-card a'));
    expect(links).toHaveLength(2);
    const articleLink = links.find((link) => link.getAttribute('href')?.includes(card.article_id));
    const sourceLink = links.find((link) => link.getAttribute('href') === card.url);
    expect(articleLink?.className).toContain('after:absolute');
    expect(articleLink?.className).toContain('after:inset-0');
    expect(sourceLink?.className).toContain('relative');
    expect(sourceLink?.className).toContain('z-10');
    expect(sourceLink?.getAttribute('target')).toBe('_blank');
    expect(container.querySelector('li.atlas-card img')?.closest('a')).toBeNull();
  });
});

describe('ChangelogBoard', () => {
  it('lists commits under month sections and renders their times as machine-readable <time>', () => {
    const { container } = render(ChangelogBoard, {
      props: {
        locale: 'zh-CN',
        unavailable: false,
        releases: [
          {
            tag: 'v1.0.0',
            name: 'First release',
            date: '2026-12-20T10:00:00Z',
            url: 'https://example.invalid/releases/v1.0.0',
          },
        ],
        commits: [
          {
            sha: '1111111aaaaaaaa',
            message: 'feat: second',
            author: 'synthetic',
            date: '2026-12-23T08:11:00Z',
            url: 'https://example.invalid/commit/1',
          },
          {
            sha: '2222222bbbbbbbb',
            message: 'feat: first',
            author: 'synthetic',
            date: '2026-12-21T09:00:00Z',
            url: 'https://example.invalid/commit/2',
          },
        ],
      },
    });
    expect(container.querySelector('#changelog-releases')?.textContent).toContain('First release');
    expect(container.textContent).toContain('feat: second');
    expect(container.textContent).toContain('feat: first');
    const times = Array.from(container.querySelectorAll('time[datetime]'));
    expect(times.map((time) => time.getAttribute('datetime'))).toEqual([
      '2026-12-20T10:00:00Z',
      '2026-12-23T08:11:00Z',
      '2026-12-21T09:00:00Z',
    ]);
    expect(container.textContent).toContain('2026年12月');
    expect(container.querySelector('nav.page-rail')).toBeTruthy();
  });

  it('shows the unavailable hint without an empty state', () => {
    const { container } = render(ChangelogBoard, {
      props: { locale: 'zh-CN', unavailable: true, releases: [], commits: [] },
    });
    expect(container.textContent).toContain('暂时无法从 GitHub 获取更新记录');
    expect(container.textContent).not.toContain('暂无更新记录');
  });
});

describe('PageRail', () => {
  it('starts hidden on compact viewports, reveals on scroll, and hides after idle or an outside tap', async () => {
    vi.useFakeTimers();
    try {
      const { container } = render(PageRail, {
        props: {
          locale: 'zh-CN',
          items: [
            { id: 'month-a', label: '2026年12月' },
            { id: 'month-b', label: '2026年11月', hint: '2 篇专栏' },
          ],
        },
      });
      const nav = container.querySelector('nav.page-rail');
      // 窄屏初始就是隐藏状态，不需要空等定时器
      expect(nav?.className).toContain('is-idle');

      // 滚动后出现，停止滚动 2.5s 再自动隐藏
      await fireEvent.scroll(window);
      await vi.advanceTimersByTimeAsync(40);
      await tick();
      expect(nav?.className).not.toContain('is-idle');
      await vi.advanceTimersByTimeAsync(2600);
      await tick();
      expect(nav?.className).toContain('is-idle');

      // 再次滚动出现后，点导轨自身不会收起
      await fireEvent.scroll(window);
      await vi.advanceTimersByTimeAsync(40);
      await tick();
      fireEvent.pointerDown(nav!.querySelector('.page-rail-link')!);
      await tick();
      expect(nav?.className).not.toContain('is-idle');

      // 点导轨之外的任何地方立即收起
      fireEvent.pointerDown(document.body);
      await tick();
      expect(nav?.className).toContain('is-idle');
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows the tooltip on mouse hover regardless of rail mode and flashes it briefly on touch tap', async () => {
    vi.useFakeTimers();
    try {
      const { container } = render(PageRail, {
        props: {
          locale: 'zh-CN',
          items: [
            { id: 'month-a', label: '2026年12月', hint: '2 篇专栏' },
            { id: 'month-b', label: '2026年11月' },
          ],
        },
      });
      const nav = container.querySelector('nav.page-rail')!;
      const links = nav.querySelectorAll('.page-rail-link');

      // 测试环境为窄屏：滚动唤出导轨后，鼠标悬停同样显示提示，移出即隐藏。
      await fireEvent.scroll(window);
      await vi.advanceTimersByTimeAsync(40);
      await tick();
      await fireEvent.pointerEnter(links[0], { pointerType: 'mouse' });
      await tick();
      const tip = nav.querySelector('.page-rail-tip');
      expect(tip?.textContent).toContain('2026年12月');
      expect(tip?.textContent).toContain('2 篇专栏');
      await fireEvent.pointerLeave(links[0], { pointerType: 'mouse' });
      await tick();
      expect(nav.querySelector('.page-rail-tip')).toBeNull();

      // 触屏点按：短暂显示被点项文字，超时后消失；不显示另一项的提示。
      await fireEvent.pointerDown(links[1], { pointerType: 'touch' });
      await tick();
      expect(nav.querySelector('.page-rail-tip')?.textContent).toContain('2026年11月');
      expect(nav.querySelector('.page-rail-tip')?.textContent).not.toContain('2 篇专栏');
      await vi.advanceTimersByTimeAsync(1900);
      await tick();
      expect(nav.querySelector('.page-rail-tip')).toBeNull();
    } finally {
      vi.useRealTimers();
    }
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

  it('renders nothing when index is null and shows the empty hint when preview is missing', () => {
    const images = [makeImage('img_a', 0)];
    images[0].derivatives = { preview: null };
    const closed = render(Lightbox, {
      props: { images, index: null, locale: 'en', title: 'Synthetic Column' },
    });
    expect(closed.container.querySelector('[role="dialog"]')).toBeNull();

    const opened = render(Lightbox, {
      props: { images, index: 0, locale: 'en', title: 'Synthetic Column' },
    });
    expect(opened.container.querySelector('[role="dialog"] img')).toBeNull();
    expect(opened.container.textContent).toContain('No preview available');
  });
});