import { randomUUID } from 'node:crypto';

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

const DOCUMENT = {
  id: 3,
  name: 'PCS 运维手册',
  doc_name: 'pcs-manual.pdf',
  doc_type: 'manual',
  source: 'kb/pcs-manual.pdf',
  image_url: null,
  description: 'PCS 告警与处置',
  version: 'v1',
  updated_at: '2026-12-01T00:00:00Z',
  applicable_scope: 'PCS',
  highlights: [],
  status: 'active',
};

const REPLY = '建议先检查散热风道和滤网。';
const PARTIAL = '部分回答';
const PLACEHOLDER =
  '描述你的储能运维问题，例如：PCS 报 E-021 过温降额，应该怎么排查？';
const FOLLOWUP_PLACEHOLDER = '继续提问…';

const HISTORY = {
  'thread-1': { thread_id: 'thread-1', messages: [], interrupt: null },
  'thread-2': { thread_id: 'thread-2', messages: [], interrupt: null },
};

async function mockApi(
  page: Page,
  options: {
    threads?: (typeof THREAD)[];
    history?: Record<string, unknown>;
    documents?: unknown[];
    documentsStatus?: number;
  } = {},
) {
  const threads = options.threads ?? [THREAD];
  const history = options.history ?? HISTORY;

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
      body: JSON.stringify(threads),
    }),
  );
  await page.route('**/api/v1/chat-threads/*/messages', (route) => {
    const match = route.request().url().match(/chat-threads\/([^/]+)\/messages/);
    const payload = history[match?.[1] ?? ''] ?? {
      thread_id: match?.[1] ?? '',
      messages: [],
      interrupt: null,
    };
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(payload),
    });
  });
  await page.route('**/api/v1/chat/suggestion', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ suggestion: null }),
    }),
  );
  await page.route('**/api/v1/documents', (route) => {
    if (options.documentsStatus && options.documentsStatus >= 400) {
      return route.fulfill({
        status: options.documentsStatus,
        contentType: 'application/json',
        body: JSON.stringify({ message: '文档服务不可用' }),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(options.documents ?? [DOCUMENT]),
    });
  });
}

