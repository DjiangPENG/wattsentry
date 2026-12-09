# Proposal

## Why

decision 行为目前只在 `frontend/e2e/interrupt.spec.ts` 中覆盖，审计清单按文件名查找 `frontend/e2e/decision.spec.ts`、`reports/e2e/decision.png` 与 `page.reload` 证据时会落空。需要一份独立的方案确认 E2E，证明“确认保存 → 成功提示 → 刷新后仍可见”这条链路。

## What Changes

- 新增 `frontend/e2e/decision.spec.ts`：
  - 通过界面登录进入顾问页；
  - 触发方案确认卡，点击「确认保存」；
  - 断言 decision 请求按中断 ID 提交，并出现 `/已保存|保存成功/`；
  - `page.reload()` 后再次断言成功结果仍可见，确认卡不再出现；
  - 截图 `reports/e2e/decision.png`。
- 使用有状态的接口 mock：登录后 `/auth/me` 返回用户，确认保存后历史消息包含成功结果，保证刷新可复现。

## Capabilities

### New Capabilities

无。仅补测试证据，不改变系统行为，`.openspec.yaml` 设置 `skip_specs: true`。

### Modified Capabilities

无。

## Impact

- 仅影响 `frontend/e2e/` 与 `reports/e2e/`。
- 不修改前后端实现、接口或依赖。
