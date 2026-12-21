import { expect, test } from '@playwright/test';

test.describe('ComfyUI Column Atlas fixture smoke tests', () => {
  test('home lists published columns, searches and filters by author', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('ComfyUI 专栏图鉴');
    await expect(page.getByText('共 2 篇专栏')).toBeVisible();
    await expect(
      page.getByRole('heading', { name: '示例专栏：城市夜景与胶片质感' }),
    ).toBeVisible();
    await expect(
      page.getByRole('heading', { name: '示例专栏：LoRA 叠层与权重对比' }),
    ).toBeVisible();
    await expect(page.getByText('示例专栏：仅含展示图（无工作流）')).toHaveCount(0);

    const search = page.getByLabel('搜索专栏');
    await search.fill('traveler');
    await expect(page.getByText('共 1 篇专栏')).toBeVisible();
    await expect(
      page.getByRole('heading', { name: '示例专栏：LoRA 叠层与权重对比' }),
    ).toHaveCount(0);

    await page.getByRole('button', { name: '清除筛选' }).click();
    await expect(page.getByText('共 2 篇专栏')).toBeVisible();

    await page.getByLabel('按作者筛选').selectOption('900000000002');
    await expect(page.getByText('共 1 篇专栏')).toBeVisible();
    await expect(
      page.getByRole('heading', { name: '示例专栏：LoRA 叠层与权重对比' }),
    ).toBeVisible();
    await expect(
      page.getByRole('heading', { name: '示例专栏：城市夜景与胶片质感' }),
    ).toHaveCount(0);
  });

  test('article detail shows prompts, LoRA usage and an accessible lightbox', async ({ page }) => {
    await page.goto('/articles/900000000001/1000001/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '示例专栏：城市夜景与胶片质感',
    );
    await expect(page.getByText('共 2 张图片，其中 2 张包含有效工作流')).toBeVisible();
    await expect(page.getByText('film-grain-xl').first()).toBeVisible();
    await expect(page.getByText('synthetic-sdxl-base.safetensors').first()).toBeVisible();

    // Prompts are collapsed by default; expanding reveals the full text.
    const showButtons = page.getByRole('button', { name: '展开提示词' });
    await expect(showButtons.first()).toBeVisible();
    await showButtons.first().click();
    await expect(page.getByText('cinematic city street at night').first()).toBeVisible();
    await expect(page.getByRole('button', { name: '收起提示词' }).first()).toBeVisible();

    // Lightbox: open, navigate with keyboard, close with Escape and restore focus.
    const trigger = page.getByRole('button', { name: '查看大图' }).first();
    await trigger.click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText('第 1 / 2 张')).toBeVisible();
    await page.keyboard.press('ArrowRight');
    await expect(dialog.getByText('第 2 / 2 张')).toBeVisible();
    await page.keyboard.press('ArrowLeft');
    await expect(dialog.getByText('第 1 / 2 张')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(trigger).toBeFocused();
  });

  test('models table filters, expands usage rows and clears filters', async ({ page }) => {
    await page.goto('/models/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('模型总表');
    await expect(page.getByText('共 3 个模型')).toBeVisible();
    await expect(page.locator('tbody > tr')).toHaveCount(3);

    await page.getByRole('button', { name: /展开 1 条使用记录/ }).first().click();
    await expect(page.locator('a[href*="#image-"]').first()).toBeVisible();
    const expanded = page.getByRole('button', { name: '收起使用记录' }).first();
    await expect(expanded).toHaveAttribute('aria-expanded', 'true');

    await page.getByLabel('搜索模型').fill('unlisted');
    await expect(page.getByText('共 1 个模型')).toBeVisible();
    await expect(page.locator('tbody > tr')).toHaveCount(1);
    await expect(page.locator('tbody')).toContainText('unlisted-style');

    await page.getByRole('button', { name: '清除筛选' }).click();
    await expect(page.getByText('共 3 个模型')).toBeVisible();

    await page.getByLabel('本地状态').selectOption('present');
    await expect(page.getByText('没有匹配的模型')).toBeVisible();
    await page.getByLabel('本地状态').selectOption('not_checked');
    await expect(page.getByText('共 3 个模型')).toBeVisible();
  });

  test('about page exposes the completeness report', async ({ page }) => {
    await page.goto('/about/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('关于本站');
    const report = page.locator('#report');
    await expect(report).toBeVisible();
    await expect(report.getByRole('heading', { name: '数据完整性报告' })).toBeVisible();
    await expect(report).toContainText('状态：完整');
    await expect(report).toContainText('本次构建没有记录问题。');
  });

  test('english locale routes and locale switcher work', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('link', { name: '切换到 English' }).click();
    await expect(page).toHaveURL(/\/en\/$/);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('ComfyUI Column Atlas');
    await expect(page.getByText('2 columns')).toBeVisible();

    await page.goto('/en/models/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Model index');
    await expect(page.getByText('3 models')).toBeVisible();

    await page.goto('/en/about/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('About this site');

    await page.goto('/en/articles/900000000002/1000002/');
    await expect(page.getByRole('button', { name: 'Open preview' })).toHaveCount(2);
    await page.getByRole('link', { name: /中文/ }).click();
    await expect(page).toHaveURL(/\/articles\/900000000002\/1000002\/$/);
  });

  test('mobile viewport keeps content readable without horizontal page overflow', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await page.getByLabel('搜索专栏').fill('neon');
    await expect(page.getByText('共 1 篇专栏')).toBeVisible();
    await expect(page.getByRole('link', { name: /Bilibili/ }).first()).toBeVisible();

    await page.goto('/models/');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(page.locator('table').first()).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(2);
  });
});