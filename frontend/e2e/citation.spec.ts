import fs from 'node:fs';
import path from 'node:path';

import { expect, test, type Page } from '@playwright/test';

const THREAD = {
  id: 'thread-1',
  title: '储能运维咨询',
  created_at: '2026-12-09T00:00:00Z',
  updated_at: '2026-12-09T00:00:00Z',
};

const USER = {
  id: 1,
  username: 'tester',
  email: 'tester@example.com',
  displayName: '测试用户',
  emailVerified: true,
};

const SOURCES = {
  'ref-001': {
    refId: 'ref-001',
    number: 1,
    doc_id: 108,
    doc_name: '电池簇巡检作业指导书',
    section_path: ['电池簇巡检作业指导书', '安全要求'],
    content:
      '手册引用：巡检时不得打开带电舱门；进入舱内前必须先停机、隔离并确认气体检测正常。',
  },
  'ref-002': {
    refId: 'ref-002',
    number: 2,
    doc_id: 109,
    doc_name: '储能系统月度维护规范',
    section_path: ['储能系统月度维护规范', '压差检查'],
    content: '手册引用：月度维护需检查簇间压差并记录采样线束状态。',
  },
};

const EMPTY_HISTORY = {
  thread_id: THREAD.id,
  messages: [],
  interrupt: null,
};

const UNKNOWN_REF_HISTORY = {
  thread_id: THREAD.id,
  messages: [
    { role: 'user', content: '巡检时能不能打开带电舱门？' },
    {
      role: 'assistant',
      content: '不能，必须先停机并确认气体检测正常 [ref-001]，其余事项见 [ref-999]。',
      additional_info: { 'ref-001': SOURCES['ref-001'] },
    },
  ],
  interrupt: null,
};

function screenshotPath(name: string): string {
  const dir = path.resolve(process.cwd(), '../reports/e2e');
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, name);
}

async function mockApi(
  page: Page,
  history: unknown = EMPTY_HISTORY,
  loggedIn = true,
) {
  await page.route('**/api/v1/**', (route) =>
    route.fulfill({
      status: 404,
      contentType: 'application/json',
      body: JSON.stringify({ message: 'not mocked' }),
    }),
  );
  await page.route('**/api/v1/auth/csrf', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ csrf_token: 'csrf-test-token' }),
    }),
  );
  await page.route('**/api/v1/auth/me', (route) =>
    route.fulfill({
      status: loggedIn ? 200 : 401,
      contentType: 'application/json',
      body: JSON.stringify(loggedIn ? USER : { message: '未登录' }),
    }),
  );
  await page.route('**/api/v1/auth/login', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(USER),
    }),
  );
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
      body: JSON.stringify(history),
    }),
  );
  await page.route('**/api/v1/chat/suggestion', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ suggestion: null }),
    }),
  );
  await page.route('**/api/v1/documents', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    }),
  );
}

function sseReply(): string {
  const events: [string, unknown][] = [
    [
      'trace',
      {
        id: 'intent-1',
        kind: 'intent',
        title: '意图路由 · 推荐方案',
        status: 'done',
        reason: '需要检索知识库并给出推荐方案',
        durationMs: 120,
      },
    ],
    [
      'trace',
      {
        id: 'call-1',
        kind: 'tool',
        title: '调用工具 · retrieve_document_chunks',
        status: 'running',
        toolName: 'retrieve_document_chunks',
        params: { query: '能否打开带电舱门' },
      },
    ],
    [
      'trace',
      {
        id: 'call-1',
        kind: 'tool',
        title: '调用工具 · retrieve_document_chunks',
        status: 'done',
        toolName: 'retrieve_document_chunks',
        params: { query: '能否打开带电舱门' },
        summary: '检索到 2 段原文（文档 108、109）',
        durationMs: 860,
        output: '电池簇巡检作业指导书 / 安全要求：巡检时不得打开带电舱门。',
      },
    ],
    ['additional_info', SOURCES],
    ['message', '不能，必须先停机并确认气体检测正常 [ref-001]。'],
    ['message', '进入舱内前需先通风检测 [ref-002]。'],
    ['done', '[DONE]'],
  ];
  return events
    .map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
    .join('');
}

