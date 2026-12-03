# Proposal

## Why

用户经常在一句话里同时问多个概念（例如“常见原因；排查顺序；恢复条件”），当前 `ParentChunkRetriever.retrieve` 把整句作为一个 query，top-5 容易被其中一个概念占满，其他概念的 gold 被挤出。已验证：4 道跨文档多概念题中，单 query 基线在 `mc002` 漏掉“消防季度检查”概念。需要按概念拆分、并发检索并保证每个概念至少一条进入 top-k。

## What Changes

- 新增 `app/rag/query_concepts.py`：
  - 按 `；`、`;`、`，`、`,`、`/`、`／` 拆分；
  - 片段去掉首尾空白后长度必须 ≥2 字，且不以“这”开头；
  - 过滤后少于 2 个片段则不拆；多于 8 个片段则放弃拆分；
  - 返回用于检索的概念片段列表；不拆分时返回原 query。
- `ParentChunkRetriever` 新增 `retrieve_multi_concept`：
  - 每个概念片段各自检索，`asyncio.gather` 并发执行；
  - 按 `(doc_id, parent_id)` 去重合并；
  - 候选池并发交错取样并设置上限，避免前几个概念占满；
  - 用**原 query** 对合并候选统一重排；重排不可用时保持合并顺序；
  - 最终 top-k 优先为每个有结果的概念保留至少 1 条，再按重排顺序补足；
  - 为最终结果写入单调递减的排序分，保证装配阶段不会打乱保底顺序。
- `retrieve_assembled` 默认走多概念路径（工具调用自动生效）；单 query 的 `retrieve` 行为与返回值保持不变。
- 并发工具调用：
  - 同一 assistant 消息中的多个检索 tool_calls 由 LangGraph `ToolNode` 的 `asyncio.gather` 并发执行；本次确保检索工具与共享 retriever 在该路径下并发安全；
  - 多概念子查询同样并发执行，并新增测试证明至少两个检索调用时间重叠；
  - 不改 agent 工厂或提示词（超出本次文件范围）。
- `eval/run_baseline.py`：
  - 新增 `--concept-eval` 模式，内置 4 道多概念验收题与每个概念的 gold（题目用 `；` 分隔，确保拆分结果与概念一一对应）；
  - 同一批题分别跑单 query 与多概念，记录每个概念的覆盖情况、缺失概念、耗时；
  - 两种模式均记录 P90 延迟；标准 40 题评测的 summary 也增加 P90；
  - 现有 40 题门禁路径与 D1 比对逻辑不变，`--concept-eval` 不影响提交钩子。
- 不改索引、不改 HTTP 接口、不改 `eval/questions.json` / `baseline.json` / `cross_doc_questions.json`。

## Capabilities

### New Capabilities

- `multi-concept-retrieval`: 查询概念拆分、并发子查询、去重合并、概念保底 top-k、原 query 统一重排与并发工具调用。

### Modified Capabilities

无。单 query 的 `retrieval-fusion` / `retrieval-assembly` 行为不变；新增路径只在多概念模式下生效。

## Impact

- 代码：`agent-service/app/rag/query_concepts.py`（新增）、`app/rag/retriever.py`、`eval/run_baseline.py`、`agent-service/tests/`。
- 工具链：`retrieve_assembled` 默认多概念后，检索工具在复杂问题下会发起多次并发子查询；首次检索仍承担既有的模型加载延迟。
- 评测：新增 `--concept-eval` 与 `eval/multi_concept_last_run.json`（运行时生成，不纳入基线）；标准 40 题评测结果结构只增加 P90 字段。
- 验收：4 道多概念题每题每个概念的 gold 都进入 top-k；单 query 基线至少 1 题漏概念；记录单/多模式的 P90；现有测试与 40 题门禁通过。

## 验收口径

- `python eval/run_baseline.py --concept-eval`：
  - 4 道题的 `multi.missing` 均为空；
  - `single_missed_cases ≥ 1`（已用当前索引预验证：`mc002` 漏“消防季度检查”gold）；
  - 输出 `p90_ms.single` 与 `p90_ms.multi`。
- 现有 `pytest` 与标准 `run_baseline.py`（function 模式 D1 一致）保持通过。
- 同一 `tool_calls` 中两个检索工具调用的并发测试显示最大并发数 ≥2。
