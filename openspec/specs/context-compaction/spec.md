# context-compaction Specification

## Purpose

为运维方案 Agent 设置可保留关键事实的上下文摘要、自动压缩阈值和手动压缩工具，并通过可复现演练记录压缩前后 token 与信息保留情况。

## Requirements

### Requirement: 摘要提示词保留关键信息

`SUMMARY_PROMPT` SHALL 包含 `{messages}` 占位符，并要求逐字保留 `[ref-xxxx-001]`/`[web-xxxx-001]` 引用、MML 命令与参数、指标名、网元/设备标识以及用户约束与偏好；摘要 MUST NOT 引入对话中不存在的新事实。

#### Scenario: 提示词结构完整

- **WHEN** 检查 `SUMMARY_PROMPT`
- **THEN** 其中存在 `{messages}` 占位符和上述逐字保留要求

#### Scenario: 压缩后引用仍在

- **WHEN** 一段包含 `[ref-a1b2-001]`、MML 参数、指标名与用户约束的对话被摘要
- **THEN** 摘要中仍能逐字找到这些关键信息

### Requirement: 自动摘要配置

方案 Agent SHALL 用同名 `SummarizationMiddleware` 替换框架默认摘要，并显式配置 `backend`、`trigger=("fraction", 0.85)`、`keep=("fraction", 0.10)`、`trim_tokens_to_summarize=None` 与 `SUMMARY_PROMPT`。

#### Scenario: 生产参数可见

- **WHEN** 检查 `deep_ops.py` 的摘要 middleware 构造
- **THEN** 触发、保留、trim 与提示词参数均显式出现

#### Scenario: 框架默认被替换

- **WHEN** 创建方案 Agent
- **THEN** 中间件列表中只有一个同名 `SummarizationMiddleware`，即自定义实例

### Requirement: 手动压缩工具

方案 Agent SHALL 通过 `SummarizationToolMiddleware(summarization)` 暴露 `compact_conversation` 工具，复用同一摘要引擎；低水位调用 MUST 返回不可压缩提示，高水位调用 SHALL 生成摘要并写入 `_summarization_event`。

#### Scenario: 低水位被拒

- **WHEN** 对话 token 低于手动压缩门槛
- **THEN** `compact_conversation` 返回 “Nothing to compact yet”，不生成摘要

#### Scenario: 高水位成功

- **WHEN** 对话 token 达到演练门槛
- **THEN** `compact_conversation` 生成摘要、写回 `_summarization_event` 并返回压缩确认

### Requirement: 原始消息与压缩状态

自动或手动压缩 SHALL 保留原始消息在状态中，并通过 `_summarization_event` 记录 cutoff、摘要消息与历史文件路径；后续请求 MUST 能据此重建模型可见上下文。

#### Scenario: 原始消息仍在

- **WHEN** 手动压缩成功
- **THEN** 原消息仍存在于状态，状态中新增 `_summarization_event`

#### Scenario: 摘要消息可识别

- **WHEN** 检查压缩事件
- **THEN** 摘要消息带有可识别的 summarization 来源标记

### Requirement: 压缩演练记录

演练 SHALL 使用临时 `trigger=("tokens", 50000)`、`keep=("messages", 6)` 跑 20 轮合成对话，记录压缩前后 token、触发情况与信息保留项到 `reports/ctx_compare.md`；演练后生产参数 MUST 保持 0.85/0.10/None。

#### Scenario: 演练触发摘要

- **WHEN** 20 轮合成对话达到演练阈值
- **THEN** 报告记录触发、压缩前后 token 与摘要保留项

#### Scenario: 生产参数不被演练污染

- **WHEN** 演练结束
- **THEN** 生产摘要参数仍为 `("fraction",0.85)` / `("fraction",0.10)` / `None`

### Requirement: 大工具结果预览

超过 20k token 的工具结果 SHALL 落盘到 `large_tool_results/`，消息中只保留头 5 行与尾 5 行预览和文件路径；MUST NOT 把完整内容直接留在上下文。

#### Scenario: 预览只保留头尾

- **WHEN** 工具结果超过 20k token
- **THEN** 完整内容在文件中，消息预览只包含头 5 行、尾 5 行和路径