async function loginAndOpenAdvisor(page: Page) {
  await page.goto('/advisor');
  await expect(page.locator('.auth-modal')).toBeVisible({ timeout: 15000 });
  await page
    .locator('.auth-modal input[autocomplete="username"]')
    .fill('tester');
  await page
    .locator('.auth-modal input[autocomplete="current-password"]')
    .fill('secret');
  await page.locator('.auth-modal button[type="submit"]').click();

  await expect(page.locator('.chat-composer textarea')).toBeVisible({
    timeout: 15000,
  });
}

async function sendMessage(page: Page, text: string) {
  const input = page.locator('.chat-composer textarea');
  await input.fill(text);
  await input.press('Enter');
}

test('登录后提问，点击引用打开来源面板并截图', async ({ page }) => {
  await mockApi(page, EMPTY_HISTORY, false);
  await page.route('**/api/v1/chat', (route) =>
    route.fulfill({
      status: 200,
      headers: { 'content-type': 'text/event-stream' },
      body: sseReply(),
    }),
  );
  await loginAndOpenAdvisor(page);

  await sendMessage(page, '巡检时能不能打开带电舱门？');

  const citations = page.locator('.source-citation');
  await expect(citations).toHaveCount(2);
  await expect(citations.first()).toHaveText('[1]');
  await expect(citations.nth(1)).toHaveText('[2]');

  const trace = page.locator('.trace-block');
  await expect(trace).toBeVisible();
  await expect(trace.locator('.trace-block__head strong')).toHaveText('思考过程');
  await expect(trace.locator('.trace-intent strong')).toContainText('意图识别');
  await expect(trace.locator('.trace-group strong')).toHaveText('检索知识库');
  await expect(trace.locator('.trace-status')).toHaveText('已完成');

  await trace.locator('.trace-step-row__head').click();
  await expect(trace.locator('.trace-detail').first()).toContainText('调用参数');
  await expect(trace.locator('.trace-detail').nth(1)).toContainText('返回内容');
  await expect(trace.locator('.trace-detail').nth(1)).toContainText(
    '巡检时不得打开带电舱门',
  );

  await citations.first().click();
  const drawer = page.locator('.source-drawer');
  await expect(drawer).toBeVisible();
  await expect(drawer.locator('.source-drawer__ref')).toHaveText('ref-001');
  await expect(drawer.locator('.source-drawer__heading strong')).toHaveText(
    '电池簇巡检作业指导书',
  );
  await expect(drawer.locator('.source-drawer__heading small')).toHaveText(
    '电池簇巡检作业指导书 / 安全要求',
  );
  await expect(drawer.locator('.source-drawer__meta')).toContainText('文档 #108');
  await expect(drawer.locator('.source-drawer__content')).toContainText('手册引用');

  const openLink = drawer.locator('.source-drawer__open');
  const openHref = await openLink.getAttribute('href');
  expect(openHref).toBeTruthy();
  const openUrl = new URL(openHref ?? '', 'http://127.0.0.1');
  expect(openUrl.pathname).toBe('/documents/108');
  expect(openUrl.searchParams.get('thread')).toBe('thread-1');
  expect(openUrl.searchParams.get('ref')).toBe('ref-001');
  expect(openUrl.searchParams.get('section')).toBe('安全要求');
  expect(openUrl.searchParams.get('from')).toBe('advisor');

  await page.screenshot({ path: screenshotPath('citation.png') });

  await citations.nth(1).click();
  await expect(drawer.locator('.source-drawer__ref')).toHaveText('ref-002');
  await expect(drawer.locator('.source-drawer__heading strong')).toHaveText(
    '储能系统月度维护规范',
  );
  await expect(drawer.locator('.source-drawer__meta')).toContainText('文档 #109');
  await expect(drawer.locator('.source-drawer__content')).toContainText(
    '月度维护需检查簇间压差',
  );

  await drawer.locator('.source-drawer__close').click();
  await expect(drawer).toBeHidden();
});

test('未知引用标识保持纯文本且不可点击', async ({ page }) => {
  await mockApi(page, UNKNOWN_REF_HISTORY);
  await page.goto('/advisor?thread=thread-1');
  await expect(page.locator('.chat-composer textarea')).toBeVisible({
    timeout: 15000,
  });

  await expect(page.locator('.source-citation')).toHaveCount(1);
  await expect(page.locator('.source-citation')).toHaveText('[1]');
  await expect(page.getByText('[ref-999]', { exact: false })).toBeVisible();
});
