# Design

## Context

- `chat/service.py` 的 `stream_chat` 在成功路径最后直接发 `done`，没有任何 token 用量；模型 v3 事件的 `AIMessage` 可能带 `usage_metadata`，当前未读取。
- 没有 tenant/plan 字段，只有 `User.role`（默认 `user`）。已确认用 `role=pro|admin` 判定 pro，其余 free；限流窗口为 60 秒滑动窗口。
- 聊天路由 `app/modules/chat/router.py` 不在本次可改文件内；`app/main.py` 可以通过 `include_router(..., dependencies=[...])` 给聊天路由追加依赖，从而在 SSE 响应开始前返回真正的 429。
- `app/main.py` 现有 `/health` 只返回 `{"status":"ok"}`；需要新增 `/ready` 检查 Postgres 与 Milvus。
- `pymilvus.MilvusClient(uri=...)` 支持 `has_collection` / `list_collections` / `close`，可不加载 embedding 模型地检查 Milvus。
- `error-envelope` 的 `http_exception_handler` 已保留 `exc.headers`，因此 429 的 `Retry-After` 能随统一信封返回。

## Goals / Non-Goals

**Goals:**

- 每次正常聊天在 `done` 前给出 3 个 token 字段与估算标记。
- 按用户角色执行 60 秒滑动窗口限流，超限 429 + `Retry-After`。
- `/ready` 区分 Postgres/Milvus 故障，`/health` 保持进程级。

**Non-Goals:**

- 不改检索逻辑、聊天现有事件语义、前端或数据库表。
- 不引入 Redis/分布式限流；限流状态只在进程内。
- 不新增 plan 字段或迁移用户表。

## Decisions

### 1. usage 事件

在 `stream_chat` 内维护：

- `usage_prompt`、`usage_completion`、`usage_total`、`usage_found`：
  - 遍历 v3 `messages` 事件中的 `AIMessage`，读取 `usage_metadata`；
  - 将 `input_tokens` / `output_tokens` / `total_tokens` 累加（一次回答可能有多轮模型调用）；
  - 有任意正 token 数时 `usage_found=True`。
- `streamed_chars`：累计 delta 文本长度；`full_chars`：完整 `AIMessage.content` 的文本长度（兼容字符串与 block 列表）。
- 结束时：
  - 若 `usage_found` 且总数 > 0：使用真实值，`estimated=False`；`total_tokens` 缺失时用 `prompt+completion` 补齐。
  - 否则：`prompt_tokens = max(1, len(request.message or ""))`（resume 时用 decision JSON 长度），`completion_tokens = max(streamed_chars, full_chars)`，`total = prompt+completion`，`estimated=True`。
- 在成功路径的最终 `done` 之前 `yield ServerSentEvent(data=usage, event="usage")`：

```json
{
  "prompt_tokens": 123,
  "completion_tokens": 45,
  "total_tokens": 168,
  "estimated": false
}
```

错误路径直接 `return`，不发送 usage/done。`usage` 是新增事件，旧客户端忽略未知事件即可。

### 2. 内存滑动窗口限流

`app/core/ratelimit.py`：

```python
PLAN_LIMITS = {"free": 10, "pro": 60}

def plan_for_role(role: str | None) -> str:
    return "pro" if role in {"pro", "admin"} else "free"

class InMemoryRateLimiter:
    def __init__(self, window_seconds: float = 60.0): ...
    def allow(self, key: str, limit: int) -> tuple[bool, int]: ...
    def reset(self) -> None: ...

rate_limiter = InMemoryRateLimiter()

def reset_rate_limiter() -> None: ...
```

- 每个 key 保存 `deque[float]` 的 `time.monotonic()` 时间戳；`threading.Lock` 保护。
- 清理窗口外的时间戳；若窗口内数量 >= limit，返回 `(False, retry_after)`，其中 `retry_after = ceil(oldest + window - now)`，至少 1 秒。
- 允许时追加时间戳并返回 `(True, 0)`。
- 限流状态在进程内存中；多 worker 各自独立计数。

### 3. 聊天路由限流依赖

在 `main.py`：

