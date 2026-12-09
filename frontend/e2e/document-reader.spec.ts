import { expect, test, type Page } from '@playwright/test';

const DOCUMENT = {
  id: 108,
  name: '电池簇巡检作业指导书',
  doc_name: 'storage_battery_cluster_inspection.md',
  doc_type: 'inspection',
  source: '示例文档',
  image_url: null,
  description: '覆盖电池簇巡检的检查项与安全要求。',
  version: 'v1.0',
  updated_at: '2026-12-01T00:00:00Z',
  applicable_scope: '电池簇',
  highlights: ['静态压差超过 50mV 时复查采样线束', '进入舱内前必须停机隔离'],
  status: 'active',
};

const RELATED = {
  ...DOCUMENT,
  id: 109,
  name: '储能系统月度维护规范',
  doc_name: 'monthly.md',
};

const USER = {
  id: 1,
  username: 'tester',
  email: 'tester@example.com',
  displayName: '测试用户',
  emailVerified: true,
};

const THREAD = {
  id: 'thread-1',
  title: '储能运维咨询',
  created_at: '2026-12-08T00:00:00Z',
  updated_at: '2026-12-08T00:00:00Z',
};

const MARKDOWN = [
  '# 电池簇巡检作业指导书',
  '',
  '> 示例文档：WattSentry 演示内容，自编，不作为现场操作依据。',
  '',
  '## 日巡检',
  '### 外观与告警',
  '检查电池舱外观、舱门、液冷管路渗漏和 BMS 告警。',
  '### 温度与压差',
  '查看各簇最高温度、最低温度和簇间压差。',
  '',
  '## 月度巡检',
  '### 压差检查',
  '静态压差超过 50mV 时复查采样线束和连接螺栓。',
  '### 红外测温',
  '单簇温升高于平均值 5 摄氏度时重点检查。',
  '',
  '## 记录要求',
  '- 每次巡检记录时间、环境温度、告警与压差；',
  '- 异常项必须有闭环记录。',
  '',
  '## 安全要求',
  '巡检时不得打开带电舱门；需要进入舱内时先停机、隔离并确认气体检测正常。',
].join('\n');

const CITATION = {
  refId: 'ref-001',
  number: 1,
  doc_id: 108,
  doc_name: DOCUMENT.doc_name,
  section_path: ['电池簇巡检作业指导书', '安全要求'],
  content: '巡检时不得打开带电舱门。',
};

const HISTORY = {
  thread_id: 'thread-1',
  messages: [
    { role: 'user', content: '巡检时能不能打开带电舱门？' },
    {
      role: 'assistant',
      content: '不能，必须先停机并确认气体检测正常 [ref-001]。',
      additional_info: { 'ref-001': CITATION },
    },
  ],
  interrupt: null,
};

async function mockApi(page: Page) {
  await page.route('**/api/v1/**', (route) =>
    route.fulfill({
      status: 404,
      contentType: 'application/json',
      body: JSON.stringify({ message: 'not mocked' }),
    }),
  );
  await page.route('**/api/v1/auth/me', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(USER),
    }),
  );
  await page.route('**/api/v1/documents', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([DOCUMENT, RELATED]),
    }),
  );
  await page.route('**/api/v1/documents/*/file', (route) => {
    const match = route.request().url().match(/documents\/(\d+)\/file/);
    if (match?.[1] === String(DOCUMENT.id)) {
      return route.fulfill({
        status: 200,
        contentType: 'text/markdown; charset=utf-8',
        body: MARKDOWN,
      });
    }
    return route.fulfill({ status: 404, contentType: 'text/plain', body: '' });
  });
  await page.route('**/api/v1/chat-threads', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([THREAD]),
    }),
  );
  await page.route('**/api/v1/chat-threads/*/messages', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(HISTORY),
    }),
  );
  await page.route('**/api/v1/chat/suggestion', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ suggestion: null }),
    }),
  );
}

test('renders a document as an article with metadata and table of contents', async ({
  page,
}) => {
  await mockApi(page);
  await page.goto('/documents/108');

  await expect(page.locator('.reader-doc-head h1')).toHaveText(
    '电池簇巡检作业指导书',
  );
  await expect(page.locator('.reader-type')).toHaveText('运维规程');
  await expect(page.locator('.reader-meta')).toContainText('v1.0');
  await expect(page.locator('.reader-toc')).toContainText('安全要求');
  await expect(page.locator('.reader-card').first()).toContainText('电池簇');
  await expect(page.locator('.reader-related')).toContainText('储能系统月度维护规范');

  const body = await page.locator('.reader-doc-body').innerText();
  expect(body).not.toContain('## ');
  expect(body).toContain('巡检时不得打开带电舱门');
});

test('navigates through the table of contents and closes the mobile panel', async ({
  page,
}) => {
  await mockApi(page);
  await page.goto('/documents/108');

  await page.locator('.reader-toc').getByRole('link', { name: '安全要求' }).click();
  await expect(page.locator('.reader-toc > .reader-toc__link.is-active')).toContainText(
    '安全要求',
  );
  await expect(
    page.locator('.reader-doc-body h2', { hasText: '安全要求' }),
  ).toBeInViewport();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('.reader-mobile-toc__btn').click();
  const panel = page.locator('.reader-mobile-toc__panel');
  await expect(panel).toBeVisible();
  await panel.getByRole('link', { name: '记录要求' }).click();
  await expect(panel).toBeHidden();

  const overflows = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1,
  );
  expect(overflows).toBe(false);
});

test('returns to the source thread and marks the cited section', async ({ page }) => {
  await mockApi(page);
  await page.goto(
    '/documents/108?from=advisor&thread=thread-1&ref=ref-001&section=%E5%AE%89%E5%85%A8%E8%A6%81%E6%B1%82',
  );

  await expect(page.getByRole('button', { name: '返回对话' })).toBeVisible();
  await expect(page.locator('.reader-crumbs__ref')).toContainText('ref-001');
  await expect(
    page.locator('.reader-doc-body h2.is-cited', { hasText: '安全要求' }),
  ).toBeVisible();

  await page.getByRole('button', { name: '返回对话' }).click();
  await expect(page).toHaveURL(/\/advisor\?thread=thread-1/);
});

test('opens the reader from a citation with thread and section context', async ({
  page,
}) => {
  await mockApi(page);
  await page.goto('/advisor?thread=thread-1');

  await page.locator('.source-citation').click();
  const openLink = page.locator('.source-drawer__open');
  await expect(openLink).toBeVisible();
  await expect(openLink).toHaveAttribute(
    'href',
    '/documents/108?from=advisor&thread=thread-1&ref=ref-001&section=%E5%AE%89%E5%85%A8%E8%A6%81%E6%B1%82',
  );
});

test('shows a not-found state for an unknown document', async ({ page }) => {
  await mockApi(page);
  await page.goto('/documents/999');

  await expect(page.getByText('文档不存在')).toBeVisible();
  await expect(page.getByRole('button', { name: '返回文档库' })).toBeVisible();
});
