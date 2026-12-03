# Proposal

## Why

DeepAgents 默认的自动摘要会在上下文达到阈值时压缩旧消息，但默认提示词不保证保留项目强依赖的 `[ref-x]` 引用、MML 命令/参数、指标名、网元标识和用户约束；压缩后模型可能丢失可追溯信息。同时 Agent 没有手动压缩入口，长会话只能被动等待自动触发。

## What Changes

- `app/agents/prompts.py` 增加 `SUMMARY_PROMPT`：
  - 含 `{messages}` 占位符；
  - 明确要求逐字保留 `[ref-xxxx-001]`/`[web-xxxx-001]`、MML 命令与参数、指标名、网元/设备标识、用户约束与偏好；
  - 要求总结不引入新事实，并保留未完成事项。
- `app/agents/deep_ops.py` 用同名 `SummarizationMiddleware` 替换框架默认摘要：
  - `backend` 必传（复用仓库根 `FilesystemBackend`）；
  - 显式写死 `trigger=("fraction", 0.85)`、`keep=("fraction", 0.10)`、`trim_tokens_to_summarize=None`；
  - 使用 `SUMMARY_PROMPT` 与同一模型；
  - 通过 `SummarizationToolMiddleware(summarization)` 注册 `compact_conversation` 手动压缩工具，复用同一摘要引擎。
- 演练与报告：
  - 用临时参数 `trigger=("tokens", 50000)`、`keep=("messages", 6)` 构造演练 middleware；
  - 跑 20 轮合成对话，记录压缩前后 token、是否触发、cutoff、摘要保留项；
  - 验证手动压缩低水位被拒、高水位成功，`_summarization_event` 出现且原始消息仍在；
  - 验证 20k 工具结果落盘预览只保留头 5 行 + 尾 5 行；
  - 结果写入 `agent-service/reports/ctx_compare.md`；生产参数保持 0.85/0.10/None。
- 新增 `tests/` 覆盖提示词、middleware 配置、自动/手动压缩、状态事件、预览与报告生成。
- 不改主图、库内检索工具、数据库、前端。

## Capabilities

### New Capabilities

- `context-compaction`: 上下文预算、自动摘要提示词、手动压缩工具与压缩演练记录。

### Modified Capabilities

无。`deep-agent-orchestration` 的组合不变，本变更只替换其中的摘要层并增加手动压缩工具。

## Impact

- 代码：`app/agents/prompts.py`、`app/agents/deep_ops.py`、`tests/`。
- 记录：`agent-service/reports/ctx_compare.md`（演练生成并提交）。
- 运行时：自动摘要使用生产参数；演练使用临时参数和临时 backend root，不写生产文件。
- 验收：参数在代码中可见；演练有摘要触发与前后 token；摘要保留 `[ref-x]`/MML/指标；原始消息仍在且出现 `_summarization_event`；手动压缩低水位被拒、高水位成功；20k 结果预览头 5 行 + 尾 5 行；pytest 全绿。

## 假设

- 演练使用 20 轮合成消息和 fake summarizer，不调用真实模型；报告记录的是确定性 token 估算。
- 演练通过单独的 middleware 实例使用临时 trigger/keep，不修改生产代码中的常量；测试结束时断言生产常量为 0.85/0.10/None。
- `reports/ctx_compare.md` 由演练测试生成；同一输入下内容稳定。
- DeepAgents 的 `compact_conversation` 低水位门槛为自动 trigger 的约 50%；低水位返回 “Nothing to compact yet”。