async function installChatMock(
  page: Page,
  mode: 'reply' | 'hang-with-chunk' | 'hang-empty',
) {
  await page.addInitScript(
    ({ mode, reply, partial }) => {
      const target = window as unknown as {
        __chatRequests: Record<string, unknown>[];
      };
      target.__chatRequests = [];
      const originalFetch = window.fetch.bind(window);
      let chatCalls = 0;

      window.fetch = async (input, init) => {
        const requestInit = init ?? {};
        const url =
          typeof input === 'string'
            ? input
            : input instanceof Request
              ? input.url
              : String(input);
        const pathname = new URL(url, window.location.origin).pathname;
        if (pathname !== '/api/v1/chat' || requestInit.method !== 'POST') {
          return originalFetch(input, init);
        }

        chatCalls += 1;
        try {
          target.__chatRequests.push(
            JSON.parse(String(requestInit.body ?? '{}')),
          );
        } catch {
          target.__chatRequests.push({});
        }

        if (mode === 'reply' || chatCalls > 1) {
          const done = [
            'event: message',
            `data: ${JSON.stringify(reply)}`,
            '',
            'event: done',
            'data: "[DONE]"',
            '',
          ].join('\n');
          return new Response(done, {
            status: 200,
            headers: { 'content-type': 'text/event-stream' },
          });
        }

        const encoder = new TextEncoder();
        const stream = new ReadableStream<Uint8Array>({
          start(controller) {
            if (mode === 'hang-with-chunk') {
              controller.enqueue(
                encoder.encode(
                  ['event: message', `data: ${JSON.stringify(partial)}`, '', ''].join(
                    '\n',
                  ),
                ),
              );
            }
            const abort = () => {
              try {
                controller.error(new DOMException('Aborted', 'AbortError'));
              } catch {
                // 流已关闭时忽略
              }
            };
            if (requestInit.signal?.aborted) {
              abort();
            } else {
              requestInit.signal?.addEventListener('abort', abort, { once: true });
            }
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { 'content-type': 'text/event-stream' },
        });
      };
    },
    { mode, reply: REPLY, partial: PARTIAL },
  );
}

async function openAdvisor(page: Page) {
  await page.goto('/advisor?thread=thread-1');
  await expect(page.locator('.thread-item').first()).toBeVisible({
    timeout: 15000,
  });
}

function composer(page: Page) {
  return page.locator('.chat-composer textarea');
}

async function sendMessage(page: Page, text: string) {
  const input = composer(page);
  await input.fill(text);
  await input.press('Enter');
}

async function chatRequests(
  page: Page,
): Promise<Record<string, unknown>[]> {
  return page.evaluate(
    () =>
      (window as unknown as { __chatRequests: Record<string, unknown>[] })
        .__chatRequests,
  );
}

async function chatMessages(page: Page): Promise<(string | undefined)[]> {
  return page.evaluate(() =>
    (
      window as unknown as { __chatRequests: { message?: string }[] }
    ).__chatRequests.map((item) => item.message),
  );
}

async function pickDocument(page: Page) {
  await page.getByRole('button', { name: '添加上下文' }).click();
  await page.getByRole('menuitem', { name: '从文档库添加' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await page
    .locator('.doc-picker__item')
    .filter({ hasText: DOCUMENT.name })
    .click();
  await dialog.getByRole('button', { name: /添\s*加/ }).click();
  await expect(page.locator('.composer-chip')).toBeVisible();
}

test('空会话显示长示例，发送后切换为简短占位', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'reply');
  await openAdvisor(page);

  await expect(composer(page)).toHaveAttribute('placeholder', PLACEHOLDER);
  await sendMessage(page, 'PCS 报过温降额怎么办？');
  await expect(page.getByText(REPLY)).toBeVisible();
  await expect(composer(page)).toHaveAttribute(
    'placeholder',
    FOLLOWUP_PLACEHOLDER,
  );
});

test('已有历史消息时直接显示简短占位', async ({ page }) => {
  await mockApi(page, {
    history: {
      'thread-1': {
        thread_id: 'thread-1',
        messages: [
          { role: 'user', content: '历史问题' },
          { role: 'assistant', content: '历史回答' },
        ],
        interrupt: null,
      },
    },
  });
  await installChatMock(page, 'reply');
  await openAdvisor(page);

  await expect(page.getByText('历史回答')).toBeVisible();
  await expect(composer(page)).toHaveAttribute(
    'placeholder',
    FOLLOWUP_PLACEHOLDER,
  );
});

test('「+」选择文档后显示 chip 并把文档注入消息', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'reply');
  await openAdvisor(page);

  await expect(composer(page)).toHaveAttribute('placeholder', PLACEHOLDER);
  await pickDocument(page);
  await expect(page.locator('.composer-chip')).toContainText(DOCUMENT.name);

  await sendMessage(page, '应该怎么排查？');
  await expect(page.getByText(REPLY)).toBeVisible();
  await expect(page.locator('.composer-chip')).toHaveCount(0);

  await expect.poll(async () => (await chatMessages(page)).length).toBe(1);
  const messages = await chatMessages(page);
  expect(messages[0]).toContain(`《${DOCUMENT.name}》`);
  expect(messages[0]).toContain(`文档 ID ${DOCUMENT.id}`);
  expect(messages[0]).toContain('应该怎么排查？');
  await expect(page.getByText('本条提问限定文档', { exact: false })).toBeVisible();

  await sendMessage(page, '不选文档再问');
  await expect.poll(async () => (await chatMessages(page)).length).toBe(2);
  expect((await chatMessages(page))[1]).toBe('不选文档再问');
});

