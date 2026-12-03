# Tasks

## 1. 聊天 usage 事件

- [x] 1.1 在 `agent-service/app/modules/chat/service.py` 捕获 `AIMessage.usage_metadata` 的 `input_tokens`/`output_tokens`/`total_tokens`，累计多轮模型调用；同时统计 delta 与完整消息的文本字符数。验证：新增 `tests/test_usage_ready.py`，Fake 流返回带 `usage_metadata` 的 `AIMessage`，断言 `usage` 事件三字段正确且出现在 `done` 之前
- [x] 1.2 无真实用量时按字符数估算 `prompt_tokens`/`completion_tokens`/`total_tokens` 并标记 `estimated=true`；成功后、`done` 前发送 `usage` 事件。验证：测试断言缺失用量时三字段存在且 `estimated=True`
- [x] 1.3 错误路径不发送 `usage`/`done`。验证：现有错误信封/韧性测试通过，新增测试断言超时或工具错误时没有 `usage` 事件

## 2. 租户级限流

- [x] 2.1 新增 `agent-service/app/core/ratelimit.py`：`InMemoryRateLimiter`（60 秒滑动窗口、线程锁、`allow` 返回 `(allowed, retry_after)`）、`PLAN_LIMITS`、`plan_for_role`、全局 `rate_limiter` 与 `reset_rate_limiter()`。验证：新增测试覆盖 free 10、pro 60、窗口过期、`Retry-After` 与 `role=pro/admin` 映射
- [x] 2.2 在 `agent-service/app/main.py` 增加 `enforce_chat_rate_limit` 依赖，并通过 `app.include_router(chat_router, dependencies=[...])` 只挂到聊天路由；超限抛 429 + `Retry-After`，沿用统一错误信封。验证：最小 FastAPI 应用测试第 11 次请求返回 429、带 `Retry-After` 且 `code=RATE_LIMITED`；`/health`、`/ready` 不消耗额度

## 3. 就绪检查

- [x] 3.1 在 `agent-service/app/main.py` 新增 `_check_milvus`（`MilvusClient(uri=settings.rag.milvus_url).has_collection(settings.rag.collection)`）与 `GET /ready`：Postgres 用 `check_database()` + 5 秒超时，Milvus 用 `asyncio.to_thread`；两者正常 200，任一失败 503，响应标记 `postgres`/`milvus`。验证：新增 `tests/test_usage_ready.py`，mock 正常 → 200、Milvus 失败 → 503、Postgres 失败 → 503
- [x] 3.2 确认 `/health` 仍只返回进程状态，不访问 Postgres/Milvus。验证：上述 mock 失败场景下 `/health` 仍为 200

## 4. 集成验收

- [x] 4.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：现有 174 个用例加新增用例全部通过
- [x] 4.2 在独立端口启动后端并模拟 Milvus 不可达：`MILVUS_HOST=127.0.0.1 MILVUS_PORT=1 .venv/bin/python -X utf8 -m uvicorn app.main:app --host 127.0.0.1 --port 8321 --lifespan on`；验证 `/ready` 返回 503、`/health` 返回 200，随后停止该进程
- [x] 4.3 运行 `openspec validate 016-usage-ready --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 限流状态为进程内；若改为多 worker 部署，需要改用共享存储（如 Redis）。
- 若未来用户表新增 `plan` 字段，替换 `plan_for_role` 即可。
