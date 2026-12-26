import { expect, test } from '@playwright/test';

test.describe('ComfyUI Column Atlas fixture smoke tests', () => {
  test('home lists all columns, searches and filters by author', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('ComfyUI 专栏图鉴');
    await expect(page.locator('[data-home-results]')).toHaveText('共 2 篇专栏');
    await expect(
      page.getByRole('heading', { name: '示例专栏：城市夜景与胶片质感' }),
    ).toBeVisible();
    await expect(
      page.getByRole('heading', { name: '示例专栏：LoRA 叠层与权重对比' }),
    ).toBeVisible();
    await expect(
      page.getByRole('heading', { name: '示例专栏：仅含展示图' }),
    ).toHaveCount(0);

    await page.getByLabel('仅显示含工作流的').uncheck();
    await expect(page.locator('[data-home-results]')).toHaveText('共 3 篇专栏');
    await expect(page.getByRole('heading', { name: '示例专栏：仅含展示图' })).toBeVisible();

    const search = page.getByLabel('搜索专栏');
    await search.fill('traveler');
    await expect(page.locator('[data-home-results]')).toHaveText('共 1 篇专栏');
    await expect(
      page.getByRole('heading', { name: '示例专栏：LoRA 叠层与权重对比' }),
    ).toHaveCount(0);

    await page.getByRole('button', { name: '清除筛选' }).click();
    await expect(page.locator('[data-home-results]')).toHaveText('共 2 篇专栏');

    await page.getByRole('button', { name: '按作者筛选' }).click();
    await page.getByRole('option', { name: /示例作者乙/ }).click();
    await expect(page.locator('[data-home-results]')).toHaveText('共 1 篇专栏');
    await expect(
      page.getByRole('heading', { name: '示例专栏：城市夜景与胶片质感' }),
    ).toHaveCount(0);
  });

  test('article detail shows prompts, LoRA usage and an accessible lightbox', async ({ page }) => {
    await page.goto('/articles/900000000001/1000001/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      '示例专栏：城市夜景与胶片质感',
    );
    await expect(page.getByText('共 2 张图片')).toBeVisible();
    await expect(page.getByText('film-grain-xl').first()).toBeVisible();
    await expect(page.getByText('synthetic-sdxl-base.safetensors').first()).toBeVisible();
    await expect(page.locator('body')).not.toContainText(/解析状态|解析失败|未检测到工作流/);

    // Prompts are collapsed by default; clicking the whole header expands the full text and reveals the hover copy action.
    const promptToggle = page.getByRole('button', { name: /正向/ }).first();
    await expect(promptToggle).toBeVisible();
    await expect(promptToggle).toHaveAttribute('aria-expanded', 'false');
    await promptToggle.click();
    await expect(page.getByText('cinematic city street at night').first()).toBeVisible();
    await expect(promptToggle).toHaveAttribute('aria-expanded', 'true');
    // The copy action sits inside the text box and reveals on hover.
    await page.locator('.copy-box').first().hover();
    await expect(page.getByRole('button', { name: '复制' }).first()).toBeVisible();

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

  test('plain column shows neutral empty hints', async ({ page }) => {
    await page.goto('/articles/900000000002/1000003/');
    await expect(page.getByText('暂无提示词')).toBeVisible();
    await expect(page.getByText('暂无 LoRA')).toBeVisible();
    await expect(page.getByText('暂无基础模型')).toBeVisible();
  });

  test('models table filters, expands usage rows and clears filters', async ({ page }) => {
    await page.goto('/models/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('模型总表');
    await expect(page.locator('[data-model-results]')).toHaveText('共 3 个模型');
    await expect(page.locator('tbody > tr[id^="model-"]')).toHaveCount(3);
    await expect(page.getByLabel('本地状态')).toHaveCount(0);

    await page.getByRole('button', { name: /展开 1 条使用记录/ }).first().click();
    await expect(page.locator('a[href*="#image-"]').first()).toBeVisible();
    const expanded = page.getByRole('button', { name: '收起使用记录' }).first();
    await expect(expanded).toHaveAttribute('aria-expanded', 'true');

    await page.getByLabel('搜索模型').fill('unlisted');
    await expect(page.locator('[data-model-results]')).toHaveText('共 1 个模型');
    await expect(page.locator('tbody > tr[id^="model-"]')).toHaveCount(1);
    await expect(page.locator('tbody')).toContainText('unlisted-style');

    await page.getByRole('button', { name: '清除筛选' }).click();
    await expect(page.locator('[data-model-results]')).toHaveText('共 3 个模型');
  });

  test('about page has no integrity report', async ({ page }) => {
    await page.goto('/about/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('关于本站');
    await expect(page.locator('#report')).toHaveCount(0);
    await expect(page.locator('body')).not.toContainText('数据完整性报告');
  });

  test('english locale routes and locale switcher work', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('link', { name: '切换到 English' }).click();
    await expect(page).toHaveURL(/\/en\/$/);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('ComfyUI Column Atlas');
    await expect(page.locator('[data-home-results]')).toHaveText('2 columns');

    await page.goto('/en/models/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Model index');
    await expect(page.locator('[data-model-results]')).toHaveText('3 models');

    await page.goto('/en/about/');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('About this site');

    await page.goto('/en/articles/900000000002/1000002/');
    await expect(page.getByRole('button', { name: 'Open preview' })).toHaveCount(2);
    await page.getByRole('link', { name: /中文/ }).click();
    await expect(page).toHaveURL(/\/articles\/900000000002\/1000002\/$/);
  });

  test('page rail shows its label tooltip on hover below the desktop breakpoint', async ({ page }) => {
    await page.setViewportSize({ width: 900, height: 768 });
    await page.goto('/');
    const rail = page.locator('nav.page-rail');
    // 窄屏导轨初始隐藏，滚动后唤出刻度。
    await page.mouse.wheel(0, 400);
    await expect(rail).not.toHaveClass(/is-idle/);
    const link = rail.locator('.page-rail-link').first();
    await link.hover();
    const tip = rail.locator('.page-rail-tip');
    await expect(tip).toBeVisible();
    await expect(tip).toContainText('年');
    await expect(tip).toContainText('篇专栏');
  });

  test('three-column layout keeps the rail docked and visible beside the content', async ({ page }) => {
    await page.setViewportSize({ width: 1024, height: 800 });
    await page.goto('/');
    const rail = page.locator('nav.page-rail');
    // 三列布局起就是非悬浮常驻导轨，不会自动收起。
    await expect(rail).not.toHaveClass(/is-idle/);
    await page.waitForTimeout(2700);
    await expect(rail).not.toHaveClass(/is-idle/);
    // 导轨不遮挡卡片。
    const overlap = await page.evaluate(() => {
      const railRect = document.querySelector('nav.page-rail')!.getBoundingClientRect();
      const cards = Array.from(document.querySelectorAll('li.atlas-card'));
      const maxRight = Math.max(...cards.map((card) => card.getBoundingClientRect().right));
      return maxRight - railRect.left;
    });
    expect(overlap).toBeLessThanOrEqual(0);
  });

  test('mobile viewport keeps content readable without horizontal page overflow', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await page.getByLabel('搜索专栏').fill('neon');
    await expect(page.locator('[data-home-results]')).toHaveText('共 1 篇专栏');
    await expect(page.getByRole('link', { name: /原文链接/ }).first()).toBeVisible();

    await page.goto('/models/');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(page.locator('table').first()).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(2);
  });
});