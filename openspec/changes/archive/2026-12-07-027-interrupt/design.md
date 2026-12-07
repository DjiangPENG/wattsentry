# Design

## Context

- 生产入口 `app/main.py` 当前把 `app.state.agent` 设为 `init_advisor(checkpointer)`，即直接使用 DeepAgents 方案子代理；`init_orchestrator` 虽有 route/chitchat/ticket 等节点，但未被任何入口调用。
- `save_ops_plan` 在工具内部调用 `interrupt()`，payload 目前只有 plan / confirm_info / action 两个动作；DeepAgents 未启用 `interrupt_on`。
- 聊天流在 `chat/service.py` 里只发 `item.value`；历史接口只取第一个 task 的中断值，都丢了 id。
- 前端确认逻辑内联在 `AdvisorPage.tsx`，`ChatHistory.interrupt` 是单个 `PlanInterrupt`，`decision` 是裸对象。
- 现有 spec 冲突：`frontend-experience` 要求“不修改请求/响应字段”，`deep-agent-orchestration` 要求 approve/reject 语义保持不变；本变更需要修改这两处。
- 已实测：LangGraph 1.2.x 的 `astream_events(..., version="v3")` 可同时拿到多个 `interrupt`，`Command(resume={id: value})` 能分别恢复；`stream.output` 是方法，需调用或由 `await stream.interrupts()` 驱动。

## Goals / Non-Goals

**Goals:**

- 让 `route → clarify → recommendation_plan` 进入真实生产链路。
- 中断在流式与历史中始终带 id，刷新后可继续。
- 计划支持编辑并安全校验后保存。
- 前端用一张通用卡支持澄清、计划编辑和并行多中断。

**Non-Goals:**

- 不让生产主图产生并行中断；并行只由测试图与前端多卡片覆盖。
- 不保留旧协议兼容层；前后端同版本发布。
- 不改 DeepAgents 的子代理组成、工具隔离或 `interrupt_on`。
- 不新增 REST 端点，不做数据库迁移。

## Decisions

### 1. 生产主图切换到 `init_orchestrator`

`main.py` 的 lifespan 改为 `app.state.agent = await init_orchestrator(checkpointer)`。`recommendation_plan` 节点仍调用 `await init_advisor()`，不传子图自己的 checkpointer，让父图持有会话状态与中断；子图内部 `save_ops_plan` 的 interrupt 由父图传播。

理由：不改入口就只能在测试图里验证澄清，验收“多问题一次中断”不会在真实对话里发生。备选是把澄清做成 DeepAgents 中间件，但偏离用户给定的 orchestrator 结构。

代价：意图路由模型调用、chitchat 固定回复、ticket/human_handoff 占位节点进入生产链路；需要补生命周期与路由测试。

### 2. 澄清触发用确定性规则，不依赖模型

新增 `app/agents/clarify.py`：

- `SCENE_KEYWORDS`：过温、降额、压差、功率因数、热失控、告警、故障、液冷、并网、消防、PCS、BMS、EMS、电池簇。
- `PLAN_REQUEST_MARKERS`：方案、推荐、组合、制定、出一份、处置方案。
- `DOC_QUESTION_MARKERS`：步骤、参数、阈值、判定、标准、手册、文档、条目、是什么、多少。
- `needs_clarification(message, state)`：仅当没有 `clarify_answers`、消息命中 `PLAN_REQUEST_MARKERS`、未命中 `SCENE_KEYWORDS` 时返回 True；只命中文档问答特征、不命中方案请求时返回 False。

`route_node` 在 `result.intent == "recommendation_plan"` 且 `needs_clarification` 为 True 时 `goto="clarify"`，否则照旧 `goto=result.intent`。这样文档条目问答不会经过 clarify，方案请求也只有在缺场景信息时才问。

理由：模型提示词方案不可单测、每次结果可能不同；确定性词表可复现，且用户已确认不走 `intent_router` 提示词。

### 3. 澄清 payload 与状态

`clarify.py` 的 `QUESTIONS` 使用储能域：

- `scene`：现场更接近哪种情况？选项为设备过温/降额、电池簇压差、并网功率因数、告警/故障排查，允许文本。
- `goal`：最想先拿到什么？选项为原因定位、处置步骤、恢复/验收条件，允许文本。

`clarify_node` 调用 `interrupt({"kind": "clarify", "questions": QUESTIONS})`，把返回的 `{question_id: answer}` 写入 `{"clarify_answers": answers}`。`AgentState.clarify_answers: dict[str, str]` 使用普通字段（无 reducer），因为一次澄清只写一次。

`clarify_answers` 一旦写入，同一会话后续不再触发澄清；新话题重置不在本轮范围。

### 4. 计划中断支持编辑

`save_ops_plan` 的 payload 改为：

```python
{
    "kind": "plan",
    "plan": plan.model_dump(mode="json"),
    "confirm_info": "...",
    "action": ["approve", "edit", "reject"],
    "allow_edit": True,
}
```

恢复值处理顺序：

1. `if not isinstance(decision, dict)` → 返回格式错误，不落库。
2. `action == "edit"`：`OpsPlanCreate.model_validate(decision.get("plan"))`；校验失败返回校验失败提示。
3. 打开数据库会话，用 `DocumentService.get_document(doc_id)` 逐个检查 `items[].doc_id`；任一不存在返回“引用的文档不存在”，不落库。
4. `action == "approve"` 或校验通过的 `edit` → 保存方案。
5. 其他（含 `reject`）→ 返回取消提示与原因。

`edit` 视为“改完并批准”，不再二次确认。文档校验放在同一工具内，避免编辑绕过候选查询。

### 5. 中断 id 协议

