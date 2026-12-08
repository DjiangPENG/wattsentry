# Design

## Context

当前聊天请求把 `get_session` 的 `AsyncSession` 注入整个 SSE 生命周期，`ensure_thread_owned` 和 `stream_chat` 的两次 SELECT 会开启事务，连接直到流结束才随依赖栈关闭而归还。同一 `thread_id` 也没有服务端互斥；`_drop_orphan_tool_calls` 在恢复中断前仍会执行，可能把等待恢复的 tool_call 当作孤儿删除。现有部署是单进程 uvicorn，进程内互斥即可覆盖当前规模；多实例方案见 Non-Goals。

## Goals / Non-Goals

**Goals:**

- 会话校验与中断预检全部在流开始前完成，随后立即归还业务连接。
- 同一会话的聊天请求串行执行，冲突时稳定返回 409。
- 中断确认最多消费一次，方案保存具备可重试的幂等语义。
- 覆盖正常结束、流内异常、客户端断开三种锁释放路径。

**Non-Goals:**

- 多进程/多实例下的分布式互斥（后续用 PostgreSQL advisory lock 或 Redis）。
- RAG 预热、embedding 并发上限、DeepAgents 文件系统隔离。
- 前端流式渲染与多标签页状态同步的改造。

## Decisions

### 1. 用 yield 依赖完成“预检 + 加锁 + 释放”

新增聊天预检依赖（扩展现有 `get_chat_context`）：

1. 校验会话归属（沿用 `find_owned`）。
2. 读取一次 checkpoint 快照，校验 `decision` 中的中断 id 都属于当前 pending 集合。
3. 调用 `session.commit()` 结束只读事务、归还连接。
4. 尝试获取会话锁；失败抛 409。
5. `yield` 给端点，`finally` 中释放锁。

FastAPI 在流式响应完成后才退出 yield 依赖栈，因此锁的持有区间与 SSE 生命周期一致，正常结束、异常和客户端断开都会走 `finally`。

替代方案：在 `stream_chat` 内部加锁并在生成器 `finally` 释放。问题是 409 只能在响应体开始迭代后抛出，SSE 头部可能已经发出，无法返回正常 HTTP 错误，因此放弃。

### 2. 连接释放采用“校验后 commit”，而不是新开短会话

`preflight` 在同一个请求 session 上完成查询后立即 `commit()`。SQLAlchemy 会结束 autobegin 事务并把连接放回池中，`stream_chat` 不再做任何请求级查询。这样改动集中在 service 层，不需要给聊天路由换一套 session 依赖。

`stream_chat` 中原有的第二次 `find_owned` 删除：归属已由预检保证；会话在预检后被删除的竞态由 404 的既有语义覆盖（下一个请求会失败），不影响本次已开始的流。

### 3. 会话互斥使用进程内注册表

新增 `ThreadLockRegistry`：一个受事件循环保护的 `set[UUID]`，`try_enter` / `exit` 都是无 `await` 的同步操作，在单事件循环内天然原子。

- 选择进程内实现：当前只有一个 uvicorn worker，引入 Redis/数据库锁会增加部署依赖。
- 选择“拒绝”而非“排队”：排队会让用户在输入框里等待不可预期的几十秒，且无法取消；409 让前端明确提示。
- 后续多实例：把注册表替换为 `pg_try_advisory_lock(hashtext(thread_id))`，接口保持不变。

### 4. 中断幂等通过 pending 集合校验 + id 注入

预检时读取 `agen_state`，收集快照与各任务的 pending interrupt id：

- 请求的 `decision` 中任一 id 不在 pending 集合 → 409 `INTERRUPT_CONSUMED`，不启动图。
- 对 `kind="plan"` 的中断，在传给 `Command(resume=...)` 的值中注入 `_interrupt_id`，工具内据此构造幂等键。`clarify` 等其他中断不注入，避免污染 `clarify_answers`。

替代方案：用方案内容 hash 做幂等键。无法区分“用户确实想保存两份相同内容的方案”，会误去重，因此放弃。

### 5. 方案保存幂等键落在 `ops_plans`

`ops_plans` 新增可空唯一列 `idempotency_key VARCHAR(80)`，值为 `"{thread_id}:{interrupt_id}"`。

`OpsPlanService.create_plan` 流程：

1. 有键时先按 `idempotency_key` 查询，命中直接返回已有方案。
2. 未命中则插入；并发插入触发唯一约束冲突时回滚并重新查询返回。
3. 无键时保持现有行为。

会话锁已经阻止同会话并发，唯一约束是第二道保险，也覆盖多实例后的场景。

### 6. 恢复前跳过孤儿清理

`_drop_orphan_tool_calls` 只在当前快照没有 pending interrupt 时执行。存在中断时，AI 消息的 tool_call 本来就还没有 ToolMessage，不能按“客户端断开留下的孤儿”处理。

### 7. 409 使用统一错误信封

新增两个 `ApplicationError` 子类：

- `CHAT_BUSY`（409，消息“该会话正在生成回复，请稍后再试”）
- `INTERRUPT_CONSUMED`（409，消息“该确认已处理”）

前端 `ApiError` 已携带 `status` 与 `code`，在 `handleError` 中分支处理；不改变现有 401 跳登录逻辑。

## Risks / Trade-offs

- [进程内锁在重启后丢失] → 单进程部署下锁随请求生命周期释放，重启时所有流已中断，不会留下悬挂锁；多实例前必须替换为分布式锁。
- [preflight 增加一次 checkpoint 读取] → 每次聊天多一次短查询，但换来中断幂等和更早的错误返回；该查询在流开始前完成，不占用长连接。
- [会话在预检后被删除] → 流仍会基于已读快照执行；属于低概率竞态，下一个请求返回 404，暂不引入额外事务。
- [幂等键依赖中断 id 注入] → 注入只对 plan 类型中断生效，需用测试覆盖 clarify 回复不被污染。
- [现有数据库需要手动迁移] → 初始化脚本只在建卷时执行，部署时必须显式执行 ALTER，否则插入会因缺列失败。

## Migration Plan

1. 更新 `deploy/wattsentry/postgres/init/01-init-schema.sql`，供新环境建表使用。
2. 现有环境执行：

```sql
ALTER TABLE ops_plans ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(80);
CREATE UNIQUE INDEX IF NOT EXISTS uk_ops_plans_idempotency_key
    ON ops_plans (idempotency_key)
    WHERE idempotency_key IS NOT NULL;
```

3. 回滚：先发布不带幂等写入的后端，再删除索引与列；已创建方案不受影响。

## Open Questions

（无）