```python
async def enforce_chat_rate_limit(
    user: User = Depends(get_current_user),
) -> None:
    plan = plan_for_role(user.role)
    allowed, retry_after = rate_limiter.allow(
        f"user:{user.id}", PLAN_LIMITS[plan]
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="请求过于频繁，请稍后再试",
            headers={"Retry-After": str(retry_after)},
        )
```

注册：

```python
app.include_router(
    chat_router,
    dependencies=[Depends(enforce_chat_rate_limit)],
)
```

- 依赖在路由处理与 SSE 响应开始前执行，因此超限是真正的 429，而不是流内 error 事件。
- `get_current_user` 与路由内的认证依赖会被 FastAPI 缓存，同一请求不会重复查库。
- 现有 `http_exception_handler` 将 429 映射为 `code=RATE_LIMITED`，并保留 `Retry-After`。
- 其他路由（`/health`、`/ready`、认证）不挂该依赖，不消耗聊天额度。

### 4. `/ready`

在 `main.py` 新增：

```python
def _check_milvus() -> bool:
    from pymilvus import MilvusClient
    client = MilvusClient(uri=settings.rag.milvus_url, timeout=5)
    try:
        return client.has_collection(settings.rag.collection)
    finally:
        client.close()

@app.get("/ready")
async def ready_check() -> JSONResponse:
    postgres_ok = False
    milvus_ok = False
    try:
        await asyncio.wait_for(check_database(), timeout=5)
        postgres_ok = True
    except Exception:
        logger.warning("就绪检查 Postgres 失败", exc_info=True)
    try:
        milvus_ok = await asyncio.to_thread(_check_milvus)
    except Exception:
        logger.warning("就绪检查 Milvus 失败", exc_info=True)
    ready = postgres_ok and milvus_ok
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "postgres": postgres_ok,
            "milvus": milvus_ok,
        },
    )
```

- `check_database` 在函数内从 `app.infra.database` 导入，测试可 monkeypatch 模块函数。
- Milvus 检查用 `MilvusClient`，不调用 `get_rag()`，避免加载 embedding 模型。
- 集合不存在也视为未就绪。
- `/health` 保持原样，不访问外部依赖。

### 5. 测试

- `tests/test_usage_ready.py`：
  - Fake agent 流返回带 `usage_metadata` 的 `AIMessage`，断言 `usage` 事件在 `done` 前且三字段正确、`estimated=False`；
  - 无 `usage_metadata` 时断言三字段存在且 `estimated=True`；
  - `InMemoryRateLimiter` 的窗口清理、超限与 `Retry-After`；
  - `plan_for_role` 的 free/pro 映射；
  - 用最小 FastAPI 应用 + `enforce_chat_rate_limit` + `dependency_overrides` 发送 11 次请求，断言第 11 次 429、`Retry-After` 与 `code=RATE_LIMITED`；
  - `TestClient(app.main)` 的 `/ready`：mock Postgres/Milvus 正常 → 200；Milvus 失败 → 503；Postgres 失败 → 503；`/health` 在上述失败下仍 200。
- 现有 `test_error_envelope`、`test_resilience` 等用例继续通过；fake agent 需要 `aget_state`/`aupdate_state`（`stream_chat` 会调用孤立工具清理）。

## Risks / Trade-offs

- [限流状态只在进程内] → 多 worker 时每个 worker 独立计数；当前单进程部署可接受，后续可换 Redis。
- [token 估算不精确] → 明确标记 `estimated=true`；真实用量优先。
- [多轮模型调用累加 usage 可能重复计数] → 以各轮模型返回的 per-call usage 为准；若供应商返回累计值，需要后续调整。
- [`/ready` 每次访问都连 Milvus] → 探针频率通常较低；使用 5 秒超时与线程执行，避免阻塞事件循环。
- [角色映射不是正式 plan] → 已确认用 `role=pro|admin`；未来新增 plan 字段时可替换 `plan_for_role`。
- [限流依赖放在 main 的 include_router 上] → 不改聊天路由文件；测试与真实路由共享同一依赖。

## Migration Plan

- 无数据库或索引迁移。
- 现有客户端忽略新增 `usage` 事件即可；`/health` 行为不变。
- 回滚：移除 usage 事件、限流依赖与 `/ready`，删除 `ratelimit.py` 与新增测试即可。
