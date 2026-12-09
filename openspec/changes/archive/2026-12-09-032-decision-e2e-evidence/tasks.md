# Tasks

## 1. Decision E2E

- [x] 1.1 在 `frontend/e2e/decision.spec.ts` 中建立有状态 mock：登录前 `auth/me` 返回 401、登录后返回用户；历史接口在保存前返回方案中断，保存后返回成功消息；验证：界面登录后能看到方案确认卡
- [x] 1.2 实现用例：点击「确认保存」，断言 decision 请求为 `{ 'i-plan': { action: 'approve' } }`、出现 `/已保存|保存成功/`；`page.reload()` 后再次断言成功文案可见且确认卡消失；验证：用例通过并生成 `reports/e2e/decision.png`

## 2. 回归验证

- [x] 2.1 运行 `npx playwright test e2e/decision.spec.ts`；验证：用例通过
- [x] 2.2 运行 `npx playwright test` 全量 E2E；验证：所有用例通过，interrupt / citation 等既有用例无回归

## Workflow follow-up

- 实现完成后运行 `openspec validate 032-decision-e2e-evidence --strict` 并归档该 change。
