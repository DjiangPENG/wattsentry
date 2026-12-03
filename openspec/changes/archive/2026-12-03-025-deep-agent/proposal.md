# Proposal

## Why

运维方案子 Agent 目前是单个 `create_agent`，检索、候选文档、方案保存都压在同一层，缺少任务规划、子代理隔离和联网检索；遇到多步骤问题或需要最新网页信息时只能靠模型一次性串完。DeepAgents 提供 `create_deep_agent`、子代理、`write_todos` 和文件系统后端，适合把知识检索、候选文档、联网搜索与写作拆成隔离子代理。

## What Changes

- **依赖升级**：`uv add deepagents==0.7.43`，同时满足 `langchain>=1.5.2`、`langchain-core>=1.8.5`、`langgraph>=1.2.24`、`langchain-anthropic>=1.7.13`；由解析器一并引入 `langchain-google-genai`、`langsmith`、`wcmatch`。
- 新增 `app/agents/prompts.py`：把 `SYSTEM_PROMPT` 从 `advisor.py` 迁入，并补子代理分工（knowledge/catalog/web/writer）、`[ref-x]` 与 `[web-x]` 引用分离、审批与安全边界要求。
- 新增 `app/agents/deep_ops.py`：
  - `create_deep_agent` 主代理 tools = `query_candidate_documents`、`retrieve_document_chunks`、`save_ops_plan`；
  - `subagents` = `knowledge`（库内检索）、`catalog`（候选文档）、`web`（联网检索）、`writer`（综合写作）；DeepAgents 自动追加 `general-purpose`；
  - `middleware=[TodoListMiddleware()]`；
  - `memory=["/AGENTS.md"]`；
  - `backend=FilesystemBackend(root_dir=仓库根, virtual_mode=True)`，并增加 `FilesystemPermission` 拒绝 `.env`、`.git` 等敏感路径；
  - 自定义 `DeepOpsState` 继承 `DeepAgentState`，保留 `additional_info` / `trace_info`，避免现有来源与思考过程持久化回归；
  - 传入 `checkpointer`、`context_schema=AgentContext`，保持 `/chat` 的 interrupt/resume 语义。
- 在 `app/agents/tools.py` 新增 `search_5g_web`：调用 DeepSeek `/v1/tools/search`，结果带 URL 与 `web-xxxx-001` 引用；断网/异常返回 `{"error": ...}`；该工具只挂在 `web` 子代理。
- `app/agents/advisor.py`（需求中的 `rano_advisor.py`，010 已改名）改为转发到 `deep_ops.init_advisor`；`orchestrator.py` 与 `main.py` 不动。
- 新增仓库根 `AGENTS.md`，作为 DeepAgents 的长期记忆文件。
- 新增测试：版本打印、子代理隔离、web URL/断网、引用分离、`additional_info`、todo、20k 落盘、approve/reject 恢复、pytest。
- 不改主图结构、库内检索工具、数据库、前端；`save_ops_plan` 名称保持不变（需求中的 `save_rano_plan` 视为旧名），审批继续依赖工具内部 `interrupt()`，本任务不启用 `interrupt_on`。
- "第 4 天升级恢复协议与前端卡片" 不在本次范围。

## Capabilities

### New Capabilities

- `deep-agent-orchestration`: DeepAgents 主代理与四个业务子代理、联网检索、引用分离、todo/文件系统后端与审批恢复。

### Modified Capabilities

无。`storage-ops-advisor` 的既有引用与安全要求不变；联网引用由新能力追加。

## Impact

- 代码：`pyproject.toml`、`uv.lock`、`app/agents/tools.py`、`app/agents/prompts.py`（新增）、`app/agents/deep_ops.py`（新增）、`app/agents/advisor.py`（确认追加）、`AGENTS.md`（新增，仓库根）、`tests/`。
- 运行时：DeepAgents 会提供文件系统工具与 `task`/`write_todos`；backend 以仓库根为根，已用 permissions 拒绝敏感路径；大工具结果（>20k token）可能落盘到 `large_tool_results/`。
- 依赖：langchain 从 1.4.10 升至 ≥1.5.2，langchain-core/langgraph/langchain-anthropic 同步升级；需要完整回归 pytest 与检索评测门禁。
- 验收：打印 5 个包版本；任务说明列出 4 个业务子代理与 general-purpose；子代理工具隔离；web 结果带 URL、断网返回 error；`[ref-x]`/`[web-x]` 分离；`additional_info` 不回归；todo 可见；20k 落盘；approve/reject 经 `/chat` 恢复；pytest 全绿。

## 假设

- `rano_advisor.py` 已更名为 `advisor.py`，本次修改后者并转发到 `deep_ops`。
- 现有审批工具 `save_ops_plan` 不改名；需求中的 `save_rano_plan` 视为旧名。
- DeepAgents 默认 `tool_token_limit_before_evict=20000` 满足“20k 落盘”。
- `general-purpose` 由 DeepAgents 自动追加，不显式写入 subagents。
- web 搜索结果只进入模型上下文与最终引用，不写入前端来源抽屉；库内检索的 `additional_info` 保持不变。
