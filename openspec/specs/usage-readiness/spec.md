# usage-readiness Specification

## Purpose

为聊天流补充 token 用量，按租户限制聊天频率，并区分进程存活与依赖就绪，便于成本核算、容量保护和部署探针。

## Requirements

### Requirement: 聊天用量事件

流式聊天在正常结束前 SHALL 在 `done` 之前推送一个 `usage` SSE 事件，包含 `prompt_tokens`、`completion_tokens`、`total_tokens` 三个 token 字段；优先使用模型返回的真实用量，拿不到时 MUST 使用估算值并标记 `estimated=true`。

#### Scenario: 模型返回真实用量

- **WHEN** 模型响应包含 `usage_metadata`
- **THEN** `usage` 事件使用真实 token 数，`estimated=false`，且出现在 `done` 之前

#### Scenario: 模型未返回用量

- **WHEN** 流结束但没有可用的 token 用量
- **THEN** `usage` 事件仍包含三个 token 字段，使用字符数估算，并标记 `estimated=true`

#### Scenario: 错误流不发送完成用量

- **WHEN** 流内发生错误并推送 `event: error`
- **THEN** 不发送 `done` 事件，也不发送正常的完成 `usage` 事件

### Requirement: 租户级聊天限流

聊天接口 SHALL 按用户（租户）使用 60 秒滑动窗口计数：free 用户每窗口最多 10 次，`role=pro|admin` 用户最多 60 次；超过限制 MUST 返回 429，并在 `Retry-After` 响应头给出等待秒数。

#### Scenario: free 用户超限

- **WHEN** free 用户在 60 秒窗口内发起第 11 次聊天请求
- **THEN** 返回 429，响应带 `Retry-After`

#### Scenario: pro 用户额度更高

- **WHEN** pro 用户在 60 秒窗口内发起第 61 次聊天请求
- **THEN** 返回 429；前 60 次不受影响

#### Scenario: 限流只作用于聊天

- **WHEN** 同一用户访问 `/health`、`/ready` 或认证接口
- **THEN** 不消耗聊天额度，也不因聊天限流被拒绝

### Requirement: 就绪检查

`GET /ready` SHALL 检查 Postgres 与 Milvus（集合 `wattsentry_docs` 存在）；全部正常返回 200，任一失败返回 503，并分别标记两项检查结果。`GET /health` MUST 只检查进程，不访问 Postgres 或 Milvus。

#### Scenario: 依赖全部正常

- **WHEN** Postgres 可连接且 Milvus 集合存在
- **THEN** `/ready` 返回 200

#### Scenario: Milvus 不可用

- **WHEN** Milvus 不可达或集合缺失
- **THEN** `/ready` 返回 503，`/health` 仍返回 200

#### Scenario: Postgres 不可用

- **WHEN** Postgres 不可连接
- **THEN** `/ready` 返回 503，并在响应中标记 Postgres 失败

### Requirement: 聊天协议兼容

新增 `usage` 事件 MUST NOT 改变现有 `message`、`trace`、`additional_info`、`interrupt`、`error`、`done` 事件的语义与顺序；未识别 `usage` 事件的客户端 MUST 能继续工作。

#### Scenario: 旧客户端忽略新事件

- **WHEN** 客户端不处理 `usage` 事件
- **THEN** 仍能正常接收消息并以 `done` 结束
