# Tasks

## 1. 工具描述：跨文档为默认

- [x] 1.1 改写 `agent-service/app/agents/tools.py` 中 `retrieve_document_chunks` 的 docstring：说明默认不传 `doc_id`（等价于 `0`）时跨全部文档检索；只有用户明确点名某份文档时才传该文档 ID；明确不要为确定 `doc_id` 而先向用户追问。验证：`grep` 能命中“全部文档”“点名”“不要……追问”等表述；函数签名与检索调用逻辑未变（`git diff` 只涉及 docstring）
- [x] 1.2 确认 `doc_id` 参数说明与默认值一致（默认 `0`、未指定即全库），且未改动 `query_candidate_documents`、`save_ops_plan`。验证：`git diff agent-service/app/agents/tools.py` 的改动只落在 `retrieve_document_chunks` 的描述文本

## 2. 系统提示：检索范围规则

- [x] 2.1 改写 `agent-service/app/agents/advisor.py` 的 `SYSTEM_PROMPT` 检索相关条目：用户未点名文档时不限定 `doc_id` 并直接检索，不得先追问文档 ID；点名文档时只在该文档内检索；允许回答引用多份文档并按事实分别标注 `[ref-xxx]`。验证：`grep` 能命中三条规则；`SYSTEM_PROMPT` 仍保留引用标注、安全边界、语气三段
- [x] 2.2 确认提示未弱化既有约束：仍要求“只依据检索结果回答、不得编造”、引用标记逐字使用 JSON key。验证：逐条比对新旧 `SYSTEM_PROMPT`，原有安全与引用措辞仍在

## 3. 跨文档验收夹具

- [x] 3.1 新增 `agent-service/eval/cross_doc_questions.json`，包含 4 道跨文档题与每题期望覆盖的至少两份文档：
  - PCS E-021 过温降额的常见原因、现场排查顺序与恢复条件（期望覆盖 102、105）
  - 热失控早期预警判据与消防联动、灭火系统未启动时的处置（期望覆盖 107、110）
  - 电池簇月度巡检项目与 B-201 簇间压差过大的触发阈值和处理（期望覆盖 108、104）
  - 并网点功率因数考核低于 0.95 时的排查步骤与 EMS 功率因数控制范围（期望覆盖 106、103）
  验证：JSON 可解析、恰好 4 题、每题 `expected_doc_ids` 至少两项，且 `doc_id` 都存在于 `01-init-schema.sql`/`02-seed-documents.sql` 的 101–114 范围
- [x] 3.2 只读验证检索层跨文档召回：对 4 道题以 `doc_id=0` 调用 `ParentChunkRetriever.retrieve`，统计返回父块的 `doc_id` 去重数。验证：每题去重文档数 ≥ 2，并记录每题命中的 `doc_id` 集合；全程不写数据库、不改 Milvus

## 4. 集成验收

- [x] 4.1 在对话页逐题提问（不指定文档），确认回答引用来源覆盖至少两份文档；再就其中一题点名某份文档提问，确认引用只来自该文档。验证：保存 4 题的引用来源 `doc_id` 集合与点名题的单一来源记录
- [x] 4.2 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：输出 `77 passed`
- [x] 4.3 运行 `openspec validate 006-cross-doc --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- `cross_doc_questions.json` 是否提交、以及对话页验收记录是否留存，由用户单独确认。
