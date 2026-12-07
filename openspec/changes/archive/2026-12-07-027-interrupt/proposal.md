# Proposal

## Why

当前中断协议只把 `item.value` 发给前端，丢了 `id`；恢复时也只传一个裸 `decision`，无法表达“这是哪个中断的回答”。因此并行中断无法分别恢复，刷新页面后也拿不到中断 id。方案保存只有 approve / reject，用户想改一处方案项只能重新生成；信息不足时 Agent 直接进入方案生成，不会先澄清。与此同时，生产入口直接使用 DeepAgents 子代理，`init_orchestrator` 的 route 主图并未接线，导致“先澄清再生成”的节点无处落地。

## What Changes

- **主图接线**：`app/main.py` 从 `init_advisor(checkpointer)` 切换到 `init_orchestrator(checkpointer)`，让 `route → clarify → recommendation_plan` 真正进入生产链路；`recommendation_plan` 仍复用现有 DeepAgents 子代理。
- **澄清中断**：`AgentState` 增加 `clarify_answers: dict[str, str]`；新增 `clarify.py`，在“方案意图 + 消息缺少储能场景词 + 尚未澄清”时触发一次多问题中断，回答后写入 `clarify_answers` 并继续到 `recommendation_plan`。文档条目问答不经过 clarify。
- **计划编辑**：`save_ops_plan` 的 interrupt payload 增加 `kind: "plan"`、`allow_edit: true` 与 `action: ["approve", "edit", "reject"]`；`edit` 分支保留 `isinstance(decision, dict)` 类型保护，用 `OpsPlanCreate.model_validate` 校验形状，并逐个校验 `doc_id` 在 `documents` 表存在，校验失败不落库。
- **中断 id 协议**：SSE 的 `interrupt` 事件改为 `{id, value}`；历史接口把 `snapshot.interrupts` 与所有 `snapshot.tasks[].interrupts` 聚合去重后返回 `[{id, value}]`；`ChatHistoryResponse.interrupt` 改为 `list[dict] | None`；`ChatRequest.decision` 保持 dict，但语义改为 `{interrupt_id: value}`。
- **并行中断**：新增 `tests/test_parallel_interrupt.py`，用两个分支同时暂停的测试图验证“两个 id 各自恢复”；前端一次收到多个中断时渲染多张卡片，分别用 id 映射恢复。
- **前端通用卡片**：把 `AdvisorPage` 内联的方案确认弹窗抽成 `InterruptCard`，按 `value.kind` 渲染澄清问题列表、计划表单（含编辑）或其他确认卡；`types.ts` 增加 `InterruptPayload { id, value }`；`api.ts` 解析带 id 的中断；恢复请求统一发送 `{[interrupt_id]: value}`。
- **Playwright**：新增 `frontend/e2e/`、`playwright.config.ts` 与 `@playwright/test` 依赖，覆盖澄清、编辑后批准、并行两张卡三个场景，截图存 `reports/e2e/interrupt-clarify.png`、`interrupt-edit.png`、`interrupt-parallel.png`。
- **不启用 `interrupt_on`**：继续使用 `save_ops_plan` 内部 `interrupt()`，不改 DeepAgents 的 `interrupt_on` 配置。
- **BREAKING（内部协议）**：`interrupt` 响应从单个 dict 变为 `[{id, value}]`；`decision` 从裸值变为 id 映射。前端与后端同步升级，不保留旧格式兼容。

## Capabilities

### New Capabilities

- `interrupt-flow`: 多问题澄清、计划编辑、并行中断、中断 id 的流式与历史持久化，以及按 id 恢复的端到端行为。

### Modified Capabilities

- `deep-agent-orchestration`: “审批恢复”要求从 approve/reject 裸值升级为 id 映射恢复，并增加 edit 分支；仍然禁止启用 `interrupt_on`。
- `frontend-experience`: “现有接口契约保持不变”要求需要放行本次中断协议变更（`interrupt` 改为 `[{id,value}]`、`decision` 改为 id 映射），其余接口契约不变。

## Impact

- 后端：`app/agents/schemas.py`、`app/agents/clarify.py`（新增）、`app/agents/orchestrator.py`、`app/agents/tools.py`、`app/main.py`（主图切换）、`app/modules/chat/service.py`、`app/modules/chat/schemas.py`、`app/modules/chat_thread/service.py`、`app/modules/chat_thread/schemas.py`。
- 前端：`src/InterruptCard.tsx`（新增）、`src/AdvisorPage.tsx`、`src/api.ts`、`src/types.ts`、`e2e/`（新增）、`playwright.config.ts`、`package.json`、`package-lock.json`。
- 测试：`tests/test_clarify.py`、`tests/test_parallel_interrupt.py`（新增），以及 `tests/test_deep_agent.py`、`tests/test_lazy_runtime.py`、`tests/test_usage_ready.py` 等中断/生命周期用例同步更新。
- 验收产物：`reports/e2e/` 下三张截图。
- **不改**检索、评测、部署；不改 `.env`；不重灌 Milvus。

## 假设与决策

- 实际类名/工具名沿用现有代码：`AgentState`（不是 `RanoAgentState`）、`save_ops_plan`（不是 `save_rano_plan`），不重命名。
- 澄清问题与场景词改为储能域：场景词覆盖过温、降额、压差、功率因数、热失控、告警、故障、液冷、并网、消防、PCS/BMS/EMS、电池簇等；问题选项围绕“设备/告警现象”和“原因定位/处置步骤/恢复条件”。
- 触发规则放在 `clarify.py` + `route_node` 的确定性判断，不改 `intent_router` 提示词，保证可单测、可复现。
- 生产主图是顺序的 `clarify → recommendation_plan`，不会并行暂停；并行能力由测试图与前端多卡片覆盖。
- `clarify_answers` 一旦写入，同一会话后续不再触发澄清；这是本轮约定，后续如需按话题重置再单独设计。
- `edit` 视为“用户改完并批准保存”：校验通过后直接落库，不再二次确认。
- Playwright 使用路由拦截模拟登录、历史与 SSE，不依赖真实后端和模型；这样三张截图和 id 断言可稳定复现。
- “任务二 decision 用例”按新增的 Playwright decision 用例理解：断言请求体是 `{interrupt_id: value}`，并覆盖刷新后历史中断 id 恢复。
