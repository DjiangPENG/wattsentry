# Design

## Context

动机见 `proposal.md`。相关现状：

- 现有 `interrupt.spec.ts` 的 `mockChat` 只返回 `event: done`；编辑与并行用例在动作前截图。
- 刷新用例（`interrupt.spec.ts:199-225`）的历史 mock 每次返回同一中断，只证明前端按历史渲染。
- 生产 checkpointer 是 `AsyncPostgresSaver`；测试按 `test-harness` 约定不连数据库、不联网。

## Goals / Non-Goals

**Goals:**

- 为「编辑后批准」「并行依次恢复」「刷新后卡片与 id」提供动作后的截图内容证据。
- 用真实编译图 + InMemorySaver 证明中断 id 在 `get_chat_history` 前后保持一致。

**Non-Goals:**

- 不验证 Postgres 真实持久化；该层留给人工冒烟。
- 不改产品 UI、不加 ErrorBoundary。
- 不覆盖 SSE `event: error` 等其它错误路径。

## Decisions

1. **用 mock 的恢复响应制造可见的批准结果**：当 `POST /api/v1/chat` 携带 `decision` 时，mock 返回一条助手消息「运维方案保存成功」再 `done`。截图因此有可读的成功态，而不是只证明弹窗消失。
2. **并行用例从「只恢复第一张」扩展为「两张依次恢复」**：第一张确认后截图剩余澄清卡；回答并提交后再截图弹窗消失，并断言第二次 `decision` 键为 `i-clarify`。
3. **刷新用例补截图**：reload 后卡片重现即截图，再提交并断言 id 不变。
4. **持久化用图级集成测试而非 Postgres 集成测试**：`InMemorySaver` + 真实图 + `ChatThreadService`（fake repository），断言恢复前后历史中的中断 id；避免违反测试隔离。
5. **截图命名沿用 `reports/e2e/interrupt-*.png`**：四张新图与现有截图并列，便于审计按文件名查找。

## Risks / Trade-offs

- [mock 成功消息不等于真实后端落库] → 作为已知限制写入验收说明；真实落库仍由后端单测与人工冒烟覆盖。
- [截图时机不稳定] → 先断言可见文本/卡片数量，再截图。
- [InMemorySaver 与 Postgres 行为差异] → 测试只证明图与服务层的 id 传递；不宣称覆盖数据库持久化。
