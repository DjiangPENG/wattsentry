# Design

## Context

- 现有 `app/agents/advisor.py` 用 `create_agent` 构建单层 Agent，工具为 `query_candidate_documents`、`retrieve_document_chunks`、`save_ops_plan`；`main.py` 与 `orchestrator.py` 都从 `advisor.init_advisor` 导入，`rano_advisor.py` 已不存在。
- `chat/service.py` 依赖 `agent.astream_events(version="v3")`、`stream.interrupts()`、`aupdate_state({"additional_info"/"trace_info"})` 和 `Command(resume=...)`；新 Agent 必须保持这些接口。
- deepagents 0.7.43 的 `create_deep_agent` 支持 `tools`、`subagents`、`middleware`、`memory`、`backend`、`permissions`、`checkpointer`、`context_schema`、`state_schema`；`SubAgent` 可显式指定 `tools`；未指定时继承主代理工具，因此 writer 必须显式 `tools=[]`。
- `TodoListMiddleware` 来自 `langchain.agents.middleware`（langchain ≥1.5.2），提供 `write_todos`。
- `FilesystemBackend(root_dir, virtual_mode=True)` 的默认 `tool_token_limit_before_evict=20000`：超过 20k token 的工具结果写入 `<root>/large_tool_results/<tool_call_id>`，消息保留预览与路径。
- DeepAgents 在未显式提供 `general-purpose` 子代理时自动追加一个；`SubAgent.tools` 未指定会继承主代理工具。
- 当前 `langchain==1.4.10`、`langchain-core 1.7.7`、`langgraph 1.2.20`、无 `langchain-anthropic`；deepagents 0.7.43 要求 langchain≥1.5.2、core≥1.8.5、langgraph≥1.2.24、anthropic≥1.7.13。

## Goals / Non-Goals

**Goals:**

- 用 DeepAgents 做主代理规划、`write_todos` 与四个隔离子代理。
- 新增 web 子代理与 `search_5g_web`，网页结果带 URL 和 `web-` 引用。
- 保持 `additional_info`、`trace_info`、interrupt/resume、SSE 事件与主图结构不变。
- 验证依赖升级、子代理隔离、20k 落盘与 approve/reject。

**Non-Goals:**

- 不改主图结构、聊天路由、数据库、前端或库内检索逻辑。
- 不在本次升级恢复协议或前端卡片（需求中的「第 4 天」）。
- 不启用 `create_deep_agent(interrupt_on=...)`；审批继续由 `save_ops_plan` 内部 `interrupt()` 完成。
- 不新增 plan/租户字段。

## Decisions

### 1. 依赖升级

在 `agent-service` 执行：

```bash
uv add "deepagents==0.7.43"
```

由解析器把现有 `langchain==1.4.10` 升级到 ≥1.5.2，并解析 `langchain-core>=1.8.5`、`langgraph>=1.2.24`、`langchain-anthropic>=1.7.13`、`langchain-google-genai`、`langsmith`、`wcmatch`。若解析器保留旧 pin，则显式补加四个下限依赖后重新 `uv sync`。验收时用 `importlib.metadata.version` 打印 5 个包版本。

### 2. `prompts.py` 与 `AGENTS.md`

- `prompts.py` 持有 `SYSTEM_PROMPT`（从 `advisor.py` 迁入）以及四个子代理提示：`KNOWLEDGE_PROMPT`、`CATALOG_PROMPT`、`WEB_PROMPT`、`WRITER_PROMPT`。
- 主提示补：先判断是否需要规划并调用 `write_todos`；按领域委派 knowledge/catalog/web/writer；库内事实用 `[ref-xxx]`，网页事实用 `[web-xxx]`，不得混用或编造；保存方案前必须经过 `save_ops_plan` 的 interrupt。
- 仓库根 `AGENTS.md` 作为 DeepAgents memory，写项目结构、工具边界、引用规则、安全边界；不包含密钥。

### 3. `deep_ops.py`

```python
class DeepOpsState(DeepAgentState):
    additional_info: Annotated[dict[str, AdditionalInfo], merge_additional_info]
    trace_info: Annotated[dict[str, list[TraceStep]], merge_trace_info]

def build_subagents() -> list[SubAgent]:
    return [
        {"name": "knowledge", "description": ..., "system_prompt": KNOWLEDGE_PROMPT,
         "tools": [retrieve_document_chunks]},
        {"name": "catalog", ..., "tools": [query_candidate_documents]},
        {"name": "web", ..., "tools": [search_5g_web]},
        {"name": "writer", ..., "tools": []},  # 显式空列表，避免继承主代理三件套
    ]

async def init_advisor(checkpointer=None):
    model = init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        base_url=settings.llm.base_url,
        timeout=60,
        max_retries=2,
        extra_body={"thinking": {"type": "disabled"}},
    )
    backend = FilesystemBackend(
        root_dir=APP_ROOT.parent,  # 仓库根
        virtual_mode=True,
    )
    return create_deep_agent(
        model=model,
        tools=[query_candidate_documents, retrieve_document_chunks, save_ops_plan],
        system_prompt=SYSTEM_PROMPT,
        subagents=build_subagents(),
        middleware=[TodoListMiddleware()],
        memory=["/AGENTS.md"],
        backend=backend,
        permissions=[
            FilesystemPermission(
                operations=["read", "write"],
                paths=[
                    "/.env",
                    "/agent-service/.env",
                    "/.git/**",
                    "/deploy/milvus/user.yaml",
                ],
                mode="deny",
            ),
        ],
        checkpointer=checkpointer,
        context_schema=AgentContext,
        state_schema=DeepOpsState,
    )
```

