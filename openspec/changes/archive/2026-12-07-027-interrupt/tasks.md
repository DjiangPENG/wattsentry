# Tasks

## 1. 主图切换与澄清

- [x] 1.1 在 `app/agents/schemas.py` 的 `AgentState` 增加 `clarify_answers: dict[str, str]`；验证：构造状态并返回该字段后仍能读取，单测断言节点返回的 key 不被丢弃。
- [x] 1.2 新增 `app/agents/clarify.py`：定义储能域 `QUESTIONS`、`SCENE_KEYWORDS`、`PLAN_REQUEST_MARKERS`、`DOC_QUESTION_MARKERS`、`needs_clarification` 与 `clarify_node`；验证：单测覆盖“方案请求缺场景→True”“已有 clarify_answers→False”“文档条目问答→False”“含场景词→False”。
- [x] 1.3 在 `app/agents/orchestrator.py` 注册 clarify 节点、接线 `clarify → recommendation_plan`，并让 `route_node` 在推荐方案且 `needs_clarification` 为真时 `goto="clarify"`；验证：用 fake router 单测 route_node 的 clarify 与普通推荐方案两条分支。
- [x] 1.4 把 `app/main.py` 的 lifespan 从 `init_advisor(checkpointer)` 切换到 `await init_orchestrator(checkpointer)`；验证：更新 `tests/test_lazy_runtime.py` 改 patch `init_orchestrator`，断言 lifespan 不初始化 RAG 且 `app.state.agent` 来自 orchestrator。
- [x] 1.5 在 `app/agents/clarify.py` 保持 `clarify_node` 返回 `{"clarify_answers": answers}`；验证：单测断言 interrupt payload 含 `kind=clarify` 与两个问题、恢复后状态写入对应 id。

## 2. 计划编辑

- [x] 2.1 修改 `app/agents/tools.py` 的 `save_ops_plan` interrupt payload：增加 `kind="plan"`、`allow_edit=True`、`action=["approve","edit","reject"]`；验证：单测断言 payload 三个字段齐全，且不启用 `interrupt_on` 的既有测试仍通过。
- [x] 2.2 实现 `edit` 分支：保留 `isinstance(decision, dict)` 类型保护，用 `OpsPlanCreate.model_validate` 校验形状，再用 `DocumentService.get_document` 校验每个 `doc_id` 存在；验证：单测覆盖“edit 成功落库”“形状非法不落库”“doc_id 不存在不落库”“非 dict 恢复值不抛异常”。
- [x] 2.3 保持 approve/reject 行为与现有工具返回文案兼容；验证：现有 `test_save_ops_plan_interrupt_approve/reject` 更新后仍通过。

## 3. 中断 id 与并行协议

- [x] 3.1 修改 `app/modules/chat/service.py`：SSE 每个中断发 `{"id": item.id, "value": item.value}`；验证：更新 `test_chat_forwards_interrupt_and_resume_decision`，断言事件 data 是 id 映射对象且 `agent.input.resume` 等于 id 映射。
- [x] 3.2 修改 `app/modules/chat_thread/service.py`：聚合 `snapshot.interrupts` 与所有 `snapshot.tasks[].interrupts`，按 id 去重后返回 `[{id,value}]`；修改 `chat_thread/schemas.py` 的 `interrupt` 为 `list[dict[str, Any]] | None`；验证：单测构造多个 task 的 fake snapshot，断言两个中断都返回且无重复。
- [x] 3.3 更新 `app/modules/chat/schemas.py` 中 `decision` 的语义说明为 `{interrupt_id: value}`，并保持请求校验兼容；验证：`ChatRequest` 同时接受 message 与 id 映射 decision，缺少两者时仍报错。
- [x] 3.4 新增 `tests/test_parallel_interrupt.py`：按给定测试图创建两个分支同时暂停，`await stream.interrupts()` 得到两个不同 id，`Command(resume={id: value})` 分别恢复，第二次执行后无中断；验证：该测试单独运行通过。

## 4. 前端通用中断卡片

- [x] 4.1 在 `frontend/src/types.ts` 增加 `InterruptPayload { id, value }`、clarify/plan/generic 的 `InterruptValue` 联合类型，并把 `ChatHistory.interrupt` 改为 `InterruptPayload[] | null`；验证：`npm run build` 的 tsc 通过。
- [x] 4.2 修改 `frontend/src/api.ts`：`onInterrupt` 接收 `InterruptPayload`，解析 `{id,value}`；`decision` 保持 `Record<string, unknown>`，由调用方构造 id 映射；验证：build 通过，Playwright decision 用例断言请求体键为中断 id。
- [x] 4.3 新增 `frontend/src/InterruptCard.tsx`：按 `value.kind` 渲染澄清问题列表、计划表单（含编辑）与通用确认卡；验证：组件在 build 中通过类型检查，Playwright 三个场景分别命中对应卡片。
- [x] 4.4 修改 `frontend/src/AdvisorPage.tsx`：用 `pendingInterrupts` 替换单个 `pendingPlan`，历史与 SSE 按 id 合并，Modal 内渲染多张 `InterruptCard`，恢复时发送 `{[id]: value}`；验证：刷新历史后卡片恢复，提交一个中断不携带其他 id。
- [x] 4.5 删除 AdvisorPage 内联的旧方案弹窗与 `parseInterrupt`（能力已迁到 InterruptCard），确认没有遗留旧协议分支；验证：`rg "PlanInterrupt|parseInterrupt|pendingPlan" frontend/src` 无结果。

## 5. Playwright 三张卡片

- [x] 5.1 在 `frontend/package.json` 增加 `@playwright/test` devDependency 与 `e2e` 脚本，新增 `frontend/playwright.config.ts`（Chromium、Vite dev server）；验证：`npm install` 后 `npx playwright install chromium` 成功，`npm run e2e -- --list` 能列出用例。
- [x] 5.2 新增 `frontend/e2e/interrupt.spec.ts`：用 route mock 模拟登录、历史与 SSE，覆盖澄清、计划编辑后批准、并行两张卡片；验证：`npm run e2e` 全部通过。
- [x] 5.3 在三个场景稳定后分别截图到 `reports/e2e/interrupt-clarify.png`、`interrupt-edit.png`、`interrupt-parallel.png`；验证：三张 PNG 存在且非空，画面分别显示澄清问题、编辑表单、两张卡片。
- [x] 5.4 增加 decision 用例：断言单中断也发送 `{[interrupt_id]: value}`，并模拟刷新后历史返回同一 id；验证：Playwright 通过，请求体断言失败时用例失败。

## 6. 集成验收

- [x] 6.1 运行 `agent-service/.venv/bin/python -X utf8 -m pytest -q`；验证：全部通过（原有用例同步更新后无回归）。
- [x] 6.2 运行 `cd frontend && npm run build && npm run lint`；验证：tsc 与 Vite 构建通过；仓库无 ESLint 配置，用户确认本轮跳过 lint。
- [x] 6.3 手工冒烟：启动后端与前端，发“帮我出一份运维方案”触发澄清，回答后生成方案；编辑后批准；确认刷新页面中断 id 仍在；验证：用户确认留待其重启后端后人工验证，本轮不中断现有 8300 服务。
- [x] 6.4 检查改动范围：`git diff --name-only` 不含 `app/rag/`、`agent-service/eval/`、`deploy/`；验证：命令输出为空或仅包含本变更声明文件。