test('移除 chip 后不再注入文档，取消弹窗保留已选文档', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'reply');
  await openAdvisor(page);

  await pickDocument(page);
  await page.getByRole('button', { name: `移除文档 ${DOCUMENT.name}` }).click();
  await expect(page.locator('.composer-chip')).toHaveCount(0);

  await pickDocument(page);
  await page.getByRole('button', { name: '添加上下文' }).click();
  await page.getByRole('menuitem', { name: '从文档库添加' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name: /取\s*消/ }).click();
  await expect(page.locator('.composer-chip')).toContainText(DOCUMENT.name);

  await sendMessage(page, '只问原始问题');
  await expect(page.getByText(REPLY)).toBeVisible();
  await expect.poll(async () => (await chatMessages(page)).length).toBe(1);
  expect((await chatMessages(page))[0]).toContain(`《${DOCUMENT.name}》`);

  await pickDocument(page);
  await page.getByRole('button', { name: `移除文档 ${DOCUMENT.name}` }).click();
  await expect(page.locator('.composer-chip')).toHaveCount(0);
  await sendMessage(page, '清理后的原始问题');
  await expect.poll(async () => (await chatMessages(page)).length).toBe(2);
  expect((await chatMessages(page))[1]).toBe('清理后的原始问题');
});

test('切换会话时清空文档 chip', async ({ page }) => {
  await mockApi(page, { threads: [THREAD, THREAD_2] });
  await installChatMock(page, 'reply');
  await openAdvisor(page);

  await pickDocument(page);
  await page
    .locator('.thread-item')
    .filter({ hasText: '第二个会话' })
    .click();
  await expect(page.locator('.composer-chip')).toHaveCount(0);
});

test('文档列表加载失败时提示错误且输入仍可用', async ({ page }) => {
  await mockApi(page, { documentsStatus: 500 });
  await installChatMock(page, 'reply');
  await openAdvisor(page);

  await page.getByRole('button', { name: '添加上下文' }).click();
  await page.getByRole('menuitem', { name: '从文档库添加' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('alert')).toContainText('文档服务不可用');
  await expect(dialog.getByRole('button', { name: /添\s*加/ })).toBeDisabled();
  await dialog.getByRole('button', { name: /取\s*消/ }).click();

  await sendMessage(page, '文档加载失败也能提问');
  await expect(page.getByText(REPLY)).toBeVisible();
});

test('生成中停止保留部分回答，并可立即再次发送', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'hang-with-chunk');
  await openAdvisor(page);

  await sendMessage(page, '第一个问题');
  await expect(page.getByText(PARTIAL)).toBeVisible();
  await expect(page.getByRole('button', { name: '停止生成' })).toBeVisible();

  await page.getByRole('button', { name: '停止生成' }).click();
  await expect(page.getByRole('button', { name: '停止生成' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '发送' })).toBeVisible();
  await expect(page.getByText(PARTIAL)).toBeVisible();
  await expect(page.locator('.chat-alert')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '继续生成' })).toBeVisible();

  await sendMessage(page, '第二个问题');
  await expect(page.getByText(REPLY)).toBeVisible();
  await expect(page.getByRole('button', { name: '继续生成' })).toHaveCount(0);
  const requests = await page.evaluate(
    () =>
      (window as unknown as { __chatRequests: { message?: string }[] })
        .__chatRequests,
  );
  expect(requests.map((item) => item.message)).toEqual([
    '第一个问题',
    '第二个问题',
  ]);
});

test('没有输出时停止不留下空的助手气泡', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'hang-empty');
  await openAdvisor(page);

  await sendMessage(page, '还没输出就停止');
  await expect(page.getByRole('button', { name: '停止生成' })).toBeVisible();
  await page.getByRole('button', { name: '停止生成' }).click();
  await expect(page.getByRole('button', { name: '发送' })).toBeVisible();

  await expect(page.locator('.chat-message')).toHaveCount(1);
  await expect(page.locator('.chat-message--assistant')).toHaveCount(0);
  await expect(page.locator('.chat-alert')).toHaveCount(0);
});

