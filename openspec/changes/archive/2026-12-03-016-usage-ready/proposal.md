# Proposal

## Why

当前聊天流结束前没有 token 用量信息，调用方无法做成本核算；聊天接口没有租户级限流，单个用户可无限发起模型调用；`/health` 只证明进程存活，Postgres 或 Milvus 故障时仍返回 200，无法用于就绪探针。

## What Changes

- `app/modules/chat/service.py`：在 `done` 之前新增 `usage` SSE 事件，包含 `prompt_tokens`、`completion_tokens`、`total_tokens` 三个 token 字段；优先使用模型返回的 `usage_metadata`，拿不到时按字符数估算并标记 `estimated=true`。
- 新增 `app/core/ratelimit.py`：内存滑动窗口限流器（60 秒窗口），按用户（租户）计数；`role=pro|admin` 为 pro（60 次/窗口），其余为 free（10 次/窗口）。
- `app/main.py`：
  - 给聊天路由追加限流依赖；超限抛 429，并通过统一错误信封返回，同时带 `Retry-After` 头；
  - 新增 `GET /ready`：检查 Postgres 与 Milvus（集合存在），全部正常返回 200，任一失败返回 503；
  - `GET /health` 保持只查进程，不依赖外部服务。
- 新增测试：usage 事件字段与 `estimated`、限流窗口/429/Retry-After、`/ready` 200/503、`/health` 不受外部依赖影响。
- 不改检索逻辑、聊天事件语义（usage 为新增事件）、前端、数据库表或接口路径。

## Capabilities

### New Capabilities

- `usage-readiness`: 聊天 token 用量事件、租户级内存限流、Postgres/Milvus 就绪检查。

### Modified Capabilities

无。现有 `error-envelope` 的 429 映射与 SSE 错误行为不变；`usage` 是新增事件。

## Impact

- 代码：`app/modules/chat/service.py`、`app/core/ratelimit.py`（新增）、`app/main.py`、`tests/`。
- 运行时：限流状态在进程内存中，按进程生效；多 worker 部署下每个 worker 独立计数。
- 就绪检查：`/ready` 会访问 Postgres 与 Milvus；`/health` 仍只反映进程。
- 验收：usage 事件有 3 个 token 字段；超限返回 429；Milvus 不可达时 `/ready` 503、`/health` 200；现有测试全绿。

## 验收口径

- `usage` 事件出现在 `done` 之前，包含 `prompt_tokens`、`completion_tokens`、`total_tokens`；无真实用量时 `estimated=true`。
- free 用户第 11 次、pro 用户第 61 次聊天请求返回 429，响应带 `Retry-After`。
- 用不可达 `MILVUS_HOST/MILVUS_PORT` 启动后端：`/ready` 返回 503，`/health` 返回 200。
- `pytest` 全部通过。

## 假设

- 仓库没有 tenant/plan 字段；按已确认口径用 `User.role` 判定：`pro`/`admin` 为 pro，其余为 free。
- 限流窗口为 60 秒滑动窗口；`Retry-After` 取最旧请求过期时间的向上取整秒数。
- usage 字段采用 OpenAI 命名：`prompt_tokens` / `completion_tokens` / `total_tokens`；拿不到时以字符数估算。
- `/ready` 的 Milvus 检查包含集合 `wattsentry_docs` 是否存在；集合缺失视为未就绪。
