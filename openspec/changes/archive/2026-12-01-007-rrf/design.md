# Design

## Context

- [retriever.py](../../../agent-service/app/rag/retriever.py) 当前调用 `Milvus.asimilarity_search(k, fetch_k=25, expr, reranker=...)`：dense 与 BM25 由 Milvus 内部混合召回，再经 `gte-rerank-v2` 重排，结果不含通道信息。
- 集合 `wattsentry_docs` 字段为 `text`、`pk`、`dense`(L2/AUTOINDEX)、`sparse`(BM25/AUTOINDEX)、`doc_id`、`parent_id`；多向量 wrapper 的单通道搜索接口受限，两路召回需直接走底层 `aclient.search`。
- `eval/baseline.json`（D1）是 function 模式的 40 题结果，32 道可答题 hit@5=32/32。动机见 proposal.md。

## Goals / Non-Goals

**Goals:**

- 两路独立召回、父块折叠、加权 RRF、通道开关/权重、失败回退、可选重排与参数优先级全部可观察、可测试。
- 默认行为与评测结果不回归。

**Non-Goals:**

- 不修改 Milvus 集合、索引、父块表或 HTTP/工具接口。
- 不新增第三方依赖；不改变生产默认检索路径（仍为 function）。
- 不做查询改写、多向量或多集合召回。

## Decisions

1. **召回拆成两个方法，各自只查本路。**
   `recall_dense(query, limit, expr)` 用嵌入向量查 `anns_field="dense"`；`recall_sparse(query, limit, expr)` 用原始 query 查 `anns_field="sparse"`。两者都不传 reranker，`limit` 读 `settings.rag.recall_k["dense"|"sparse"]`（默认 30），`expr` 原样传入 `aclient.search`。原因：wrapper 的单通道搜索受限，底层调用便于单独控制与 mock 断言。

2. **折叠与融合分离。**
   每路召回结果是按名次排列的子块。`fusion.fold_channel_hits` 按 `(doc_id, parent_id)` 折叠，同一父块同路多子块只保留最小名次（0 基）。`fusion.weighted_rrf` 再合并两路：`score = Σ weight / (rrf_k + rank + 1)`，`rank` 为 0 基；排序键 `(-score, (doc_id, parent_id))`，确保同分稳定。对外 `rrf_channels` 记录 1 基名次（`rank + 1`），未命中通道不写。

3. **通道开关与权重分开处理。**
   稀疏关闭时根本不调用 `recall_sparse`；权重 0 时仍调用，但该路不参与计分。权重全为 0 时没有任何正贡献，结果为空。这样“关闭”和“权重 0”在请求层面可区分，满足验收第 4 条。

4. **回退是结果级标记，不是异常。**
   `FusionResults(list)` 携带 `fallback: bool` 与 `failed_channel: str | None`。任一路异常时记录 warning，用另一路继续；两路都异常才向上抛。结果仍按 RRF 计分（失败路贡献为空）。

5. **重排复用现有 DashScope 配置。**
   `fusion.rerank_candidates` 使用已有依赖 `dashscope==2.0.4` 的 `TextReRank.call`，模型 `rag.rrf_rerank_model`，Key 取 `rag.dashscope_api_key`。在 `asyncio.to_thread` 中调用并受 `settings.rag.retrieve_timeout` 约束；关闭、缺 Key、超时或异常都记录并保持 RRF 顺序。

6. **参数解析统一“命令行 > 配置 > 默认”。**
   `retrieve(..., fusion=None, recall_k=None, recall_k_dense=None, recall_k_sparse=None, sparse_weight=None, rrf_k=None)`：`None` 表示未覆盖。解析顺序为专用参数 > 通用 `recall_k` > `settings.rag` > 代码默认。评测 CLI 只在用户显式传参时设置对应值，否则沿用配置。

7. **配置键与环境变量。**
   `RAGSettings` 增加 `recall_k_dense`、`recall_k_sparse`、`rrf_k`、`rrf_dense_weight`、`rrf_sparse_weight`、`rrf_sparse_enabled`、`rrf_rerank_enabled`、`rrf_rerank_model`、`dashscope_api_key`；只读属性 `recall_k` 返回 `{"dense": ..., "sparse": ...}`。环境变量与 proposal 的“怎么改”表一致。

8. **评测七组参数。**
   `eval/run_baseline.py` 新增 `--fusion`、`--recall-k`、`--recall-k-dense`、`--recall-k-sparse`、`--sparse-weight`、`--rrf-k`。七组：
   1. 默认（function）→ `eval/u1_function.json`
   2. `--fusion rrf` → `eval/u1_rrf.json`
   3. `--fusion rrf --sparse-weight 0` → `eval/u1_dense.json`
   4. `--fusion rrf --recall-k 10`
   5. `--fusion rrf --recall-k-dense 10`
   6. `--fusion rrf --recall-k-sparse 10`
   7. `--fusion rrf --rrf-k 40`
   第 4–7 组只打印汇总，不落盘。function 组逐题比对 D1 的 top-5 父块；rrf 组比较 hit@5 ≥ D1 的 32。

9. **测试用替身，不联网。**
   `tests/test_rag_fusion.py` 用假 vector store（`aclient.search` 记录 `anns_field/limit/expr`，可注入异常）与假 `embedding_func`；重排 monkeypatch `rerank_candidates`。至少覆盖权重 0 仍发请求、单路 fallback、父块去重、同分稳定排序。

## Risks / Trade-offs

- [依赖 langchain_milvus 的实例属性与结果结构] → 在 retriever 内集中封装 `aclient.search` 调用，测试锁定字段名与解析；升级 wrapper 时只改一处。
- [RRF 命中低于 D1 的 32/32] → RRF 只在显式 `--fusion rrf` 下启用，生产默认 function；评测不合格就暂不切换。
- [DashScope 重排延迟或限流] → 超时与异常均回退 RRF 顺序；重排可配置关闭。
- [两路召回增加一次网络请求] → 仅 rrf 模式发生，且单路失败可降级。

## Migration Plan

- 无索引/数据迁移；新增配置均有默认值。
- 回滚：删除 `fusion.py`、测试与 `u1_*.json`，还原 `retriever.py`、`config.py`、`eval/run_baseline.py`、`.env.example`；D1 基线不改。
