# Tasks

## 1. 新增错误态 E2E

- [x] 1.1 新增 `frontend/e2e/error.spec.ts`：按「404 兜底 → auth/csrf → auth/me → chat-threads → chat-threads/*/messages → `**/api/v1/chat` 500」的顺序注册 mock；500 响应体为 `{code:"INTERNAL_ERROR", message:"服务异常，请稍后重试", request_id:"req-500"}`；验证：`cd frontend && npx playwright test e2e/error.spec.ts --list` 能列出该用例。
- [x] 1.2 在用例中打开顾问页并发送一条消息，断言 `.advisor-page` 可见、`.chat-alert` 匹配 `/错误|失败|重试/`、`.chat-composer textarea` 可用；验证：运行该用例通过。
- [x] 1.3 在错误提示出现后截图到 `reports/e2e/error.png`；验证：PNG 存在且非空，画面包含错误提示与顾问页骨架。

## 2. 验收

- [x] 2.1 运行 `cd frontend && npx playwright test e2e/error.spec.ts`；验证：1 个用例通过，无失败、无超时。
- [x] 2.2 检查 `reports/e2e/error.png` 存在且大小大于 0；验证：`test -s reports/e2e/error.png` 返回 0。
- [x] 2.3 检查改动范围：`git diff --name-only` 只包含 `frontend/e2e/error.spec.ts`、`reports/e2e/error.png` 与本变更的 `openspec/changes/028-error-e2e/` 文档；验证：无产品代码改动。`agent-service/eval/last_run.json` 为本次变更前已存在的生成物改动，不计入。

## Workflow follow-up

- 用户确认截图与用例后归档该 change。
- 归档前运行 `openspec validate 028-error-e2e`。
