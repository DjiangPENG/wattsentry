# error-envelope Specification

## Purpose

让所有 API 错误以同一信封返回，并用 `request_id` 把客户端看到的失败与服务端日志关联起来，覆盖普通 HTTP 错误和 SSE 流内错误。

## Requirements

### Requirement: 统一错误信封

所有 HTTP 错误响应 SHALL 返回 JSON 对象 `{code, message, request_id}`，并 MAY 附带 `details`；`code` 为稳定的机器可读标识，`message` 为可直接展示给用户的提示，`request_id` 为本次请求的标识。

#### Scenario: 业务异常

- **WHEN** 请求触发 `ApplicationError` 子类
- **THEN** 响应使用异常自带的状态码、`code` 和 `message`，并包含 `request_id`

#### Scenario: 未捕获异常

- **WHEN** 请求处理抛出未被业务代码捕获的异常
- **THEN** 返回 500、`code=INTERNAL_ERROR` 与通用提示，响应中不包含堆栈、异常类型或内部错误文本

#### Scenario: 无附加信息的错误

- **WHEN** 错误没有额外字段可提供
- **THEN** 响应省略 `details` 字段，信封保持 `code`、`message`、`request_id` 三个字段

### Requirement: 请求标识生成与透传

系统 SHALL 为每个 HTTP 请求确定一个 `request_id`：请求携带合法 `X-Request-Id` 时透传该值，否则生成新值；该标识 MUST 写入响应头 `X-Request-Id`，且与错误响应体中的 `request_id` 一致。

#### Scenario: 客户端提供合法标识

- **WHEN** 请求头带有长度和字符集合法的 `X-Request-Id`
- **THEN** 响应头返回同一个值，错误体中的 `request_id` 也等于该值

#### Scenario: 客户端未提供或提供非法标识

- **WHEN** 请求没有 `X-Request-Id`，或该值超出允许的长度/字符集
- **THEN** 系统生成新的唯一标识并用于响应头与错误体

#### Scenario: 成功响应同样带标识

- **WHEN** 请求成功返回 2xx
- **THEN** 响应头仍包含 `X-Request-Id`

### Requirement: 参数校验错误

请求参数校验失败 SHALL 返回 422，`code=VALIDATION_ERROR`，并在 `details` 中以数组列出每个字段错误的 `loc`、`msg` 与 `type`。

#### Scenario: 请求体缺少必填字段

- **WHEN** 请求体不满足 schema（缺少字段、类型错误等）
- **THEN** 返回 422 和统一信封，`details` 中可定位到具体字段

#### Scenario: 查询参数校验失败

- **WHEN** 查询参数不满足约束（如必填列表为空）
- **THEN** 同样返回 422、`VALIDATION_ERROR` 和字段级 `details`

### Requirement: HTTP 异常映射

FastAPI 与 Starlette 的 `HTTPException` SHALL 被转换为统一信封：HTTP 状态码保持不变，`detail` 为字符串时作为 `message`，非字符串时放入 `details`，并按状态码给出稳定的 `code`。

#### Scenario: 资源不存在

- **WHEN** 接口因资源不存在返回 404
- **THEN** 响应为 404 且使用统一信封，`code=NOT_FOUND`

#### Scenario: 未匹配路由

- **WHEN** 请求路径没有注册任何路由
- **THEN** 返回 404 和同一信封结构，而不是框架默认的 `{detail}`

#### Scenario: 非字符串 detail

- **WHEN** `HTTPException` 的 `detail` 是对象或列表
- **THEN** `message` 使用该状态码的通用提示，原始 `detail` 放入 `details`

### Requirement: SSE 流内错误

流式对话在响应头已发送后发生错误时 SHALL 推送一个 `event: error` 事件，其数据为统一错误信封，并结束本次流；MUST NOT 在错误事件之后继续推送 `done` 事件。

#### Scenario: 模型或工具在流中途失败

- **WHEN** SSE 流已开始后处理过程抛出异常
- **THEN** 客户端收到一个 `event: error`，数据包含 `code`、`message` 和当前 `request_id`，随后连接结束

#### Scenario: 流内业务异常保留错误码

- **WHEN** 流中途抛出 `ApplicationError` 子类
- **THEN** 错误事件使用该异常自带的 `code` 与 `message`
- **AND** 服务端不向客户端暴露堆栈或内部异常文本

### Requirement: 日志可按请求关联

服务端在本请求生命周期内输出的日志 SHALL 携带本次 `request_id`；未捕获异常 MUST 在服务端记录完整堆栈，而客户端响应中不出现堆栈。

#### Scenario: 按标识检索日志

- **WHEN** 运维人员用某个响应头中的 `X-Request-Id` 检索日志
- **THEN** 能找到该请求产生的日志条目及其 `request_id` 字段

#### Scenario: 500 的堆栈只留在服务端

- **WHEN** 请求因未捕获异常返回 500
- **THEN** 服务端日志包含异常堆栈和 `request_id`，客户端只收到通用提示
