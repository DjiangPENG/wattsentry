# Tasks

## 1. 会话锁与错误类型

- [x] 1.1 新增 `agent-service/app/modules/chat/thread_lock.py`，实现进程内 `ThreadLockRegistry`（`try_enter` / `exit`，无 `await`）；用单测验证同一 id 第二次 `try_enter` 返回 False、`exit` 后可再次进入
- [x] 1.2 在 `agent-service/app/modules/chat/exceptions.py` 新增 `ChatBusyError`（409/`CHAT_BUSY`）与 `InterruptConsumedError`（409/`INTERRUPT_CONSUMED`），复用现有 `ApplicationError` 基类；用单测验证两者的 `status_code` 与 `code`

## 2. 预检与连接释放

- [x] 2.1 在 `ChatService` 增加 `preflight`：校验会话归属、读取一次快照、调用 `session.commit()` 释放连接；用单测验证 commit 被调用且 `stream_chat` 不再执行 `find_owned`
- [x] 2.2 把 `agent-service/app/modules/chat/router.py` 的 `get_chat_context` 改为 yield 依赖：预检后 `try_enter(thread_id)`，冲突抛 `ChatBusyError`，`finally` 释放；用测试验证 409、不同会话互不影响、异常后锁可重新获取
- [x] 2.3 删除 `stream_chat` 中重复的会话归属查询，改为消费预检结果；用现有聊天测试验证正常流、404 归属校验与错误信封不变

## 3. 中断幂等与孤儿清理

- [x] 3.1 预检收集快照与各任务的 pending interrupt id；`decision` 含非 pending id 时抛 `InterruptConsumedError`；用单测覆盖重复确认、并行中断只恢复指定 id
- [x] 3.2 对 `kind="plan"` 的恢复值注入 `_interrupt_id` 后再交给 `Command(resume=...)`；用单测验证 clarify 中断的恢复值不被注入、`clarify_answers` 不含额外字段
- [x] 3.3 修改 `_drop_orphan_tool_calls`：快照存在 pending interrupt 时直接返回；用单测验证待恢复的 plan tool_call 不会被删除

## 4. 方案保存幂等

- [x] 4.1 为 `OpsPlan` 模型与 `deploy/wattsentry/postgres/init/01-init-schema.sql` 增加可空 `idempotency_key VARCHAR(80)` 与部分唯一索引；在临时库执行迁移 SQL，验证重复键插入被拒绝
- [x] 4.2 扩展 `OpsPlanService.create_plan` 接收幂等键：先查后插，唯一约束冲突时回滚重查；用单测验证重复调用只返回同一 `plan_id`、无键时行为不变
- [x] 4.3 在 `save_ops_plan` 中读取 `decision["_interrupt_id"]` 并构造 `"{thread_id}:{interrupt_id}"` 幂等键；用单测验证 approve、edit、reject 三条路径中只有落库路径带键

## 5. 前端处理

- [x] 5.1 在 `frontend/src/api.ts` 保留 `ApiError.code`，在 `AdvisorPage.tsx` 的 `handleError` 中区分 `CHAT_BUSY` 与 `INTERRUPT_CONSUMED`：前者提示稍后重试并保留输入，后者移除对应待确认卡片；用 `npm run build` 验证类型与构建通过
- [x] 5.2 手动验证：两个标签页同时确认同一方案，仅一个成功、另一个收到 409 并移除卡片；同一会话发起第二个请求时出现会话忙提示

## 6. 集成验证

- [x] 6.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`，确认全量测试通过
- [x] 6.2 用并发脚本对同一 `thread_id` 同时发起两个聊天请求，确认一个返回 SSE、另一个返回 409 `CHAT_BUSY`，并检查 `ops_plans` 只新增一条记录

## Workflow follow-up

- 现有数据库执行 `design.md` 中的 `ALTER TABLE`/唯一索引迁移后再上线。
- 全部任务完成后运行 `/opsx:archive` 归档本变更。
