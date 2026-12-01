# Proposal

## Why

当前工具描述写的是“查询指定储能运维文档”，系统提示也要求“检索对应文档”，模型倾向于先挑一份文档或向用户索要文档 ID，导致跨多份文档才能回答的问题只命中单份资料。检索层本身已支持 `doc_id=0` 时跨全部文档检索，缺的只是让 Agent 默认走这条路径。

## What Changes

- `agent-service/app/agents/tools.py`：改写 `retrieve_document_chunks` 的工具描述与 `doc_id` 参数说明——默认不传 `doc_id`（等价于 `0`）表示跨全部文档检索；只有在用户明确点名某份文档时才传入该文档 ID；明确“不要为确定 doc_id 而先向用户追问”。
- `agent-service/app/agents/advisor.py`：改写 `SYSTEM_PROMPT` 的检索规则——用户未指定文档时直接跨文档检索；用户点名文档时只在该文档内检索；允许并鼓励答案引用来自多份文档；保留现有引用标注、安全边界与语气要求。
- 新增 `agent-service/eval/cross_doc_questions.json`：4 道跨文档验收题，每题给出期望覆盖的至少两份文档，用于人工/脚本验收，不改动现有 40 题基线 `eval/questions.json` 与 `eval/baseline.json`。
- 不修改检索代码（`app/rag/`）、接口、数据库、Milvus 集合与提交门禁。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `storage-ops-advisor`: 「基于文档回答」增加跨文档默认检索的约束——未指定文档时必须在全部文档中检索，仅点名文档时限定范围，且回答可引用多份文档。

## Impact

- 修改：`agent-service/app/agents/tools.py`（仅工具描述）、`agent-service/app/agents/advisor.py`（仅系统提示）。
- 新增：`agent-service/eval/cross_doc_questions.json`（4 题验收夹具）。
- 不影响：`app/rag/retriever.py` 的 `doc_id=0` 跨文档行为、HTTP 接口、数据库结构、Milvus 集合、40 题检索评测基线与提交门禁。
- 已知：用户需求中的 `rano_advisor.py` 已改名为 `advisor.py`，仓库仅存旧 `rano_advisor.cpython-314.pyc`；本次改 `advisor.py`。

## 验收口径

- `cross_doc_questions.json` 中 4 道题在 `doc_id=0` 检索下，每题返回的父块至少来自两份不同文档。
- 在对话页逐题提问（不指定文档），回答的引用来源覆盖至少两份文档；点名某份文档提问时，引用只来自该文档。
- `cd agent-service && .venv/bin/python -X utf8 -m pytest -q` 仍为 `77 passed`。
- `openspec validate 006-cross-doc --strict` 通过。
