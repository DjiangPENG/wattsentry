import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

import { expect, test, type Page } from '@playwright/test';

const THREAD = {
  id: 'thread-1',
  title: '储能运维咨询',
  created_at: '2026-12-08T00:00:00Z',
  updated_at: '2026-12-08T00:00:00Z',
};

const THREAD_2 = {
  ...THREAD,
  id: 'thread-2',
  title: '第二个会话',
};

const USER = {
  id: 1,
  username: 'tester',
  email: 'tester@example.com',
  displayName: '测试用户',
  emailVerified: true,
};

const REPLY = '建议先检查散热风道和滤网。';
const SUGGESTION = 'PCS 过温后应该先查哪些项目？';

const CLARIFY_INTERRUPT = {
  id: 'i-clarify',
  value: {
    kind: 'clarify',
    questions: [
      {
        id: 'scene',
        text: '现场更接近哪种情况？',
        options: ['设备过温/降额'],
        allow_text: true,
      },
    ],
  },
};

function screenshotPath(name: string): string {
  const dir = path.resolve(process.cwd(), '../reports/e2e');
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, name);
}

function sseReply(): string {
  return [
    'event: message',
    `data: ${JSON.stringify(REPLY)}`,
    '',
    'event: done',
    'data: [DONE]',
    '',
  ].join('\n');
}

function sseInterrupt(): string {
  return [
    'event: interrupt',
    `data: ${JSON.stringify(CLARIFY_INTERRUPT)}`,
    '',
    'event: done',
    'data: [DONE]',
    '',
  ].join('\n');
}

async function mockApi(
  page: Page,
  suggestions: (string | null)[],
  counts: { suggestion: number },
  threads: (typeof THREAD)[] = [THREAD],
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
        route.request().method() === 'POST' ? THREAD : threads,
      ),
    }),
  );
  await page.route('**/api/v1/chat-threads/*/messages', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ thread_id: THREAD.id, messages: [], interrupt: null }),
    }),
  );
  await page.route('**/api/v1/chat/suggestion', async (route) => {
    counts.suggestion += 1;
    const suggestion = suggestions.shift() ?? null;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ suggestion }),
    });
  });
}

async function mockChat(page: Page, body: string, requests: unknown[] = []) {
  await page.route('**/api/v1/chat', async (route) => {
    requests.push(route.request().postDataJSON());
    await route.fulfill({
      status: 200,
      headers: { 'content-type': 'text/event-stream' },
      body,
    });
  });
}

async function openAdvisor(page: Page) {
  await page.goto('/advisor?thread=thread-1');
  await expect(page.locator('.thread-item').first()).toBeVisible({
    timeout: 15000,
  });
}

async function sendMessage(page: Page, text: string) {
  const input = page.locator('.chat-composer textarea');
  await input.fill(text);
  await input.press('Enter');
}

test('正常回复后显示建议，开始输入后消失', async ({ page }) => {
  const counts = { suggestion: 0 };
  await mockApi(page, [SUGGESTION], counts);
  await mockChat(page, sseReply());
  await openAdvisor(page);

  await sendMessage(page, 'PCS 报过温降额怎么办？');
  await expect(page.getByText(REPLY)).toBeVisible();

  const ghost = page.locator('.composer-suggestion');
  await expect(ghost).toHaveText(SUGGESTION);
  await expect.poll(() => counts.suggestion).toBe(1);

  await page.locator('.chat-composer textarea').fill('P');
  await expect(ghost).toHaveCount(0);
});

test('Tab 采纳建议后可发送', async ({ page }) => {
  const counts = { suggestion: 0 };
  const requests: unknown[] = [];
  await mockApi(page, [SUGGESTION], counts);
  await mockChat(page, sseReply(), requests);
  await openAdvisor(page);

  await sendMessage(page, 'PCS 报过温降额怎么办？');
  const ghost = page.locator('.composer-suggestion');
  await expect(ghost).toHaveText(SUGGESTION);
  await expect(page.getByText('Tab 采纳建议')).toBeVisible();

  const input = page.locator('.chat-composer textarea');
  await input.press('Tab');
  await expect(input).toHaveValue(SUGGESTION);
  await expect(ghost).toHaveCount(0);

  await input.press('Enter');
  await expect.poll(() => requests.length).toBe(2);
  expect((requests[1] as { message: string }).message).toBe(SUGGESTION);
});

