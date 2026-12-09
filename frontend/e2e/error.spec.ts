import { randomUUID } from 'node:crypto';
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

function screenshotPath(name: string): string {
  const dir = path.resolve(process.cwd(), '../reports/e2e');
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, name);
}

async function mockApi(page: Page) {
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
      body: JSON.stringify({ csrf_token: randomUUID() }),
    }),
  );
  await page.route('**/api/v1/auth/me', (route) =>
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
      body: JSON.stringify(
        route.request().method() === 'POST' ? THREAD : [THREAD],
      ),
    }),
  );
  await page.route('**/api/v1/chat-threads/*/messages', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        thread_id: THREAD.id,
        messages: [],
        interrupt: null,
      }),
    }),
  );
  await page.route('**/api/v1/chat', (route) =>
    route.fulfill({
      status: 500,
      contentType: 'application/json',
      body: JSON.stringify({
        code: 'INTERNAL_ERROR',
        message: '服务异常，请稍后重试',
        request_id: 'req-500',
      }),
    }),
  );
}

test('chat 接口 500 时页面不白屏并提示错误', async ({ page }) => {
  await mockApi(page);

  await page.goto('/advisor?thread=thread-1');
  await expect(page.locator('.thread-item').first()).toBeVisible({
    timeout: 15000,
  });

  const composer = page.locator('.chat-composer textarea');
  await composer.fill('PCS 报过温降额，应该怎么排查？');
  await composer.press('Enter');

  await expect(page.locator('.advisor-page')).toBeVisible();
  const alert = page.locator('.chat-alert');
  await expect(alert).toContainText(/错误|失败|重试/);
  await expect(composer).toBeEnabled();

  await page.screenshot({ path: screenshotPath('error.png') });
});
