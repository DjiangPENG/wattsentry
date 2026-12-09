# Design

## Context

动机见 `proposal.md`。现状：

- `interrupt.spec.ts:236` 已经覆盖 decision 使用中断 ID 与刷新恢复，但它的断言对象是澄清卡，截图名为 `interrupt-refreshed.png`。
- 方案确认卡由 `InterruptCard` 渲染，`PLAN_INTERRUPT` 的 `action` 包含 `approve`，按钮文案为「确认保存」。
- `AdvisorPage.respondToInterrupt` 在提交后立即移除待确认卡片，并通过 SSE 追加助手消息。
- 现有 E2E 通过 `page.route` mock 接口；Playwright 后注册的路由优先。

## Goals / Non-Goals

**Goals:**

- 用一条独立用例证明：界面登录 → 方案确认卡 → 确认保存 → 成功提示 → 刷新后成功结果仍可见。
- 产出 `reports/e2e/decision.png`。

**Non-Goals:**

- 不重复计划编辑、并行中断、澄清等已有用例。
- 不测试真实后端持久化；刷新后的历史由有状态 mock 提供。
- 不修改产品代码。

## Decisions

1. **有状态 mock**：`auth/me` 在登录前返回 401、登录成功后返回用户，保证 `page.reload()` 后会话仍有效；历史接口在确认保存前返回待确认中断，保存后返回成功消息且 `interrupt: null`。
2. **SSE 只回成功消息**：`POST /api/v1/chat` 收到 `decision` 后返回 `event: message`「运维方案保存成功」与 `done`，与现有 `interrupt.spec.ts` 的 mock 一致。
3. **断言 decision 请求体**：`{ 'i-plan': { action: 'approve' } }`，确认提交的是中断 ID 而非会话 ID。
4. **刷新后断言成功文案**：`page.reload()` 后等待历史加载完成，断言 `/已保存|保存成功/` 可见且 `.ant-modal-content` 不存在。
5. **截图放在刷新后**：`decision.png` 记录刷新后仍可见的成功结果，直接对应本条证据的验收点。

## Risks / Trade-offs

- [刷新后历史尚未加载就断言] → 使用 Playwright web-first 断言并给 15s 超时。
- [登录弹窗类名变化] → 沿用 `citation.spec.ts` 已验证的 `.auth-modal` 选择器。
- [成功文案变化] → 断言用正则 `/已保存|保存成功/`，mock 自身提供文案。
