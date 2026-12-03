# llm-resilience Specification

## Purpose

为方案 Agent 设置明确的模型超时与重试，在 SSE 流内区分模型超时与检索故障，并提供可复现、可记录的故障演练与恢复验证。

## Requirements

### Requirement: 模型超时与重试配置

方案 Agent 初始化模型时 SHALL 使用 `settings.llm.base_url`，并设置 `timeout=60`、`max_retries=2`；超时后 MUST 最多尝试 3 次才向上抛出超时异常。

#### Scenario: 初始化参数生效

- **WHEN** 方案 Agent 创建模型
- **THEN** 模型客户端使用配置的 base_url，单次超时为 60 秒，最多重试 2 次

#### Scenario: 上游持续不响应

- **WHEN** 上游模型在每次请求中都超过 60 秒不响应
- **THEN** 客户端在约 3 次尝试后抛出超时异常，而不是无限等待

### Requirement: 流内超时分类

流式对话捕获 `APITimeoutError` 或 `TimeoutError` 时 SHALL 推送 `event: error`，`code=LLM_TIMEOUT`，并沿用统一错误信封后结束本次流；其他异常 MUST 继续使用原有错误码与信封。

#### Scenario: 模型超时

- **WHEN** 流式对话期间模型调用抛出超时异常
- **THEN** 客户端收到一个 `event: error`，其 `code` 为 `LLM_TIMEOUT`，随后连接结束

#### Scenario: 非超时异常保持原分类

- **WHEN** 流内发生业务异常或未捕获的非超时异常
- **THEN** 仍分别使用 `ApplicationError` 的错误码或 `STREAM_ERROR`，不被归类为 `LLM_TIMEOUT`

### Requirement: 检索工具故障转流级错误

当检索工具因 Milvus 不可用而返回错误结果时，流式对话 SHALL 推送 `event: error`，`code=STREAM_ERROR` 并结束本次流；应用健康检查 MUST 仍返回 200。

#### Scenario: Milvus 不可用

- **WHEN** Milvus 不可达导致检索工具执行失败
- **THEN** 客户端收到 `event: error`（`STREAM_ERROR`），`/health` 仍返回 200

#### Scenario: 非检索工具错误

- **WHEN** 其他工具失败或模型正常回答
- **THEN** 不因该规则额外结束流，保持既有行为

### Requirement: 可复现的故障演练

系统 SHALL 提供慢模型服务与故障演练脚本；演练 MUST 自动建立会话、发起聊天，并记录状态码、`has_error`、`error_code` 与流的尾部摘录，分别写入 llm_timeout 与 milvus_down 报告。

#### Scenario: 模型超时演练

- **WHEN** 执行 `fault_drill.py --case llm_timeout`
- **THEN** 约 3 分钟后记录到 `error_code=LLM_TIMEOUT`、`has_error=True`，并生成报告

#### Scenario: Milvus 故障演练

- **WHEN** 执行 `fault_drill.py --case milvus_down`
- **THEN** 记录到 `error_code=STREAM_ERROR`、`has_error=True`、故障后端 `/health` 为 200，并生成报告

### Requirement: 故障恢复验证

演练在故障解除后 SHALL 启动正常后端并复用同一会话发起聊天，确认流中不再出现错误且收到正常消息或结束标记。

#### Scenario: 恢复后聊天正常

- **WHEN** 故障场景结束并恢复真实模型与 Milvus
- **THEN** 同一会话的聊天流 `has_error=False`，并收到正常回复或结束标记
