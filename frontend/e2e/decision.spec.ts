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

const PLAN_INTERRUPT = {
  id: 'i-plan',
  value: {
    kind: 'plan',
    plan: {
      plan_name: 'PCS 过温处置方案',
      scenario: 'PCS 报 E-021 过温降额',
      items: [
        {
          doc_id: 102,
          doc_name: 'PCS-2500 用户手册',
          doc_type: 'manual',
          priority: 1,
          recommendation_reason: '手册列出 E-021 的排查顺序',
          action: '检查散热风道与滤网',
          expected_effect: '温度回到阈值以下',
        },
      ],
    },
    confirm_info: '是否确认保存这份运维推荐方案？',
    action: ['approve', 'edit', 'reject'],
    allow_edit: true,
  },
};

const PENDING_HISTORY = {
  thread_id: THREAD.id,
  messages: [],
  interrupt: [PLAN_INTERRUPT],
};

const APPROVED_HISTORY = {
  thread_id: THREAD.id,
  messages: [
    { role: 'user', content: 'PCS 报 E-021 过温降额，帮我生成处置方案。' },
    { role: 'assistant', content: '运维方案保存成功' },
  ],
  interrupt: null,
};

interface MockState {
  loggedIn: boolean;
  approved: boolean;
}

function screenshotPath(name: string): string {
  const dir = path.resolve(process.cwd(), '../reports/e2e');
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, name);
}

async function mockApi(page: Page, state: MockState) {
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
      status: state.loggedIn ? 200 : 401,
      contentType: 'application/json',
      body: JSON.stringify(state.loggedIn ? USER : { message: '未登录' }),
    }),
  );
  await page.route('**/api/v1/auth/login', (route) => {
    state.loggedIn = true;
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(USER),
    });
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
      body: JSON.stringify(state.approved ? APPROVED_HISTORY : PENDING_HISTORY),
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

async function mockChat(
  page: Page,
  requests: unknown[],
  state: MockState,
) {
  await page.route('**/api/v1/chat', (route) => {
    const body = route.request().postDataJSON() as { decision?: unknown };
    requests.push(body);
    let reply = '';
    if (body.decision) {
      state.approved = true;
      reply = [
        'event: message',
        `data: ${JSON.stringify('运维方案保存成功')}`,
        '',
        'event: done',
        'data: "[DONE]"',
        '',
      ].join('\n');
    } else {
      reply = 'event: done\ndata: "[DONE]"\n\n';
    }
    return route.fulfill({
      status: 200,
      headers: { 'content-type': 'text/event-stream' },
      body: reply,
    });
  });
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

test('登录后确认保存方案，刷新后成功结果仍可见', async ({ page }) => {
  const state: MockState = { loggedIn: false, approved: false };
  const requests: unknown[] = [];
  await mockApi(page, state);
  await mockChat(page, requests, state);
  await loginAndOpenAdvisor(page);

  const planCard = page.locator('.ant-modal-content');
  await expect(planCard.getByText('PCS 过温处置方案')).toBeVisible({
    timeout: 15000,
  });
  await expect(
    planCard.getByText('是否确认保存这份运维推荐方案？'),
  ).toBeVisible();

  await planCard.getByRole('button', { name: '确认保存' }).click();
  await expect.poll(() => requests.length).toBe(1);
  const body = requests[0] as { decision: Record<string, unknown> };
  expect(body.decision).toEqual({ 'i-plan': { action: 'approve' } });

  await expect(page.getByText(/已保存|保存成功/)).toBeVisible();

  await page.reload();
  await expect(page.getByText(/已保存|保存成功/)).toBeVisible({
    timeout: 15000,
  });
  await expect(page.locator('.ant-modal-content')).toBeHidden();

  await page.screenshot({ path: screenshotPath('decision.png') });
});
