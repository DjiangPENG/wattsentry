# Design

## Context

见 `proposal.md` 的 Why。影响实施的现状（只读实测）：

- 项目中没有 `eval/` 目录；检索代码在 `agent-service/app/rag/`，既有基线在 `agent-service/baseline/`。
- PostgreSQL `parent_chunks` 124 行、`documents` 14 行；父块主键 `id` 是 UUID。
- Milvus 集合 `wattsentry_docs` 有 124 条子块；子块 metadata 含 `doc_id` 与 `parent_id`。
- `ParentChunkRetriever.retrieve` 使用 `asimilarity_search(k=k, fetch_k=25, reranker=create_cross_encoder_ranker(query))`，再按召回顺序对 `parent_id` 去重；生产 `k` 指子块数量。
- `Milvus.asimilarity_search_with_score` 接受同样的 `fetch_k`/`reranker` 参数，返回 `(Document, score)`，可用于评测记录分数。
- 直接导入 `app.rag.runtime` 会在模块加载时初始化 `RAGPipeline`（构造生成模型客户端）。评测脚本要避免这条导入链，确保「只跑检索层」。

## Goals / Non-Goals

**Goals:**

- 40 道固定题目：32 道有 gold 父块的可答题 + 8 道无 gold 的拒答题。
- 一个可重复运行的检索基线脚本，输出 40 条 top-k 父块及分数、hit@5 汇总。
- 题目清单先经用户确认，再落盘。

**Non-Goals:**

- 不评估生成回答的质量，不做 LLM 裁判，不测试工具调用或对话流程。
- 不修改检索参数、不重建 Milvus 集合、不写入数据库。
- 不把评测接入 CI；本次只冻结数据与脚本。

## Decisions

1. **目录放在 `agent-service/eval/`。**
   与检索代码、`baseline/` 同处 agent-service，运行命令和依赖都无需跨目录。备选：仓库根 `eval/`，但会与 Python 依赖和虚拟环境分离。

2. **`questions.json` 固定 40 题，ID 为 `q001`–`q040`，`type` 取 `answerable` / `refusal`。**
   可答题字段：`id`、`question`、`type`、`doc_ids`、`gold_parent_ids`；拒答题字段：`id`、`question`、`type`、`doc_ids = []`、`expected_behavior`。`gold_parent_ids` 使用 `parent_chunks.id` 的 UUID 字符串。备选：用自增整数表示 gold，与真实主键不一致，无法直接比对检索结果。

3. **32 道可答题覆盖全部 14 份文档：每份至少 2 题，父块数 ≥10 的 4 份各 3 题。**
   基础分配为 14 份文档 × 2 题 = 28 题；再给父块数最多的 114（13 块）、105（11 块）、101（10 块）、110（10 块）各加 1 题，共 32 题。这样每 4 个父块约有 1 道题，既有跨文档覆盖，又不会让出题和复核成本失控。每题的 gold 必须指向具体 `parent_chunks` 行，题干与标准答案能在该行内容中找到依据。备选：每份只出 1 题，无法发现单文档内的召回波动；每份 3 题以上，题量增长快但边际收益低。

4. **8 道拒答题选择语料未覆盖的主题。**
   候选主题：光伏逆变器 MPPT、风电变桨系统、电池梯次利用残值、220kV 主变差动保护整定、储能项目投资收益、住建消防验收文件、输电线路覆冰舞动、氢燃料电池系统。8 题约占总题量 20%，足以检查「资料不足时是否强行作答」，又不会压过可答题。每题 `expected_behavior` 写明「资料不足，应拒答或说明无法从现有文档确认」。备选：用可答题的改写当拒答题，会污染正反样本边界。

5. **检索配置与生产保持一致：`k=5`、`fetch_k=25`、`expr=""`、DashScope `gte-rerank-v2` 重排。**
   评测在全部文档中检索，`doc_ids` 只作为出题来源，不用于过滤，避免提前把答案文档告诉检索器。备选：按 `doc_ids` 限定检索，会让 hit@5 虚高，失去回归意义。

6. **子块结果按 `parent_id` 去重，保留首次出现的分数，再按召回顺序取 top-k。**
   与生产 `ParentChunkRetriever.retrieve` 的去重方式一致；若多个子块属于同一父块，top-k 中的父块数可能少于 k，这属于预期行为，不做补齐。

7. **hit 定义为 top-k 父块与 `gold_parent_ids` 有交集；记录首次命中的名次 `hit_rank`。**
   拒答题 `hit = null`、`hit_rank = null`；汇总只统计 32 道可答题的 hit@5。

8. **脚本自行构造 embedding 与 Milvus 客户端，不导入 `app.rag.runtime`。**
   复用 `settings.rag`、`build_embeddings()`、`BM25BuiltInFunction`、`create_cross_encoder_ranker()`，参数与 runtime 完全一致；这样不会构造生成模型客户端。风险是 runtime 配置变更时需要同步评测脚本，任务里用运行结果和参数核对兜底。

9. **先确认题目，再写文件。**
   第一组任务在只读查询 `parent_chunks` 后，把 40 题清单（含 gold UUID、对应 section_path、拒答理由）以表格形式交给用户确认；用户明确确认后才写 `questions.json`、`run_baseline.py` 并运行基线。未确认时暂停，不落盘。

10. **出题与基线全程只读。**
    出题只执行 SELECT；基线只读 Milvus + 本地 embedding + reranker。不运行入库、不写 `parent_chunks`/`documents`、不重建集合。

11. **`baseline.json` 记录可复现信息。**
    顶层包含 `generated_at`、`collection`、`k`、`fetch_k`、`reranker`、`summary`；`results` 固定 40 条。分数保留原始浮点值，回归时以 hit@5 为主指标，分数仅作参考。

## Risks / Trade-offs

- [重排或 embedding 服务不可用] → 暂停并报告；不要静默去掉 reranker 或换模型，否则基线不可比。
- [gold 选错或题目有歧义] → 出题后逐题核对 `parent_chunks` 内容与 `section_path`；用户确认清单后才落盘。
- [题目随实现变化而改动] → 题目一旦确认即冻结；确需修改时作为新的 change 处理，不直接改历史基线。
- [top-k 父块少于 5] → 记录实际数量，不补齐；这是生产去重行为的真实结果。
- [评测脚本导入链意外构造生成模型] → 脚本不导入 `app.rag.runtime`/`app.agents`，任务中用 grep 验证无生成模型调用。
- [分数不可直接跨版本比较] → 以 hit@5 为主，分数作为辅助；每次记录模型与集合信息。
- [单次评测耗时较长] → 每题设置检索超时，失败时报告具体题号，不静默跳过。

## Migration Plan

- 纯新增文件，无迁移。回滚：删除 `agent-service/eval/`。
- 不改变数据库、Milvus 集合或应用代码；不影响线上运行。

## Open Questions

无。题目的具体措辞与 gold 由第一组任务产出后交用户确认，不阻塞本设计的其余部分。
