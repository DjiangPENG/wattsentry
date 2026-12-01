# Design

## Context

- 检索层 `ParentChunkRetriever.retrieve` 已把 `doc_id=0` 处理为跨全部文档检索（`expr=""`），`retrieve_document_chunks` 的签名也是 `doc_id: int = 0`。见 [tools.py](../../../agent-service/app/agents/tools.py) 与 [retriever.py](../../../agent-service/app/rag/retriever.py)。
- `doc_id` 完全由 Agent 在工具调用中决定；前端与 Chat 服务不向 Agent 传入文档上下文。
- 当前提示把检索描述成“查询指定文档”和“检索对应文档”，倾向单文档；这是跨文档失效的直接原因。动机见 proposal.md。

## Goals / Non-Goals

**Goals:**

- 让“未点名文档 → 跨全部文档检索”成为 Agent 的默认行为，同时保留“点名文档 → 只查该文档”的能力。
- 用最小改动（两份提示/描述）达成，行为可由 4 道跨文档题验收。

**Non-Goals:**

- 不修改检索算法、`doc_id` 语义、HTTP 接口或数据库结构。
- 不改动现有 40 题评测基线与提交门禁。
- 不新增“实体消歧/文档自动路由”逻辑（由模型根据提示判断）。

## Decisions

1. **只改提示，不改检索代码。**
   原因：跨文档能力已在 `retriever` 中存在，改代码会扩大影响面并可能触发评测门禁。备选“强制所有查询 `doc_id=0`”被否——会丢失点名文档时的限定能力。

2. **保留 `doc_id` 参数，改为“可选范围”语义。**
   工具描述明确：未指定文档时省略 `doc_id`（默认 0，跨全部文档）；用户点名文档时才传该文档 ID。备选“删除参数、另开跨文档工具”被否——会改变工具接口并增加模型选择成本。

3. **系统提示增加三条硬规则。**
   - 用户未点名文档时不限定 `doc_id`，且不得先追问文档 ID；
   - 用户点名文档时只在该文档内检索；
   - 多文档内容按事实分别引用，允许来源覆盖多份文档。
   同时保留现有引用格式、安全边界与语气段落，只替换检索相关句子。

4. **验收夹具独立于 40 题基线。**
   新增 `agent-service/eval/cross_doc_questions.json`（4 题 + 每题期望的至少两份文档），避免改动 `eval/questions.json` 的 32 可答/8 拒答计数与 `baseline.json`。

## Risks / Trade-offs

- [模型仍可能先调用 `query_candidate_documents` 猜一份文档再检索] → 工具描述与系统提示都写明“不要为确定 doc_id 追问/猜测”；验收题覆盖推荐/故障等多种问法。
- [跨全部文档可能召回噪声] → 查询仍要求带型号、告警码或工况；Milvus 侧已有重排。
- [提示过长稀释规则] → 只替换检索相关段落，不整篇重写，保持原有结构与字数。
- [文件名不一致：需求写 `rano_advisor.py`] → 以仓库实际 `advisor.py` 为准，旧 `.pyc` 不参与运行。

## Migration Plan

- 无数据库/接口迁移。
- 回滚：还原 `tools.py` 与 `advisor.py` 两处文本，删除 `cross_doc_questions.json`。
