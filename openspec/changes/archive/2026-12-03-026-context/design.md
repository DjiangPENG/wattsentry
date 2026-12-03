# Design

## Context

- `deep_ops.py` 目前只在 `create_deep_agent(middleware=[TodoListMiddleware()])` 中启用 todo；摘要使用 DeepAgents 框架默认的 `SummarizationMiddleware`，提示词不保证保留项目关键事实。
- deepagents 0.7.43 提供：
  - `SummarizationMiddleware(model, *, backend, trigger, keep, trim_tokens_to_summarize, summary_prompt, summarizer)`；
  - `SummarizationToolMiddleware(summarization)`，暴露 `compact_conversation`；
  - `SUMMARIZATION_EVENT_KEY = "_summarization_event"`；
  - 手动压缩门槛约为自动 trigger 的 50%，低于门槛返回 “Nothing to compact yet”；
  - `summarizer` 可以是 `Callable[[list[AnyMessage]], str]`，便于演练不调用真实模型。
- `create_deep_agent` 的 base stack 自带一个同名 `SummarizationMiddleware`；用户传入同名实例会替换它。
- `FilesystemMiddleware` 的大结果落盘预览使用 `_create_content_preview` 默认头 5 行 + 尾 5 行。

## Goals / Non-Goals

**Goals:**

- 压缩摘要逐字保留引用、MML、指标、网元标识和用户约束。
- 生产自动压缩参数显式可见，手动 `compact_conversation` 可用。
- 用可复现演练记录压缩前后 token 和信息保留。
- 保持原始消息、`_summarization_event` 和 20k 落盘预览行为。

**Non-Goals:**

- 不改主图、库内检索工具、数据库、前端。
- 不改变生产摘要模型或供应商。
- 不在生产代码里保留演练用的 50000/6 参数。
- 不新增持久化表或迁移。

## Decisions

### 1. `SUMMARY_PROMPT`

在 `prompts.py` 增加：

```python
SUMMARY_PROMPT = """
你是 WattSentry 的上下文压缩助手。请把下面的对话历史压缩成可继续工作的摘要。

必须逐字保留：
- 引用标记 [ref-xxxx-001] 与 [web-xxxx-001]，不得改写或编造；
- MML 命令名、参数名、参数值；
- 指标名、阈值、单位；
- 网元/设备/站点标识；
- 用户约束、偏好、明确要求与禁止项。

结构：
## 会话目标
## 已确认事实与引用
## MML 与参数
## 指标与网元
## 用户约束
## 待办/未完成

不得引入对话中不存在的新事实；不确定的内容标注为不确定。

<messages>
{messages}
</messages>
"""
```

`{messages}` 是 LangChain 摘要 prompt 的占位符；其余花括号不得出现在模板中。

### 2. 生产摘要 middleware

`deep_ops.py` 定义可检查常量：

```python
SUMMARY_TRIGGER = ("fraction", 0.85)
SUMMARY_KEEP = ("fraction", 0.10)
SUMMARY_TRIM_TOKENS = None
```

构造：

```python
summarization = SummarizationMiddleware(
    model,
    backend=backend,
    trigger=SUMMARY_TRIGGER,
    keep=SUMMARY_KEEP,
    trim_tokens_to_summarize=SUMMARY_TRIM_TOKENS,
    summary_prompt=SUMMARY_PROMPT,
)
compact_tool = SummarizationToolMiddleware(summarization)

create_deep_agent(
    ...,
    middleware=[TodoListMiddleware(), summarization, compact_tool],
)
```

- 同名 `SummarizationMiddleware` 替换 base stack 默认实例；`compact_tool` 复用同一个 `summarization` 引擎。
- `backend` 复用仓库根 `FilesystemBackend`；摘要历史落盘到 `conversation_history/`，大结果落盘到 `large_tool_results/`。
- DeepSeek 客户端不内置模型 profile；fractional 触发需要 `max_input_tokens`。在 `_build_model` 传 `profile={"max_input_tokens": 128000}` 作为当前模型上下文上限假设；如实际模型窗口不同，调整该值。
- 不修改 `create_deep_agent` 的 `interrupt_on`；审批仍由 `save_ops_plan` 处理。