- 自定义 state schema 保留 `additional_info`/`trace_info`，否则 `chat/service.py` 的 `aupdate_state` 会丢字段，导致来源与思考过程持久化回归。
- `FilesystemPermission` 拒绝敏感路径；其余仓库文件仍可读写，`virtual_mode` 阻止 `..` 与越界绝对路径。
- 不传 `interrupt_on`，审批仍由工具内部 `interrupt()` 触发。
- `general-purpose` 不显式写入；DeepAgents 自动追加，任务工具说明中会列出它。

### 4. `search_5g_web`

在 `tools.py` 新增：

```python
@tool
async def search_5g_web(query: str, top_k: int = 5) -> str:
    """检索最新网页资料；结果使用 [web-xxxx-001] 引用。"""
    try:
        async with httpx.AsyncClient(
            base_url=settings.llm.base_url,
            timeout=settings.rag.retrieve_timeout,
        ) as client:
            response = await client.post(
                "/v1/tools/search",
                headers={"Authorization": f"Bearer {settings.llm.api_key}"},
                json={"query": query, "max_results": top_k},
            )
            response.raise_for_status()
            payload = response.json()
    except Exception:
        logger.exception("联网检索失败")
        return json.dumps({"error": "联网检索暂时不可用，请稍后重试。"}, ensure_ascii=False)
    ...
```

- 兼容 `results`/`data`/`items`/`web_pages` 容器，URL 取 `url`/`link`，正文取 `content`/`snippet`/`text`。
- 每条结果生成 `web-{uuid4().hex[:6]}-{index:03d}`，输出 JSON 包含 `title`、`url`、`content`、`ref`。
- 该工具只加入 `web` 子代理的 `tools`，不进入主代理或其他子代理。
- 不写 `additional_info`：网页来源只进入模型上下文与最终文本引用，避免前端来源抽屉需要新的数据结构。

### 5. `advisor.py` 转发

`advisor.py` 只保留：

```python
from app.agents.deep_ops import init_advisor

__all__ = ["init_advisor"]
```

`main.py` 与 `orchestrator.py` 的导入保持不变。`test_resilience.py` 中针对 `advisor.init_chat_model`/`create_agent` 的参数测试改为针对 `deep_ops.init_chat_model`/`create_deep_agent`。

### 6. Todo、20k 落盘与审批

- `TodoListMiddleware` 提供 `write_todos`；其工具调用会走现有 `tools` 流并出现在 trace 中，前端无需改动即可看到工具步骤。
- `FilesystemMiddleware` 默认阈值 20000 token；大结果写入仓库根的 `large_tool_results/`，消息保留路径/预览。测试使用临时 backend root，避免污染仓库；生产运行产生的文件由运维清理。
- `save_ops_plan` 未改名；其内部 `interrupt()` 由 DeepAgents 的 checkpointer 持久化，`/chat` 仍通过 `Command(resume=request.decision)` 恢复。DeepAgents 不启用 `interrupt_on`。

### 7. 测试

- `tests/test_deep_agent.py`：
  - 打印并断言 5 个包版本；
  - `build_subagents()` 的名称/工具隔离，writer 的 `tools` 为空；
  - 用 `SubAgentMiddleware`/任务工具说明验证 4 个业务子代理 + `general-purpose`；
  - `search_5g_web` 正常返回 URL/`web-` 引用，断网返回 `error`；
  - 提示词包含 `[ref-` 与 `[web-` 分离要求；
  - `retrieve_document_chunks` 的 `additional_info` 事件不回归；
  - 捕获 `create_deep_agent` 参数，断言 `TodoListMiddleware`、`memory`、`backend`、`permissions`、`state_schema`；
  - 用临时 `FilesystemBackend` 构造 >20k token 工具结果，验证 `large_tool_results/` 落盘；
  - 用 fake graph/stream 验证 `/chat` 的 interrupt 转发与 approve/reject 恢复路径。
- 现有 `test_resilience.py` 调整 advisor 参数测试；其余测试保持通过。

## Risks / Trade-offs

- [仓库根 backend 暴露敏感文件] → 已加 deny 规则；仍建议运维定期检查权限规则。
- [20k 落盘文件写入仓库根] → 测试使用临时 root；生产产生的 `large_tool_results/` 不提交，由运维清理。
- [依赖大版本升级可能破坏现有 Agent/SSE 行为] → 全量 pytest + 检索评测门禁；必要时逐个修复兼容点。
- [general-purpose 继承主代理工具] → 这是 DeepAgents 默认行为；业务子代理已显式隔离，general-purpose 仅作为通用兜底。
- [web 搜索响应结构可能与预期不同] → 兼容多种容器/字段；异常统一返回 error。
- [`interrupt_on` 不启用] → 仅依赖工具内部 `interrupt()`；若未来需要文件写入审批，再单独设计。
- [DeepOpsState 与 TodoListMiddleware 状态合并] → 使用 `DeepAgentState` 子类并让 middleware 合并 schema；测试覆盖。

## Migration Plan

- 无数据库/索引迁移。
- 依赖升级需要重新 `uv sync`；旧 lock 回滚即可。
- 回滚：恢复 `advisor.py`、删除 `deep_ops.py`/`prompts.py`/`AGENTS.md`/`search_5g_web` 与测试，恢复 `pyproject.toml`/`uv.lock`。