- SSE：`yield ServerSentEvent(data={"id": item.id, "value": item.value}, event="interrupt")`，每个中断一条事件。
- `ChatRequest.decision` 保持 `dict[str, Any]`，语义改为 `{interrupt_id: value}`；`Command(resume=request.decision)` 原样传给 LangGraph。
- 历史：聚合 `snapshot.interrupts` 与所有 `snapshot.tasks[].interrupts`，按 `id` 去重、保持任务顺序，返回 `[{"id": item.id, "value": item.value}]`；没有中断时为 `None`。
- `ChatHistoryResponse.interrupt: list[dict[str, Any]] | None`。

不保留旧格式兼容：前端同版本改为解析 `[{id,value}]`，`decision` 同版本改为 id 映射。

### 6. 前端 `InterruptCard`

新增 `src/InterruptCard.tsx`，`AdvisorPage` 只维护 `pendingInterrupts: InterruptPayload[]`。

- `types.ts`：`InterruptPayload { id: string; value: InterruptValue }`；`InterruptValue` 为 `ClarifyInterruptValue | PlanInterruptValue | GenericInterruptValue`，以 `kind` 区分。
- 渲染位置：保留单一 Modal，标题“待确认事项”，内部按顺序渲染 N 张 `InterruptCard`；这样一个或并行多个都用同一套布局，截图也稳定。
- `ClarifyInterruptCard`：逐题渲染选项按钮/复选框与自由文本，提交 `{question_id: answer}`。
- `PlanInterruptCard`：展示方案项；点“编辑”切换为表单（可改计划名、场景、每项的 action / expected_effect），提交 `{action: "edit", plan: editedPlan}`；批准/拒绝分别提交 `{action: "approve"}` / `{action: "reject"}`。
- `GenericInterruptCard`：展示 `confirm_info` 与 JSON 摘要，提供确认/拒绝。
- 恢复：`streamChat(..., decision: {[interrupt.id]: value})`，只带被操作的中断 id；其余卡片保持。
- 收到新中断：按 id 合并；同一 id 覆盖值，不同 id 追加。历史加载时用同样规则恢复。

### 7. Playwright

- `frontend/package.json` 增加 `@playwright/test` devDependency 与 `e2e` 脚本；`playwright.config.ts` 指向 `./e2e`，用 Vite dev server 作为 `webServer`，默认 Chromium。
- 用例用 `page.route` 模拟 `/api/v1/auth/me`、`/auth/csrf`、`/chat-threads`、`/chat-threads/:id/messages` 与 `/chat` 的 SSE，不依赖真实后端与模型。
- 三个主场景：
  - clarify：历史/流返回一个 `kind=clarify` 中断，断言问题全部显示并截图。
  - edit：返回一个 `kind=plan` 中断，点编辑、改字段、提交，断言请求体为 `{[id]: {action:"edit", plan: ...}}` 并截图。
  - parallel：历史返回两个不同 id 的中断，断言两张卡片；只点其中一张，断言请求体只含该 id 并截图。
- 另加 decision 用例：断言单中断也发送 `{[id]: value}`，刷新后历史里的中断 id 仍可恢复。
- 截图路径：`reports/e2e/interrupt-clarify.png`、`interrupt-edit.png`、`interrupt-parallel.png`。

### 8. 测试策略

- `tests/test_clarify.py`：场景词/方案词/文档问答判定、clarify payload、clarify_answers 写入、route_node 的 clarify 分支与文档问答旁路。
- `tests/test_parallel_interrupt.py`：两个分支同时暂停，断言两个不同 id；`Command(resume={id: value})` 分别恢复；第二次执行后 `interrupts()` 为空。
- `tests/test_deep_agent.py`：更新 interrupt payload 断言（kind/allow_edit/action）与 SSE `{id,value}`；新增 edit 校验失败、doc_id 不存在、edit 成功。
- 历史聚合测试：构造带多个 task 的 fake snapshot，断言返回全部中断且去重。
- `tests/test_lazy_runtime.py`：改为 patch `main_module.init_orchestrator`，继续验证 lifespan 不初始化 RAG。
- Playwright 用例不进入 pytest；由 `npm run e2e` 单独运行。

## Risks / Trade-offs

- **主图切换改变生产行为**（意图路由模型调用、ticket/human 占位）→ 补路由与生命周期测试；先跑全量 pytest，再手工走一次问答与方案保存。
- **子图无 checkpointer 时中断传播不确定** → 先用并行测试图验证父图持久化；若失败，改为让 `init_advisor(checkpointer)` 接收父图 checkpointer 并验证同一 thread 可恢复。
- **澄清启发式误判**：方案词与场景词覆盖不全，可能少问或误问 → 词表集中、单测覆盖；文档问答旁路优先，宁可少问不打断查文档。
- **`clarify_answers` 会话级粘滞**：同一会话换话题后不再澄清 → 本轮接受并在局限中写明，后续按话题重置再设计。
- **并行只在测试图**：生产主图顺序执行，真实对话不会出现两个同时暂停 → 前端与协议按并行设计，Playwright 用模拟中断覆盖。
- **协议破坏性变更**：旧前端或外部调用方发送裸 decision 会失败 → 前后端同版本发布，不提供兼容层。
- **文档校验 N 次查询**：方案项有限，可接受；如同一事务内校验，失败整体回滚。
- **Playwright 依赖与浏览器下载**：新增 devDependency 和 lockfile 变化；用 route mock 避免后端/模型依赖，但首次运行需安装 Chromium。

## Migration Plan

1. 先落后端协议与 clarify/edit，再改前端；前后端同一次提交发布。
2. 部署无数据库迁移；已有会话中的旧格式中断在升级后不再显示，用户重新发起即可。
3. 回滚：`main.py` 恢复 `init_advisor(checkpointer)`，前端恢复旧解析；无数据回滚需求。
