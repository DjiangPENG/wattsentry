# Design

## Context

动机见 `proposal.md`。可引用的现状：

- `agent-service/app/main.py` 使用 FastAPI，lifespan 初始化 checkpointer 与 orchestrator，并注册 auth/document/chat_thread/chat/profile 路由。
- `agent-service/app/agents/orchestrator.py` 使用 LangGraph `StateGraph`，节点包括 route、clarify、chitchat、recommendation_plan、ticket、human_handoff、fallback；编译时注入 `AsyncPostgresSaver`。
- `agent-service/app/rag/runtime.py` 使用 Milvus 的 `BM25BuiltInFunction` 与 `vector_field=["dense", "sparse"]`。
- `agent-service/app/rag/retriever.py` 分别做 dense/sparse 召回并做 RRF 融合。
- PostgreSQL 表覆盖 users、auth_email_tokens、chat_threads、documents、ops_plans、ops_plan_items。
- `README.md` 与 `CLAUDE.md` 记录了 4GB 显存下 Embedding 走 CPU 的约束；设备与模型分别由 `RAG_EMBEDDING_DEVICE`、`RAG_EMBEDDING_MODEL` 控制。

## Goals / Non-Goals

**Goals:**

- 三个问题都能在 1–2 分钟内口述清楚，同时保留可核查的文件依据。
- 每个决策都有可执行的回滚或替代路径，并说明成本。

**Non-Goals:**

- 不做新的技术选型或性能测试。
- 不修改代码、配置或数据。
- 不重复 020 design 的 compose 细节，只在相关处引用。

## Decisions

1. **统一四段结构**：选择、依据、代价与风险、回滚或替代。开头增加一句话结论与总览表，便于面试口述。
2. **依据必须可定位**：引用具体文件与符号（如 `orchestrator.py` 的 StateGraph、`runtime.py` 的 BM25 字段），不写泛泛的“因为主流”。
3. **回滚要诚实**：FastAPI 可保留、LangGraph 替换成本高；Milvus 故障优先恢复卷而不是重建集合；Embedding 改设备不需要重新入库，换模型才需要。
4. **只写变量名**：涉及 `.env` 的内容只出现 `RAG_EMBEDDING_DEVICE`、`RAG_RRF_SPARSE_ENABLED`、`HF_ENDPOINT` 等变量名，不写实际值。

## Risks / Trade-offs

- [代码演进后文档过期] → 依据写成文件与符号，评审时容易复查；后续改动相关模块时同步更新。
- [回滚描述过度乐观] → 明确区分“恢复卷/改配置”的低成本回滚与“替换框架/迁移存储”的高成本替代。
- [决策记录变成技术炫耀] → 每个问题都落到当前项目约束与代价，不展开通用架构科普。
