# Design

## Context

- `app/core/logging.py` 已经配置 `structlog.contextvars.merge_contextvars`，但没有任何代码绑定 `request_id`。
- `app/main.py` 目前只注册了 `ApplicationError` 与 `ChatThreadNotFoundError` 两个处理器；参数校验、`HTTPException`、未捕获异常仍走 FastAPI 默认形状 `{detail: ...}`。
- `app/modules/chat/service.py` 的 `stream_chat` 直接向外抛异常；`EventSourceResponse` 在响应头发出后无法再改状态码，客户端只能看到连接中断。文件里已有未使用的 `STREAM_ERROR_MESSAGE`。
- `frontend/src/api.ts` 的普通请求用 `detail ?? message` 兜底；`event: error` 分支把 data 当字符串处理，无法直接读取信封里的 `message`。
- `APP_DEBUG` 默认 `true`，FastAPI 的 `ServerErrorMiddleware` 在 debug 模式下会直接渲染堆栈，因此不能只依赖 `@app.exception_handler(Exception)`。

## Goals / Non-Goals

**Goals:**

- 一个错误信封覆盖业务异常、校验错误、HTTP 异常、未捕获异常与 SSE 流内错误。
- `request_id` 在响应头、错误体和日志三处一致，可按 id 检索。
- 500 无论 `APP_DEBUG` 取值如何都不向客户端暴露堆栈。

**Non-Goals:**

- 不引入 OpenTelemetry、Sentry 或指标系统。
- 不改业务状态码、认证/CSRF 判定、数据库或检索链路。
- 不做错误文案国际化或客户端重试。

## Decisions

### 1. 用纯 ASGI 中间件同时承担请求上下文与 500 兜底

新增 `app/core/request_context.py`，实现 `RequestContextMiddleware`：

1. 从 `scope["headers"]` 读取 `X-Request-Id`；合法值（`^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`）原样透传，否则生成 `uuid4().hex`。限制字符集与长度是为了防止换行注入日志。
2. 写入 `scope["state"]["request_id"]`（`Request.state` 可读），并 `structlog.contextvars.bind_contextvars(request_id=...)`。
3. 包装 `send`：在所有 `http.response.start` 上补 `X-Request-Id` 响应头。
4. `await self.app(...)` 外层捕获 `Exception`：
   - 若响应尚未开始，记录 `logger.exception`（此时 contextvars 仍绑定，日志自动带 `request_id`），直接发送 500 信封 `{"code": "INTERNAL_ERROR", "message": "服务器内部错误", "request_id": ...}`；
   - 若响应已开始（如 SSE 中途），记录异常后重新抛出，由连接层关闭。
5. `finally` 中 `clear_contextvars()`。

选择纯 ASGI 而非 `BaseHTTPMiddleware`：后者会引入额外的任务/缓冲，对 SSE 这种长连接不够透明；纯 ASGI 只包装 `send`，不改变流式行为。

选择在中间件内捕获未处理异常而非注册 `Exception` 处理器：Starlette 的 `ServerErrorMiddleware` 位于用户中间件之外，且在 `debug=true` 时会绕过注册的处理器直接输出堆栈。中间件位于 `ExceptionMiddleware` 之外、`ServerErrorMiddleware` 之内，能先一步接住异常，从而保证 500 形状与 `APP_DEBUG` 无关。代价是需要在中间件里显式构造 500 响应；收益是行为确定。

### 2. 错误信封与状态码映射集中在 `app/core/exceptions.py`

- 增加 `error_envelope(code, message, details=None) -> dict`，`request_id` 从 `current_request_id()` 读取；`details` 为空时不出现在返回字典中。
- 增加 `HTTP_STATUS_CODES` 映射：400→`BAD_REQUEST`、401→`UNAUTHORIZED`、403→`FORBIDDEN`、404→`NOT_FOUND`、405→`METHOD_NOT_ALLOWED`、409→`CONFLICT`、422→`UNPROCESSABLE_ENTITY`、429→`RATE_LIMITED`、500→`INTERNAL_ERROR`、503→`SERVICE_UNAVAILABLE`，其余为 `HTTP_<status>`。
- 增加 `HTTP_STATUS_MESSAGES` 中文兜底文案，供 `detail` 为空或非字符串时使用。
- `ApplicationError` 增加可选类属性 `details: object | None = None`，子类不需要改动。
- `request_context.py` 不反向导入 `exceptions.py`，只定义 `INTERNAL_ERROR_CODE` / `INTERNAL_ERROR_MESSAGE` 常量；`exceptions.py` 单向依赖 `request_context.current_request_id`，避免循环导入。

### 3. 在 `main.py` 注册处理器