test('停止后继续生成把片段追加到同一回答且不新增用户消息', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'hang-with-chunk');
  await openAdvisor(page);

  await sendMessage(page, '第一个问题');
  await expect(page.getByText(PARTIAL)).toBeVisible();
  await page.getByRole('button', { name: '停止生成' }).click();

  const continueButton = page.getByRole('button', { name: '继续生成' });
  await expect(continueButton).toBeVisible();
  await continueButton.click();

  await expect(page.getByText(REPLY)).toBeVisible();
  await expect(page.locator('.chat-message--assistant')).toHaveCount(1);
  const answer = page.locator('.chat-message--assistant .chat-message__bubble');
  await expect(answer).toContainText(PARTIAL);
  await expect(answer).toContainText(REPLY);
  await expect(page.locator('.chat-message--user')).toHaveCount(1);
  await expect(continueButton).toHaveCount(0);

  await expect.poll(async () => (await chatRequests(page)).length).toBe(2);
  const calls = await chatRequests(page);
  expect(calls[1].continuation).toBe(true);
  expect(calls[1].message).toBeUndefined();
});

test('无输出时停止后继续生成新建一条助手回答', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'hang-empty');
  await openAdvisor(page);

  await sendMessage(page, '没有输出就停止');
  await page.getByRole('button', { name: '停止生成' }).click();
  const continueButton = page.getByRole('button', { name: '继续生成' });
  await expect(continueButton).toBeVisible();
  await continueButton.click();

  await expect(page.getByText(REPLY)).toBeVisible();
  await expect(page.locator('.chat-message--assistant')).toHaveCount(1);
  await expect(page.locator('.chat-message--user')).toHaveCount(1);
  await expect(continueButton).toHaveCount(0);

  await expect.poll(async () => (await chatRequests(page)).length).toBe(2);
  const calls = await chatRequests(page);
  expect(calls[1].continuation).toBe(true);
});

test('停止后切换会话隐藏继续生成按钮', async ({ page }) => {
  await mockApi(page, { threads: [THREAD, THREAD_2] });
  await installChatMock(page, 'hang-empty');
  await openAdvisor(page);

  await sendMessage(page, '停一下');
  await page.getByRole('button', { name: '停止生成' }).click();
  await expect(page.getByRole('button', { name: '继续生成' })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 900 });
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);

  await page
    .locator('.thread-item')
    .filter({ hasText: '第二个会话' })
    .click();
  await expect(page.getByRole('button', { name: '继续生成' })).toHaveCount(0);
});

test('键盘可打开上下文菜单并移除文档 chip', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'reply');
  await openAdvisor(page);

  const add = page.getByRole('button', { name: '添加上下文' });
  await add.focus();
  await add.press('Enter');
  await expect(
    page.getByRole('menuitem', { name: '从文档库添加' }),
  ).toBeVisible();
  await page.keyboard.press('Escape');

  await pickDocument(page);
  const remove = page.getByRole('button', {
    name: `移除文档 ${DOCUMENT.name}`,
  });
  await remove.focus();
  await remove.press('Enter');
  await expect(page.locator('.composer-chip')).toHaveCount(0);
});

test('390px 视口下输入框、chip 与按钮不溢出', async ({ page }) => {
  await mockApi(page);
  await installChatMock(page, 'reply');
  await openAdvisor(page);
  await pickDocument(page);
  await expect(page.getByRole('dialog')).toBeHidden();

  await page.setViewportSize({ width: 390, height: 900 });
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
  await expect(page.getByRole('button', { name: '添加上下文' })).toBeVisible();
  await expect(page.getByRole('button', { name: '发送' })).toBeVisible();
  await expect(page.locator('.composer-chip')).toBeVisible();
});
