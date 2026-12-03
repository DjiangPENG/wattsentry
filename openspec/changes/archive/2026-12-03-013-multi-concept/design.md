# Design

## Context

- `ParentChunkRetriever.retrieve` 把整个 query 交给 function 或 rrf 路径，取回 top-k；`retrieve_assembled` 在此基础上装配给工具。没有按概念拆分的能力。
- 已用当前索引验证：4 道跨文档多概念题在单 query 下，`mc002` 漏掉“消防季度检查”gold；把 10 个概念片段分别检索时，10 个 gold 都在各自第 1 名。说明拆分检索可解决该问题。
- LangGraph `ToolNode._afunc` 已对同一消息的多个 tool_calls 使用 `asyncio.gather`；本次不改 agent 工厂，只保证检索工具和共享 retriever 在该路径下并发安全，并用测试证明。
- 现有 40 题评测与提交钩子使用 `eval/run_baseline.py` 的标准模式，必须保持 function 模式 D1 一致。
- `cross_doc_questions.json` 是 4 道跨文档验收题，但用“？”和“，”组织，不适合按概念直接拆分；本次在 `run_baseline.py` 内用“；”重述同样的 4 个场景，并绑定概念 gold。

## Goals / Non-Goals

**Goals:**

- 一句话中的多个概念各自取证，并保证每个概念的 gold 能进入 top-k。
- 子查询与同轮多个检索工具调用都并发执行。
- 单 query 路径、现有 40 题门禁与 D1 基线不受影响。
- 记录单/多模式的 P90 延迟，提供可复现的 4 题验收。

**Non-Goals:**

- 不改索引、Milvus 集合、Postgres 表或 HTTP 接口。
- 不改 `questions.json`、`baseline.json`、`cross_doc_questions.json`。
- 不引入新的模型服务或重排依赖；复用现有 `rerank_candidates` 与配置。
- 不改 agent 工厂或系统提示词。

## Decisions

### 1. 拆分为独立纯函数模块

`app/rag/query_concepts.py` 只做字符串处理：

```python
SPLIT_PATTERN = re.compile(r"[；;，,/／]")
MAX_CONCEPTS = 8
MIN_CONCEPT_CHARS = 2

def split_query_concepts(query: str) -> list[str]:
    ...
```

规则严格按需求：去空白、长度 ≥2、不以“这”开头；过滤后 `<2` 或 `>8` 时返回 `[query.strip()]`（空 query 返回 `[]`）。不拆分时由调用方走原 `retrieve`，保证单 query 结果不变。

选择纯函数而不是在 retriever 内联：便于单测覆盖所有边界，也便于评测脚本复用同一拆分结果。

### 2. `retrieve_multi_concept` 的流程

在 `ParentChunkRetriever` 新增：

1. `concepts = split_query_concepts(query)`；若不足 2 个，直接 `return await self.retrieve(query, k, doc_id, ...)`。
2. 对每个概念并发调用 `self.retrieve(concept, k, doc_id, ...)`，保留原有的 `fusion`、召回条数、权重、重排参数。`asyncio.gather(..., return_exceptions=True)`。
3. 单概念异常记录 warning 并跳过；全部失败时抛出第一个异常。
4. 按 `(doc_id, str(chunk.id))` 去重；记录每个概念自己的 key 列表，用于保底。
5. 候选池按“每个概念的第 1 条、第 2 条……”交错合并，截断到 `MAX_CANDIDATE_POOL = 40`。交错而不是按概念拼接，避免前几个概念占满上限。
6. 把合并候选转成 `FusedCandidate`（`text=chunk.content`，保留 `rrf_channels`/`rrf_score`），以**原 query** 调用 `rerank_candidates`；关闭/失败时该函数返回原顺序。
7. 保底选择：按概念顺序，若该概念还没有结果入选，则从统一重排结果中选该概念排名最高且未入选的候选；然后按统一重排顺序补足到 `k`。
8. 为最终结果写入单调递减的 `rrf_score`（`len(final) - rank`），因为 `assemble_chunks` 在全部 chunk 都有 `rrf_score` 时会按分数重排；这样装配顺序与保底 top-k 一致。仅影响装配排序，不改变检索语义。
9. 返回 `FusionResults`，聚合 `fallback`；`failed_channel` 使用第一个失败概念的标识。

