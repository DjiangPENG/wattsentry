# WattSentry Agent 记忆

## 项目结构

- `frontend/`：React 18 + TypeScript + Vite + Ant Design。
- `agent-service/`：FastAPI + LangGraph/LangChain 后端；入口 `app/main.py`，端口 8300。
- `agent-service/app/agents/`：意图路由、运维方案 Agent、工具与提示词。
- `agent-service/app/rag/`：Milvus 检索、融合、装配；集合 `wattsentry_docs`。
- `openspec/`：变更规划与规范；`agent-service/eval/`：检索评测。

## 工具边界

- `retrieve_document_chunks`：库内文档检索，返回 `ref-xxxx-001` 引用，并推送 `additional_info` 来源事件。
- `query_candidate_documents`：按类型查询候选文档，只返回文档元信息。
- `save_ops_plan`：保存运维方案；内部 `interrupt()` 等待用户审批，确认前不得声称已保存。
- `search_5g_web`：DeepSeek 联网搜索，返回带 URL 的 `web-xxxx-001` 引用；仅 web 子代理可用。
- 文件工具：backend 根为仓库根；`.env`、`.git` 等敏感路径已被拒绝。

## 子代理

- `knowledge`：库内检索。
- `catalog`：候选文档。
- `web`：联网检索。
- `writer`：基于上游证据写作。
- `general-purpose`：由 DeepAgents 自动提供的通用兜底。

## 引用规则

- 库内事实使用 `[ref-xxxx-001]`，网页事实使用 `[web-xxxx-001]`，两类不得混用或编造。
- 每个事实陈述紧跟对应引用；无证据的内容不得写成事实。
- 安全边界与通用操作提醒不需要引用。

## 安全与运行

- 涉及高压、消防联动、热失控、保护定值变更时，先提示停机、隔离与持证人员按现场规程执行。
- 不生成可直接执行的操作票，不下发控制指令。
- 后端启动：`cd agent-service && .venv/bin/python -X utf8 -m app.main`。
- 测试：`cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。
- 不改写 `.env`，不读取或输出密钥；不重灌 Milvus 集合。
