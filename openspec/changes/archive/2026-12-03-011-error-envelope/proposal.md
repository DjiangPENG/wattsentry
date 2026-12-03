# Proposal

## Why

当前后端的错误响应至少有三套形状：`ApplicationError` 返回 `{code, message}`，FastAPI 默认的校验错误返回 `{detail: [...]}`，`HTTPException` 返回 `{detail: "..."}`，SSE 流内异常则直接静默关闭连接。前端只能靠 `detail ?? message` 兼容，排障时也无法把一次失败的请求与服务端日志对应起来。需要一套统一的错误信封和贯穿全链路的 `request_id`。

## What Changes

- **BREAKING** 所有 HTTP 错误响应统一为 `{code, message, request_id, details?}`：
  - `ApplicationError` 使用异常自带的 `status_code/code/message`；
  - `RequestValidationError` 返回 422，`code=VALIDATION_ERROR`，字段错误放入 `details`；
  - FastAPI/Starlette `HTTPException` 按状态码映射稳定的 `code`，`detail` 作为 `message`（非字符串时放入 `details`）；
  - 未捕获异常返回 500，`code=INTERNAL_ERROR`，只返回通用提示，不暴露堆栈或异常文本；
  - SSE 流内错误以 `event: error` 推送同一信封，不改变已发送的 HTTP 200 状态。
- 新增请求上下文中间件：读取或生成 `X-Request-Id`，写入 `request.state` 与 structlog contextvars，并在所有响应（含错误与 SSE）上回写同名响应头。
- 错误日志带 `request_id`，500 在服务端记录完整堆栈；日志可按 `request_id` 检索。
- 前端 SSE `error` 事件按信封解析并展示 `message`；普通请求继续从 `message` 取提示。
- 新增测试覆盖 422、404、500、SSE 流内错误四种路径的形状、响应头与日志绑定。

## Capabilities

### New Capabilities

- `error-envelope`: 统一 API 错误信封、请求标识透传与流内错误表达。

### Modified Capabilities

无。现有 `user-auth`、`user-profile` 等规范只约束状态码与业务结果，不约束错误响应体形状；本次不改变这些状态码。

## Impact

- 代码：`agent-service/app/core/request_context.py`（新增）、`app/core/exceptions.py`、`app/main.py`、`app/modules/chat/service.py`、`frontend/src/api.ts`、`agent-service/tests/`。
- 接口：所有后端 HTTP 错误响应体形状变化；响应头新增 `X-Request-Id`；SSE 新增 `error` 事件信封。前端现有 `detail ?? message` 兼容逻辑保持不变，但外部消费者若依赖 `detail` 需同步调整。
- 不改：数据库、Milvus、检索链路、认证/CSRF 语义、`.env` 配置。
- 不做：错误上报/指标、国际化、重试策略、分布式追踪（trace/span）。