### 3. 压缩演练

测试 `tests/test_context_summarization.py` 使用独立 middleware 实例：

```python
DRILL_TRIGGER = ("tokens", 50000)
DRILL_KEEP = ("messages", 6)

summarization = SummarizationMiddleware(
    model,
    backend=FilesystemBackend(root_dir=tmp_path, virtual_mode=True),
    trigger=DRILL_TRIGGER,
    keep=DRILL_KEEP,
    trim_tokens_to_summarize=None,
    summary_prompt=SUMMARY_PROMPT,
    summarizer=fake_summarizer,
)
```

- 生成 20 轮合成消息（含 `[ref-a1b2-001]`、MML 参数、指标名、网元标识、用户约束），使 token 超过 50000。
- `before = token_counter(messages)`；`_should_summarize` 必须为真；`cutoff = _determine_cutoff_index`；`to_summarize, kept = _partition_messages`；`summary = _create_summary(to_summarize)`；`after = token_counter([summary_message, *kept])`。
- `fake_summarizer` 返回包含关键信息的摘要，用于验证摘要保留。
- 报告写入 `reports/ctx_compare.md`，包含生产/演练参数、20 轮、before/after token、触发、cutoff、保留项与手动压缩结果。
- 演练使用临时 backend root；生产常量保持不变，测试末尾断言 `SUMMARY_TRIGGER/KEEP/TRIM` 未变。

### 4. 手动压缩低/高水位

- 低水位：消息 token 低于 drill trigger 的 50%，调用 `SummarizationToolMiddleware._run_compact(runtime)`，断言返回 `ToolMessage` 含 “Nothing to compact yet”。
- 高水位：最后一条 `AIMessage` 带 `usage_metadata.total_tokens` 超过 50%，`response_metadata.model_provider` 与模型 provider 一致；调用 `_run_compact`，断言 `Command.update[_summarization_event]` 存在、摘要包含关键信息、`runtime.state["messages"]` 原消息仍在。
- 使用临时 `FilesystemBackend`，摘要历史落盘到临时目录。

### 5. 20k 预览

复用 `deepagents.middleware._message_eviction._offload_tool_message_content`：

- 构造 20 行、超过 20k token 的 `ToolMessage`；
- 调用后断言完整内容写入 `large_tool_results/call-1`；
- 断言替换消息包含头 5 行、尾 5 行、路径和截断标记，中间行不在预览中。

### 6. 测试

- `tests/test_context_summarization.py`：
  - `SUMMARY_PROMPT` 含 `{messages}`、`[ref-`、MML、指标、网元、用户约束关键词；
  - 捕获 `create_deep_agent` 参数，断言自定义 `SummarizationMiddleware` 参数与 `SummarizationToolMiddleware`；
  - 自动/手动压缩、`_summarization_event`、原消息保留、报告生成；
  - 20k 预览头尾 5 行；
  - 生产常量未被演练修改。
- 现有 `tests/test_deep_agent.py` 的 20k 落盘用例可复用/扩展，但新增断言放新文件。

## Risks / Trade-offs

- [摘要模型调用成本与延迟] → 生产只在达到 85% 上下文时触发；手动压缩有 50% 门槛。
- [压缩丢失关键信息] → 提示词逐字保留 + 演练断言；仍可能有模型遗漏，报告用于观察。
- [演练使用 fake summarizer，不等于真实模型] → 演练验证引擎、参数与报告；真实模型效果由后续人工/线上观察。
- [演练 token 计数是近似值] → 使用 DeepAgents 默认 `count_tokens_approximately`，报告标注近似。
- [`_summarization_event` 是内部状态键] → 测试锁定；若 DeepAgents 升级变更，需要同步调整。
- [演练误改生产参数] → 生产参数为模块常量，演练用独立实例；测试末尾断言不变。

## Migration Plan

- 无数据库/索引迁移。
- 部署后自动摘要使用新提示词与参数；手动 `compact_conversation` 工具随 Agent 暴露。
- 回滚：移除 `SUMMARY_PROMPT` 与自定义 middleware，恢复 `create_deep_agent` 默认摘要；删除演练报告/测试即可。
