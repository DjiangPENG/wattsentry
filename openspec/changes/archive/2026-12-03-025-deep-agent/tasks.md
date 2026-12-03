# Tasks

## 1. 依赖升级

- [x] 1.1 在 `agent-service` 执行 `uv add "deepagents==0.7.43"`，并确认 `langchain>=1.5.2`、`langchain-core>=1.8.5`、`langgraph>=1.2.24`、`langchain-anthropic>=1.7.13` 被解析；必要时显式补加四个下限依赖后 `uv sync`。验证：`pyproject.toml`/`uv.lock` 更新，`uv pip check` 通过
- [x] 1.2 打印并断言 5 个包版本（deepagents、langchain、langchain-core、langgraph、langchain-anthropic）。验证：新增 `tests/test_deep_agent.py::test_package_versions`，断言 deepagents==0.7.43 且其余不低于下限；运行测试时输出 5 个版本

## 2. 提示词、记忆与转发

- [x] 2.1 新增 `agent-service/app/agents/prompts.py`：把 `SYSTEM_PROMPT` 从 `advisor.py` 迁入，补子代理分工（knowledge/catalog/web/writer）、`[ref-x]`/`[web-x]` 分离、`write_todos` 规划、`save_ops_plan` 审批与安全边界；新增四个子代理提示常量。验证：测试断言主提示包含两类引用与委派要求，子代理提示存在
- [x] 2.2 新增仓库根 `AGENTS.md`：记录项目结构、工具边界、引用规则、安全边界与常用命令，不包含密钥。验证：文件存在，`grep` 不含 `.env` 值/API Key；DeepAgents `memory=["/AGENTS.md"]` 能读取
- [x] 2.3 把 `agent-service/app/agents/advisor.py` 改为转发 `deep_ops.init_advisor`，`main.py`/`orchestrator.py` 不动；调整 `test_resilience.py` 的 advisor 参数测试目标。验证：`pytest tests/test_resilience.py tests/test_lazy_runtime.py` 通过，`import app.main` 成功

## 3. DeepAgents 组合

- [x] 3.1 新增 `agent-service/app/agents/deep_ops.py`：`DeepOpsState(DeepAgentState)` 保留 `additional_info`/`trace_info`；`build_subagents()` 返回 knowledge/catalog/web/writer；`init_advisor` 用 `create_deep_agent` 传入三件套主工具、`TodoListMiddleware()`、`memory=["/AGENTS.md"]`、`FilesystemBackend(root_dir=仓库根, virtual_mode=True)`、敏感路径 deny 权限、checkpointer/context_schema/state_schema，且不传 `interrupt_on`。验证：测试捕获 `create_deep_agent` 参数并断言配置齐全
- [x] 3.2 子代理隔离与任务说明：knowledge 只含 `retrieve_document_chunks`，catalog 只含 `query_candidate_documents`，web 只含 `search_5g_web`，writer 的 `tools` 为空；任务工具说明包含 4 个业务子代理与 `general-purpose`。验证：`tests/test_deep_agent.py` 断言工具列表与任务说明
- [x] 3.3 保持 `save_ops_plan` 名称与内部 `interrupt()`，不启用 `interrupt_on`；`chat/service.py` 的 `additional_info`/`trace_info` 写回仍能工作。验证：测试/现有用例确认状态 schema 含两个字段，审批测试通过

## 4. 联网检索

- [x] 4.1 在 `agent-service/app/agents/tools.py` 新增 `search_5g_web`：调用 DeepSeek `/v1/tools/search`，兼容常见结果容器/字段，输出带 `url` 与 `web-xxxx-001` 引用的 JSON；异常返回 `{"error": ...}`。验证：mock httpx 正常响应断言 URL/引用；mock 异常断言 error
- [x] 4.2 确认 `search_5g_web` 只挂在 web 子代理，不进入主代理/其他子代理；库内检索的 `additional_info` 事件不回归。验证：子代理工具列表测试 + `retrieve_document_chunks` 假 writer 测试

## 5. 集成验收

- [x] 5.1 todo 可见：`TodoListMiddleware` 在中间件列表中，编译后的主代理暴露 `write_todos`（或任务事件可见）。验证：捕获参数/检查编译工具或 fake run 测试
- [x] 5.2 20k 落盘：用临时 `FilesystemBackend` 构造超过 20k token 的工具结果，验证完整内容写入 `large_tool_results/` 且消息带路径/预览。验证：`tests/test_deep_agent.py` 对应用例
- [x] 5.3 审批恢复：`save_ops_plan` 的 `interrupt()` 载荷正确；`/chat` 的 approve/reject 恢复路径保持原语义。验证：fake graph/stream 测试 approve 与 reject 两条路径
- [x] 5.4 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：现有用例加新增用例全部通过
- [x] 5.5 运行标准检索评测（需 Postgres/Milvus）：`cd agent-service && .venv/bin/python -X utf8 eval/run_baseline.py --out eval/last_run.json`。验证：hit@5 不低于 D1，exit code 0，依赖升级未破坏检索链路
- [x] 5.6 运行 `openspec validate 025-deep-agent --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 需求和「第 4 天升级恢复协议与前端卡片」不在本次范围；后续单独变更。
- 生产运行产生的 `large_tool_results/` 不提交；测试使用临时 backend root。
- 若 DeepAgents 或 langchain 升级引入行为差异，优先修复兼容性并补测试。
