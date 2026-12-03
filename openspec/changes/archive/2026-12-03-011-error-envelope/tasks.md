# Tasks

## 1. 请求上下文与信封基础

- [x] 1.1 新增 `agent-service/app/core/request_context.py`：实现 `RequestContextMiddleware`（合法 `X-Request-Id` 透传、非法/缺失时生成 `uuid4().hex`、写入 `scope["state"]` 与 structlog contextvars、包装 `send` 补响应头、捕获未开始响应的未处理异常并返回 500 信封、`finally` 清理 contextvars）与 `current_request_id()`。验证：新增 `tests/test_error_envelope.py`，用最小 `FastAPI` + `TestClient` 断言成功响应头带 `X-Request-Id`、传入合法 id 被透传、非法 id 被替换
- [x] 1.2 扩展 `agent-service/app/core/exceptions.py`：新增 `error_envelope()`、`HTTP_STATUS_CODES`、`HTTP_STATUS_MESSAGES`，并给 `ApplicationError` 增加可选 `details` 属性。验证：单元测试断言空 `details` 不出现、状态码映射命中常见码且未知码回退 `HTTP_<status>`
- [x] 1.3 在 `request_context.py` 定义 `INTERNAL_ERROR_CODE` / `INTERNAL_ERROR_MESSAGE` 并让 500 兜底使用；确认 `exceptions.py` 单向依赖 `request_context`，无循环导入。验证：`cd agent-service && .venv/bin/python -X utf8 -c "import app.core.exceptions, app.core.request_context"`

## 2. HTTP 异常处理器

- [x] 2.1 在 `agent-service/app/main.py` 注册 `RequestValidationError`（422 + `VALIDATION_ERROR` + `details=jsonable_encoder(exc.errors())`）、`StarletteHTTPException`（保留状态码与 `exc.headers`，字符串 `detail` 作为 `message`，非字符串放入 `details`）、`ApplicationError` 与 `ChatThreadNotFoundError`（统一信封），并 `app.add_middleware(RequestContextMiddleware)`。验证：`tests/test_error_envelope.py` 中断言 422、404（含未匹配路由）、非字符串 detail 均符合信封且带响应头
- [x] 2.2 未捕获异常路径：用测试路由抛出 `RuntimeError`，断言 500 响应为 `INTERNAL_ERROR` 通用提示、正文不含堆栈/异常文本，且响应头保留 `X-Request-Id`。验证：`tests/test_error_envelope.py` 对应用例通过
- [x] 2.3 日志关联：未捕获异常在服务端记录完整堆栈并携带 `request_id`。验证：`structlog.testing.capture_logs()` 捕获日志，断言存在带同一 `request_id` 的错误条目

## 3. SSE 流内错误

- [x] 3.1 在 `agent-service/app/modules/chat/service.py` 的 `stream_chat` 中包裹 Agent 事件循环与后续状态写回：`ApplicationError` 用自带 `code/message`，其他异常用 `STREAM_ERROR` + `STREAM_ERROR_MESSAGE`，记录日志后 `yield ServerSentEvent(data=envelope, event="error")` 并 `return`，成功路径仍以 `[DONE]` 结束。验证：用假 repository/agent 编写测试，断言异常时只收到一个 `event=error` 信封、不含 `done`，且 `request_id` 与绑定的上下文一致
- [x] 3.2 确认 `asyncio.CancelledError` 不被 `except Exception` 吞掉（客户端断开时保持原行为）。验证：测试中断言取消类异常继续向上传播，不产生 `error` 事件

## 4. 前端兼容

- [x] 4.1 修改 `frontend/src/api.ts`：普通请求与 `streamChat` 非 2xx 分支按 `message ?? detail` 取文案；`ApiError` 增加可选 `requestId`；SSE `event: error` 先按 `ErrorEnvelope` 解析并取 `message`，解析失败时回退原字符串处理。验证：`cd frontend && npm run build` 通过（含 TypeScript 检查）

## 5. 集成验收

- [x] 5.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：全部通过（含新增用例）
- [x] 5.2 后端运行时用 `curl -i http://127.0.0.1:8300/health` 与一个不存在的路径验证成功/404 响应都带 `X-Request-Id`，并在后端日志中按该值检索到对应请求日志。验证：响应头与日志中的 id 一致
- [x] 5.3 运行 `openspec validate 011-error-envelope --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 若其他客户端仍依赖旧的 `{detail: ...}` 错误体，需同步调整后再上线。
