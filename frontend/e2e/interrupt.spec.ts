import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

import { expect, test, type Page } from '@playwright/test';

const THREAD = {
  id: 'thread-1',
  title: '储能运维咨询',
  created_at: '2026-12-07T00:00:00Z',
  updated_at: '2026-12-07T00:00:00Z',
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

const CLARIFY_INTERRUPT = {
  id: 'i-clarify',
  value: {
    kind: 'clarify',
    questions: [
      {
        id: 'scene',
        text: '现场更接近哪种情况？',
        options: ['设备过温/降额', '电池簇压差'],
        allow_text: true,
      },
      {
        id: 'goal',
        text: '最想先拿到什么？',
        options: ['原因定位', '处置步骤'],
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

async function waitModalOpen(page: Page) {
  await expect(page.locator('.ant-modal')).toHaveCSS('opacity', '1');
}

async function mockApi(page: Page, interrupts: unknown[]) {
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
        interrupt: interrupts,
      }),
    }),
  );
}

async function mockChat(page: Page, requests: unknown[]) {
  await page.route('**/api/v1/chat', async (route) => {
    const body = route.request().postDataJSON() as { decision?: unknown };
    requests.push(body);
    const events = body.decision
      ? ['event: message', `data: ${JSON.stringify('运维方案保存成功')}`, '']
      : [];
    events.push('event: done', 'data: "[DONE]"', '');
    await route.fulfill({
      status: 200,
      headers: { 'content-type': 'text/event-stream' },
      body: events.join('\n'),
    });
  });
}

async function openAdvisor(page: Page) {
  await page.goto('/advisor?thread=thread-1');
  await expect(page.getByText('待确认事项')).toBeVisible({ timeout: 15000 });
  await waitModalOpen(page);
}

test('澄清：多问题一次中断并可提交', async ({ page }) => {
  const requests: unknown[] = [];
  await mockApi(page, [CLARIFY_INTERRUPT]);
  await mockChat(page, requests);
  await openAdvisor(page);

  await expect(page.getByText('补充现场信息')).toBeVisible();
  await expect(page.getByText('现场更接近哪种情况？')).toBeVisible();
  await expect(page.getByText('最想先拿到什么？')).toBeVisible();
  await page.screenshot({ path: screenshotPath('interrupt-clarify.png') });

  const modal = page.locator('.ant-modal-content');
  await modal.getByRole('radio', { name: '电池簇压差' }).check();
  await modal.getByPlaceholder('也可以直接输入').nth(1).fill('处置步骤');
  await modal.getByRole('button', { name: /提\s*交/ }).click();
  await expect.poll(() => requests.length).toBe(1);

  const body = requests[0] as { decision: Record<string, unknown> };
  expect(body.decision).toEqual({
    'i-clarify': { scene: '电池簇压差', goal: '处置步骤' },
  });
});

test('计划编辑后批准', async ({ page }) => {
  const requests: unknown[] = [];
  await mockApi(page, [PLAN_INTERRUPT]);
  await mockChat(page, requests);
  await openAdvisor(page);

  const modal = page.locator('.ant-modal-content');
  await expect(modal.getByText('PCS 过温处置方案')).toBeVisible();
  await modal.getByRole('button', { name: /编\s*辑/ }).click();
  await modal.locator('input').first().fill('PCS 过温处置方案（修订）');
  await page.screenshot({ path: screenshotPath('interrupt-edit.png') });

  await modal.getByRole('button', { name: '保存修改' }).click();
  await expect.poll(() => requests.length).toBe(1);
  const body = requests[0] as {
    decision: Record<string, { action: string; plan: { plan_name: string } }>;
  };
  expect(Object.keys(body.decision)).toEqual(['i-plan']);
  expect(body.decision['i-plan'].action).toBe('edit');
  expect(body.decision['i-plan'].plan.plan_name).toBe('PCS 过温处置方案（修订）');

  await expect(page.locator('.ant-modal-content')).toBeHidden({
    timeout: 10000,
  });
  await expect(page.getByText('运维方案保存成功')).toBeVisible();
  await page.screenshot({
    path: screenshotPath('interrupt-edit-approved.png'),
  });
});

test('并行：两张卡片分别恢复', async ({ page }) => {
  const requests: unknown[] = [];
  await mockApi(page, [PLAN_INTERRUPT, CLARIFY_INTERRUPT]);
  await mockChat(page, requests);
  await openAdvisor(page);

  await expect(page.getByText('是否确认保存这份运维推荐方案？')).toBeVisible();
  await expect(page.getByText('补充现场信息')).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 1200 });
  await page.screenshot({ path: screenshotPath('interrupt-parallel.png') });

  const planCard = page
    .locator('.ant-card')
    .filter({ hasText: '是否确认保存这份运维推荐方案？' });
  await planCard.getByRole('button', { name: '确认保存' }).click();
  await expect.poll(() => requests.length).toBe(1);
  const firstBody = requests[0] as { decision: Record<string, unknown> };
  expect(Object.keys(firstBody.decision)).toEqual(['i-plan']);
  await expect(page.getByText('运维方案保存成功')).toBeVisible();
  await expect(page.getByText('补充现场信息')).toBeVisible();
  await page.screenshot({
    path: screenshotPath('interrupt-parallel-after-first.png'),
  });

  const modal = page.locator('.ant-modal-content');
  await modal.getByRole('radio', { name: '设备过温/降额' }).check();
  await modal.getByPlaceholder('也可以直接输入').nth(1).fill('原因定位');
  await modal.getByRole('button', { name: /提\s*交/ }).click();
  await expect.poll(() => requests.length).toBe(2);
  const secondBody = requests[1] as { decision: Record<string, unknown> };
  expect(Object.keys(secondBody.decision)).toEqual(['i-clarify']);
  await expect(page.locator('.ant-modal-content')).toBeHidden({
    timeout: 10000,
  });
  await page.screenshot({
    path: screenshotPath('interrupt-parallel-after-second.png'),
  });
});

test('decision 使用中断 id，刷新后仍可恢复', async ({ page }) => {
  const requests: unknown[] = [];
  await mockApi(page, [CLARIFY_INTERRUPT]);
  await mockChat(page, requests);
  await openAdvisor(page);

  async function answerClarify() {
    const modal = page.locator('.ant-modal-content');
    await modal.getByRole('radio', { name: '设备过温/降额' }).check();
    await modal.getByPlaceholder('也可以直接输入').nth(1).fill('原因定位');
    await modal.getByRole('button', { name: /提\s*交/ }).click();
  }

  await answerClarify();
  await expect.poll(() => requests.length).toBe(1);
  expect(
    Object.keys((requests[0] as { decision: Record<string, unknown> }).decision),
  ).toEqual(['i-clarify']);

  await page.reload();
  await expect(page.getByText('补充现场信息')).toBeVisible();
  await waitModalOpen(page);
  await page.screenshot({ path: screenshotPath('interrupt-refreshed.png') });
  await answerClarify();
  await expect.poll(() => requests.length).toBe(2);
  expect(
    Object.keys((requests[1] as { decision: Record<string, unknown> }).decision),
  ).toEqual(['i-clarify']);
});
