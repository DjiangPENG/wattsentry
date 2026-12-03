# Tasks

## 1. 摘要提示词

- [x] 1.1 在 `agent-service/app/agents/prompts.py` 增加 `SUMMARY_PROMPT`：含 `{messages}` 占位符；逐字保留 `[ref-xxxx-001]`/`[web-xxxx-001]`、MML 命令/参数、指标名、网元/设备标识、用户约束；要求不引入新事实并保留待办。验证：新增 `tests/test_context_summarization.py`，断言占位符与关键词存在
- [x] 1.2 确认模板中没有除 `{messages}` 外的未转义花括号，避免 `str.format` 失败。验证：测试用 `SUMMARY_PROMPT.format(messages="...")` 不抛异常

## 2. 自动摘要与手动压缩

- [x] 2.1 在 `agent-service/app/agents/deep_ops.py` 定义 `SUMMARY_TRIGGER=("fraction",0.85)`、`SUMMARY_KEEP=("fraction",0.10)`、`SUMMARY_TRIM_TOKENS=None`，构造自定义 `SummarizationMiddleware(model, backend=backend, trigger=..., keep=..., trim_tokens_to_summarize=None, summary_prompt=SUMMARY_PROMPT)`，并加入 `create_deep_agent(middleware=[TodoListMiddleware(), summarization, compact_tool])`。验证：捕获 `create_deep_agent` 参数，断言参数与仅一个同名摘要 middleware
- [x] 2.2 用 `SummarizationToolMiddleware(summarization)` 注册 `compact_conversation`，复用同一引擎。验证：测试断言中间件列表含工具 middleware，工具名为 `compact_conversation`
- [x] 2.3 确认摘要 backend 与主 backend 相同（仓库根 `FilesystemBackend`），且不启用 `interrupt_on`。验证：捕获参数断言 backend 实例与 `interrupt_on` 不存在

## 3. 压缩演练与手动压缩

- [x] 3.1 新增 `tests/test_context_summarization.py` 的演练：用临时 `trigger=("tokens",50000)`、`keep=("messages",6)` 构造独立 middleware；生成 20 轮含 `[ref-a1b2-001]`、MML、指标、网元、用户约束的合成消息；记录 before/after token、触发、cutoff、摘要保留项，写入 `agent-service/reports/ctx_compare.md`。验证：报告文件生成且包含前后 token 与关键信息
- [x] 3.2 手动压缩低水位：`SummarizationToolMiddleware._run_compact` 在低 token 时返回 “Nothing to compact yet”。验证：测试断言 ToolMessage 文案且没有 `_summarization_event`
- [x] 3.3 手动压缩高水位：构造高于 50% 门槛的状态，调用 `_run_compact`，断言摘要生成、`_summarization_event` 出现、原消息仍在。验证：测试断言 Command 事件、摘要保留项与原始消息
- [x] 3.4 演练结束后断言生产常量仍为 0.85/0.10/None，演练使用临时 backend root 未写生产文件。验证：测试末尾断言常量与临时目录

## 4. 大结果预览

- [x] 4.1 扩展 20k 落盘测试：构造 20 行超阈值 `ToolMessage`，调用 `_offload_tool_message_content`，断言完整内容写入 `large_tool_results/`，替换消息只包含头 5 行、尾 5 行、路径与截断标记，中间行不在预览。验证：`tests/test_context_summarization.py` 对应用例

## 5. 集成验收

- [x] 5.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：现有用例加新增用例全部通过
- [x] 5.2 单独运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest tests/test_context_summarization.py -q`，确认 `reports/ctx_compare.md` 生成且内容完整。验证：报告包含生产/演练参数、before/after token、摘要保留项、低/高水位结果、20k 预览
- [x] 5.3 运行 `openspec validate 026-context --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 演练使用 fake summarizer 与合成消息；真实模型摘要效果由后续人工观察。
- 若 DeepAgents 升级导致 `_summarization_event` 或摘要 API 变化，同步调整测试与报告。