每个概念每次取 `k` 条，最多 8 个概念即 40 条，正好等于候选池上限；k 更大时仍截断到 40，交错保证每个概念在截断前至少贡献 1 条。

### 3. 工具路径默认启用，单 query API 不变

`retrieve_assembled` 增加 `multi_concept: bool = True`，内部选择 `retrieve_multi_concept` 或 `retrieve`。检索工具现有调用不传该参数，因此生产路径自动获得多概念能力；评测与其它调用方仍可使用 `retrieve` 保持单 query 行为。

不给 `retrieve` 增加默认开启的拆分行为：标准 40 题门禁与 D1 严格比对依赖原路径，显式分离能避免回归。

### 4. 并发工具调用

LangGraph `ToolNode` 已用 `asyncio.gather` 并发执行同一消息的多个 tool_calls；`get_rag()` 的双检锁只在首次初始化时持有，之后并发调用直接进入 retriever。`ParentChunkRetriever` 除只读的 `_vector_store` 外没有共享可变状态，多概念子查询也只读取该 store。

因此本次不新增运行时锁或线程池，而是用两类测试固定行为：

- 直接并发调用 `retrieve_document_chunks.ainvoke` 两次，Fake retriever 记录活动调用数，断言最大并发 ≥2；
- 用 `ToolNode` 承载两个假检索 tool_calls，断言同一消息内的两个调用执行区间重叠。

若未来引入有状态缓存，必须重新评估这两条测试。

### 5. 评测脚本

在 `eval/run_baseline.py` 增加：

- `MULTI_CONCEPT_CASES`：4 道题，题目用 `；` 分隔，概念 gold 如下：
  - `mc001`：q004（原因）、q011（排查顺序）、q010（恢复条件）；
  - `mc002`：q016（温度/气体判据）、q021（消防季度检查）、q023（可燃气体月度检查）；
  - `mc003`：q017（月度巡检压差）、q009（B-201 阈值）；
  - `mc004`：doc 106 功率因数考核段、q006（EMS 功率因数范围）。
- `--concept-eval`：对每个 case 分别跑单 query 与 `retrieve_multi_concept`；记录每个概念是否命中、缺失概念、耗时。
- P90：最近秩法 `sorted(values)[ceil(0.9*n)-1]`；单/多模式分别记录。标准 40 题 summary 也增加 `p90_ms`。
- 输出：默认写 `eval/multi_concept_last_run.json`（运行时生成，不提交为基线）；控制台打印每题覆盖与 P90。
- 退出码：多概念模式任一概念未覆盖返回 1；单 query 没有任何一题漏概念也返回 1（验收要求基线至少漏 1 题）。
- `--concept-eval` 为显式开关，标准 40 题路径、D1 比对、提交钩子行为不变。

`mc002` 的单 query 漏概念已用当前索引预验证；10 个概念片段单独检索时 gold 均为第 1 名，因此验收可达成。

## Risks / Trade-offs

- [多概念会放大检索次数与延迟] → 子查询并发，且候选池截断到 40；P90 记录用于观察成本。
- [统一重排增加一次外部调用] → 复用现有 `rerank_candidates`，关闭/失败自动退回合并顺序，不阻塞检索。
- [保底结果可能挤掉更相关的候选] → 保底只占每个概念 1 条，其余按统一重排补足；k 小于概念数时按概念顺序尽力覆盖。
- [装配按 `rrf_score` 重排打乱保底] → 最终结果写入单调递减的排序分，使装配顺序与 top-k 一致。
- [评测 gold 写死在脚本中] → gold 来自现有 40 题与当前索引，属于验收夹具；若文档重建需同步更新，任务中注明。
- [ToolNode 并发属于框架行为] → 用测试锁定；若框架升级改变行为，测试会失败提醒。

## Migration Plan

- 无索引、数据库或接口迁移。
- 工具默认多概念后，复杂问题会发起多次并发子查询；单概念问题仍走原路径。
- 回滚：还原 `retriever.py` 的 `retrieve_assembled` 默认值并删除 `query_concepts.py` 与新增测试即可；评测脚本的 `--concept-eval` 为独立开关，可保留或删除。
