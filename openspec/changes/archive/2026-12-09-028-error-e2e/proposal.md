# Proposal

## Why

现有 Playwright 用例只覆盖了成功路径；唯一涉及 500 的是文档选择器（`frontend/e2e/composer.spec.ts:364`），没有覆盖 `POST /api/v1/chat` 失败，也没有错误态截图。因此无法用可追溯的证据确认「后端 500 时页面不白屏」——审计已指出 `frontend/e2e/error.spec.ts` 与 `reports/e2e/error.png` 缺失。

## What Changes

- 新增 `frontend/e2e/error.spec.ts`：
  - mock 登录（`auth/csrf`、`auth/me`）、会话列表与会话历史正常返回。
  - `page.route('**/api/v1/chat')` 返回 500，响应体使用统一错误信封：`code=INTERNAL_ERROR`，`message` 含「失败 / 重试」字样，并带 `request_id`。
  - 在顾问页发送一条消息后断言：`.advisor-page` 仍可见、`.chat-alert` 文案匹配 `/错误|失败|重试/`、输入框仍可用；以此证明页面骨架未白屏。
  - 截图保存到 `reports/e2e/error.png`。
- 运行 `cd frontend && npx playwright test e2e/error.spec.ts` 验证用例通过并生成截图。
- **不改**产品代码、接口与现有成功路径用例，只补测试与证据。

## Capabilities

### New Capabilities

无。本变更只新增 E2E 用例与截图，不改变系统运行时行为。

### Modified Capabilities

无。现有能力的 requirement 不变。

## Impact

- 新增：`frontend/e2e/error.spec.ts`、`reports/e2e/error.png`。
- 修改：无（产品代码零改动）。
- 不影响：前端运行时逻辑、后端接口、检索与评测。