- `RequestValidationError` → 422、`VALIDATION_ERROR`、`message="请求参数校验失败"`、`details=jsonable_encoder(exc.errors())`。使用 `jsonable_encoder` 与 FastAPI 默认实现一致，能处理 `ctx` 中的异常对象。
- `StarletteHTTPException`（同时覆盖 FastAPI `HTTPException`）→ 保留状态码与 `exc.headers`（例如 401 的 `WWW-Authenticate`）；`detail` 为字符串时作为 `message`，否则用状态码兜底文案并把原值放入 `details`。
- `ApplicationError` → 使用异常自带的 `status_code/code/message/details`。
- `ChatThreadNotFoundError` 的专用处理器保留现有的 404 语义，只把响应体换成统一信封。该类文件的 `status_code=400` 与实际 404 行为不一致，本次不扩大范围修改。
- 通过 `app.add_middleware(RequestContextMiddleware)` 安装中间件。中间件会为上述处理器（运行在 `ExceptionMiddleware` 内）产生的响应补上 `X-Request-Id`。
- 不注册 `Exception` 处理器，避免 debug 模式绕过信封；未捕获异常由中间件兜底。

### 4. SSE 流内错误在 `ChatService.stream_chat` 内转换

在 `stream_chat` 中，会话归属校验之后、Agent 事件循环及后续状态写回整体包在 `try/except` 里：

- `ApplicationError`：`logger.warning`（不打印堆栈），使用异常自带的 `code/message` 构造信封；
- 其他 `Exception`：`logger.exception`（服务端保留堆栈），使用 `STREAM_ERROR` + 现有 `STREAM_ERROR_MESSAGE`；
- `asyncio.CancelledError` 属于 `BaseException`，不会被 `except Exception` 捕获，客户端断开时行为不变；
- 捕获后 `yield ServerSentEvent(data=envelope, event="error")` 并 `return`，不再发送 `[DONE]`；
- 成功路径保持原来的 `done` 事件。

响应头已经发出，HTTP 状态无法改变，这是 SSE 的固有限制；信封在事件层保持一致。

### 5. 前端只做兼容解析

- `api.ts` 增加本地 `ErrorEnvelope` 类型；普通请求与 `streamChat` 的非 2xx 分支按 `message ?? detail` 取文案，并把 `request_id` 保存到 `ApiError.requestId`（可选构造参数，不破坏现有调用）。
- SSE `event: error` 先尝试 `parseSseObject`；有 `message` 时传给 `onError`，否则退回现有 `parseSseMessage`，兼容旧格式。
- `onDone` 不由 `error` 事件触发，保持「错误与完成互斥」。

### 6. 测试用最小 app，不连数据库/模型

新增 `tests/test_error_envelope.py`：构造独立 `FastAPI()`，安装 `RequestContextMiddleware` 与注册处理器，定义会抛各类异常的测试路由，用 `TestClient` 断言：

- 422/404/500 都包含 `code/message/request_id`，且 500 不含堆栈；
- 成功与错误响应头都有 `X-Request-Id`，透传与非法值生成两种情况；
- 400 非字符串 `detail` 进入 `details`；
- `structlog.testing.capture_logs()` 捕获的日志带同一 `request_id`；
- `ChatService.stream_chat` 使用假 repository/agent，断言异常时只产出 `event=error` 信封、没有 `done`。

不导入 `app.main`，避免中间件顺序之外的路由与数据库依赖进入单测。

## Risks / Trade-offs

- [中间件捕获所有异常可能掩盖编程错误] → 未捕获异常仍以 `logger.exception` 记录完整堆栈并返回 500；响应已开始时重新抛出，不静默吞掉。
- [SSE 已开始后无法返回真实 HTTP 状态码] → 明确用 `error` 事件承载信封，前端不再依赖状态码判断流内失败。
- [错误码映射成为外部契约] → 常见状态码使用稳定常量，未知状态回退 `HTTP_<status>`，避免新增接口时遗漏映射。
- [客户端传入伪造 `X-Request-Id`] → 限制长度与字符集，非法值一律重新生成；该 id 仅用于关联日志，不参与鉴权。
- [debug 模式原本依赖响应里的堆栈] → 堆栈仍写入服务端日志；如本地需要，可查看后端控制台。

## Migration Plan

- 无数据库或索引迁移。
- 前后端需同版本发布：旧前端只认 `detail` 时，错误提示会退化为通用文案；新前端兼容新旧两种错误体。
- 回滚：还原 `request_context.py`（删除）、`exceptions.py`、`main.py`、`chat/service.py`、`api.ts` 与新增测试即可，无持久化副作用。
