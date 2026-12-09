import { randomUUID } from 'node:crypto';

import { expect, test, type Page } from '@playwright/test';

const THREAD = {
  id: 'thread-1',
  title: '储能运维咨询',
  created_at: '2026-12-08T00:00:00Z',
  updated_at: '2026-12-08T00:00:00Z',
};

const USER = {
  id: 1,
  username: 'tester',
  email: 'tester@example.com',
  displayName: '测试用户',
  emailVerified: true,
};

const TODO_TRACE = [
  {
    id: 'call-1',
    kind: 'tool',
    title: '执行工具',
    status: 'done',
    toolName: 'write_todos',
    params: {
      todos: [
        { content: '检索 PCS 过温资料', status: 'pending' },
        { content: '汇总排查步骤', status: 'pending' },
        { content: '生成处置建议', status: 'pending' },
      ],
    },
    summary: '已更新任务清单',
    durationMs: 120,
  },
  {
    id: 'call-2',
    kind: 'tool',
    title: '检索知识库',
    status: 'done',
    toolName: 'retrieve_document_chunks',
    params: { query: 'PCS 过温' },
    summary: '命中 3 条知识片段',
    durationMs: 860,
  },
  {
    id: 'call-3',
    kind: 'tool',
    title: '执行工具',
    status: 'done',
    toolName: 'write_todos',
    params: {
      todos: [
        { content: '检索 PCS 过温资料', status: 'completed' },
        { content: '汇总排查步骤', status: 'completed' },
        { content: '生成处置建议', status: 'in_progress' },
      ],
    },
    summary: '已更新任务清单',
    durationMs: 90,
  },
];

const HISTORY = {
  thread_id: 'thread-1',
  messages: [
    { role: 'user', content: 'PCS 报 E-021 过温降额，应该怎么排查？' },
    {
      role: 'assistant',
      content: '建议先检查散热风道和滤网。',
      trace: TODO_TRACE,
    },
  ],
  interrupt: null,
};

const EMPTY_HISTORY = {
  thread_id: 'thread-1',
  messages: [],
  interrupt: null,
};

async function mockApi(page: Page, history: unknown = HISTORY) {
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

async function installStreamMock(page: Page) {
  await page.addInitScript(() => {
    const originalFetch = window.fetch.bind(window);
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
      const events: [string, unknown][] = [
        [
          'trace',
          {
            id: 'call-1',
            kind: 'tool',
            title: '执行工具',
            status: 'running',
            toolName: 'write_todos',
            params: {
              todos: [
                { content: '检索 PCS 过温资料', status: 'in_progress' },
                { content: '生成处置建议', status: 'pending' },
              ],
            },
          },
        ],
        [
          'trace',
          {
            id: 'call-1',
            kind: 'tool',
            title: '执行工具',
            status: 'done',
            toolName: 'write_todos',
            summary: '已更新任务清单',
            durationMs: 150,
          },
        ],
        ['message', '已按清单开始排查。'],
        ['done', '[DONE]'],
      ];
      const body = events
        .map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
        .join('');
      return new Response(body, {
        status: 200,
        headers: { 'content-type': 'text/event-stream' },
      });
    };
  });
}

test('历史思考过程把 write_todos 渲染为任务清单', async ({ page }) => {
  await mockApi(page);
  await page.goto('/advisor?thread=thread-1');
  await expect(page.locator('.thread-item').first()).toBeVisible({
    timeout: 15000,
  });

  const checklist = page.locator('.trace-todo');
  await expect(checklist).toBeVisible();
  await expect(checklist.locator('.trace-group__head strong')).toHaveText(
    '任务清单',
  );
  await expect(checklist.locator('.trace-todo__progress')).toHaveText('2/3');
  await expect(checklist.locator('.trace-todo__item')).toHaveCount(3);

  const completed = checklist.locator('.trace-todo__item--completed');
  await expect(completed).toHaveCount(2);
  await expect(completed.first().locator('.trace-todo__text')).toHaveText(
    '检索 PCS 过温资料',
  );
  await expect(
    checklist.locator('.trace-todo__item--in_progress .trace-todo__text'),
  ).toHaveText('生成处置建议');

  // write_todos 不再作为普通工具步骤重复出现
  await expect(page.locator('.trace-group')).toHaveCount(1);
  await expect(page.locator('.trace-group strong')).toHaveText('检索知识库');
});

test('流式 write_todos 事件实时渲染任务清单', async ({ page }) => {
  await mockApi(page, EMPTY_HISTORY);
  await installStreamMock(page);
  await page.goto('/advisor?thread=thread-1');
  await expect(page.locator('.thread-item').first()).toBeVisible({
    timeout: 15000,
  });

  const input = page.locator('.chat-composer textarea');
  await input.fill('帮我排查 PCS 过温');
  await input.press('Enter');

  const checklist = page.locator('.trace-todo');
  await expect(checklist).toBeVisible();
  await expect(checklist.locator('.trace-todo__progress')).toHaveText('0/2');
  await expect(
    checklist.locator('.trace-todo__item--in_progress .trace-todo__text'),
  ).toHaveText('检索 PCS 过温资料');
  await expect(checklist.locator('.trace-todo__item--pending')).toHaveCount(1);
  await expect(page.getByText('已按清单开始排查。')).toBeVisible();
});
