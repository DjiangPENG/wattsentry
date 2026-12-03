# Proposal

## Why

方案 Agent 目前没有显式的模型超时、重试与 base_url 配置；上游模型无响应时，SSE 连接会长时间挂起，客户端只能看到静默等待。同时检索工具在 Milvus 不可用时会吞掉异常并返回错误文案，流里没有明确的失败信号，也没有可复现的故障演练记录。

## What Changes

- `agent-service/app/core/config.py`：`LLMSettings` 增加 `base_url` 字段，读取 `BASE_URL`，默认 `https://api.deepseek.com`（`.env`/`.env.example` 已有该变量；用户已确认扩大改动范围）。
- `agent-service/app/agents/advisor.py`（需求中的 `rano_advisor.py`，010 已改名）：
  - `init_chat_model` 显式传入 `base_url=settings.llm.base_url`、`timeout=60`、`max_retries=2`；
  - 超时后约 3 次尝试（60 秒 × 3）才向上抛错。
- `agent-service/app/modules/chat/service.py`：
  - 在通用 `except Exception` 之前增加超时分支，捕获 `(APITimeoutError, TimeoutError)`，推送 `event: error`，`code=LLM_TIMEOUT`，沿用统一错误信封；
  - 其余异常继续使用现有 `ApplicationError` / `STREAM_ERROR` 分支；
  - 当检索工具（`retrieve_document_chunks`）报错时，将工具错误转为流级 `event: error`（`STREAM_ERROR`）并结束流，使 Milvus 故障在 SSE 层可见；`/health` 不受影响。
- 新增 `agent-service/scripts/slow_llm.py`：本地 OpenAI 兼容慢响应服务，延迟响应以触发客户端 60 秒超时与重试。
- 新增 `agent-service/scripts/fault_drill.py`：
  - `--case llm_timeout|milvus_down`；
  - 自动启动隔离端口上的后端/慢服务、注册会话、创建会话并发起聊天；
  - 记录状态码、`has_error`、`error_code`、流的尾部摘录与耗时；
  - 故障解除后启动正常后端，复用同一会话验证聊天恢复；
  - 结果写入 `agent-service/reports/fault_llm_timeout.txt` 与 `reports/fault_milvus_down.txt`。
- 新增测试：超时→`LLM_TIMEOUT`、检索工具错误→`STREAM_ERROR`、`init_advisor` 参数、慢服务响应与演练脚本 SSE 解析/报告摘要。
- 不改检索逻辑、路由、前端（`api.ts` 已支持 `error` 事件）。

## Capabilities

### New Capabilities

- `llm-resilience`: 模型超时/重试配置、流内超时与工具故障分类、可复现的故障演练与恢复验证。

### Modified Capabilities

无。`error-envelope` 的统一信封要求不变；新增 `LLM_TIMEOUT` 与工具错误映射由新能力拥有。

## Impact

- 代码：`app/core/config.py`（确认追加）、`app/agents/advisor.py`、`app/modules/chat/service.py`、`scripts/slow_llm.py`（新增）、`scripts/fault_drill.py`（新增）、`tests/`。
- 记录：`agent-service/reports/fault_llm_timeout.txt`、`reports/fault_milvus_down.txt`（演练生成并提交）。
- 运行时：慢服务与演练后端使用独立端口；演练需要 Postgres、Milvus、真实 LLM 配置；结束后停止所有演练进程。
- 验收：单测覆盖超时→`LLM_TIMEOUT`；`llm_timeout` 约 3 分钟出现 `event: error`（`LLM_TIMEOUT`）；`milvus_down` 出现 `event: error`（`STREAM_ERROR`）且 `/health` 200；恢复后聊天正常；`pytest` 全绿。

## 验收口径

- `pytest`：新增超时、工具错误、advisor 参数、脚本 helper 用例全部通过，现有用例不回归。
- 场景一：`scripts/fault_drill.py --case llm_timeout` 报告的 `error_code=LLM_TIMEOUT`、`has_error=True`、耗时约 180 秒。
- 场景二：`scripts/fault_drill.py --case milvus_down` 报告的 `error_code=STREAM_ERROR`、`has_error=True`、故障后端 `/health` 为 200。
- 两个场景的恢复检查均显示 `has_error=False` 且收到正常消息/结束标记。