test('回复以中断结束时不出建议', async ({ page }) => {
  const counts = { suggestion: 0 };
  await mockApi(page, [SUGGESTION], counts);
  await mockChat(page, sseInterrupt());
  await openAdvisor(page);

  await sendMessage(page, 'PCS 报过温降额怎么办？');
  await expect(page.getByText('待确认事项')).toBeVisible();

  expect(counts.suggestion).toBe(0);
  await expect(page.locator('.composer-suggestion')).toHaveCount(0);
});

test('关闭建议后不请求，刷新保持，重新开启后恢复', async ({ page }) => {
  const counts = { suggestion: 0 };
  await mockApi(page, [SUGGESTION, SUGGESTION], counts);
  await mockChat(page, sseReply());

  await page.goto('/advisor?thread=thread-1');
  await page.evaluate(() =>
    window.localStorage.setItem('wattsentry_suggestion_enabled', '0'),
  );
  await page.reload();
  await expect(page.locator('.thread-item')).toBeVisible({ timeout: 15000 });
  await expect(
    page.getByRole('button', { name: '追问建议' }),
  ).toHaveAttribute('aria-pressed', 'false');

  await sendMessage(page, 'PCS 报过温降额怎么办？');
  await expect(page.getByText(REPLY)).toBeVisible();
  expect(counts.suggestion).toBe(0);
  await expect(page.locator('.composer-suggestion')).toHaveCount(0);

  await page.reload();
  await expect(page.locator('.thread-item')).toBeVisible({ timeout: 15000 });
  await expect(
    page.getByRole('button', { name: '追问建议' }),
  ).toHaveAttribute('aria-pressed', 'false');
  await sendMessage(page, '刷新后再问');
  await expect(page.getByText(REPLY).first()).toBeVisible();
  expect(counts.suggestion).toBe(0);

  await page.getByRole('button', { name: '追问建议' }).click();
  await expect(
    page.getByRole('button', { name: '追问建议' }),
  ).toHaveAttribute('aria-pressed', 'true');
  // 重新开启会立即为当前会话补一条建议
  await expect(page.locator('.composer-suggestion')).toHaveText(SUGGESTION);

  await sendMessage(page, '再问一个排查顺序');
  await expect(page.locator('.composer-suggestion')).toHaveText(SUGGESTION);
  await expect.poll(() => counts.suggestion).toBe(2);
});

test('切换会话后旧建议消失', async ({ page }) => {
  const counts = { suggestion: 0 };
  await mockApi(page, [SUGGESTION], counts, [THREAD, THREAD_2]);
  await mockChat(page, sseReply());
  await openAdvisor(page);

  await sendMessage(page, 'PCS 报过温降额怎么办？');
  await expect(page.locator('.composer-suggestion')).toHaveText(SUGGESTION);

  await page
    .locator('.thread-item')
    .filter({ hasText: '第二个会话' })
    .click();

  await expect(page.locator('.composer-suggestion')).toHaveCount(0);
  expect(counts.suggestion).toBe(1);
});

test('建议在 390px 与 1440px 视口下不遮挡发送按钮', async ({ page }) => {
  const counts = { suggestion: 0 };
  await mockApi(page, [SUGGESTION], counts);
  await mockChat(page, sseReply());
  await openAdvisor(page);

  await page.setViewportSize({ width: 390, height: 900 });
  const baselineOverflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  console.log('baseline overflow at 390px:', baselineOverflow);

  await sendMessage(page, 'PCS 报过温降额怎么办？');
  const ghost = page.locator('.composer-suggestion');
  await expect(ghost).toHaveText(SUGGESTION);

  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const ghostBox = await ghost.boundingBox();
    const sendBox = await page
      .getByRole('button', { name: '发送' })
      .boundingBox();
    expect(ghostBox).not.toBeNull();
    expect(sendBox).not.toBeNull();
    if (ghostBox && sendBox) {
      expect(ghostBox.x + ghostBox.width).toBeLessThanOrEqual(sendBox.x);
    }
    const overflow = await page.evaluate(
      () =>
        document.documentElement.scrollWidth -
        document.documentElement.clientWidth,
    );
    console.log(`overflow at ${width}px:`, overflow);
    expect(overflow).toBeLessThanOrEqual(baselineOverflow);
    await page.screenshot({
      path: screenshotPath(`prompt-suggestion-${width}.png`),
    });
  }

  await expect(
    page.getByRole('button', { name: '追问建议' }),
  ).toHaveAttribute('aria-pressed', 'true');
});
