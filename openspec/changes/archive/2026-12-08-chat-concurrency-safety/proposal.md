# Proposal

## Why

当前聊天流在整个 SSE 生命周期内持有同一个 `AsyncSession`，一次对话动辄数十秒，业务连接池（10 + 10 overflow）只需约 20 个并发会话就会被占满，随后登录、会话列表等短请求也会排队超时。同时，同一 `thread_id` 没有服务端互斥：多标签页、重复点击或客户端重试会让两个请求并发写同一份 checkpoint，导致消息丢失、`_drop_orphan_tool_calls` 误删另一请求的在途工具调用，确认中断重复提交还会重复保存方案。

## What Changes

- 聊天请求在完成会话归属校验后立即结束数据库事务、释放连接；SSE 流式阶段不再持有业务连接。
- 同一 `thread_id` 的聊天请求在服务端串行化：已有进行中的请求时，新请求 MUST 被拒绝（返回 409），而不是并发执行。
- 中断恢复与方案保存增加幂等保护：同一个 interrupt 的重复恢复 MUST NOT 重复执行；同一确认动作 MUST NOT 落库两份方案。
- 补充覆盖并发场景的自动化测试，确保连接释放、会话互斥与幂等行为可回归验证。

**Out of scope**：RAG/embedding 预热与并发上限、DeepAgents 文件系统隔离、多进程/多实例部署、限流迁移到 Redis。这些作为后续改动单独评估。

## Capabilities

### New Capabilities

- `chat-concurrency`: 定义聊天流式请求的连接生命周期、同一会话的并发互斥，以及中断恢复与方案保存的幂等行为。

### Modified Capabilities

（无）

## Impact

- `agent-service/app/modules/chat/router.py`、`service.py`：会话校验后的连接释放、互斥检查与 409 响应。
- `agent-service/app/infra/database.py`：为聊天场景提供“查询后立即归还连接”的方式，同时保持其他接口的 session 语义不变。
- `agent-service/app/agents/tools.py`、`agent-service/app/modules/ops_plan/`：方案保存幂等。
- `agent-service/tests/`：新增并发与幂等测试。
- 前端 `frontend/src/api.ts`、`AdvisorPage.tsx`：识别 409 并提示“该会话正在生成回复”，避免自动重试。
