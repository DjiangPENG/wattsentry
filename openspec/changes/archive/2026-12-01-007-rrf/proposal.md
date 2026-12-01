# Proposal

## Why

当前检索把 dense 与 BM25 交给 Milvus 内部混合召回并用模型重排，返回的是一条黑盒榜单：无法知道每个父块来自哪一路、排第几，也无法分别调权重。改成两路独立召回 + 加权 RRF 后，融合过程可解释、可调参、可评测，同时保留现有 function 路径作为默认和回退。

## What Changes

- `app/rag/retriever.py` 新增 `recall_dense` / `recall_sparse`：各自只查本路字段，不带 reranker；`limit` 读 `rag.recall_k.<通道>`（默认 30）；`expr` 原样透传。
- 新增 `app/rag/fusion.py`：先按 `(doc_id, parent_id)` 折叠父块，同一父块同路多子块只取最小名次；再按 `score = Σ weight / (k + rank + 1)` 融合，`rank` 从 0、`k` 读 `rag.rrf_k`（默认 60），排序键 `(-score, key)`。
- 通道语义：关闭时跳过请求；权重为 0 时仍发请求，只跳过该路计分；权重全为 0 时结果为空。
- 回退：单路异常时另一路继续，结果标 `fallback=true` 与 `failed_channel`，不向上抛。
- 重排：RRF 之后可选，默认开启；关闭或失败退回 RRF 顺序。
- 修改 `app/core/config.py`：新增下方“怎么改”表中的配置键；修改 `agent-service/eval/run_baseline.py`：新增 `--fusion`、`--recall-k`、`--recall-k-dense`、`--recall-k-sparse`、`--sparse-weight`、`--rrf-k`，参数优先级为命令行 > 配置 > 代码默认。
- 新增 `agent-service/tests/test_rag_fusion.py`：至少覆盖权重 0 仍发请求、fallback、父块去重、同分稳定排序四个用例。
- 不改：Milvus 集合/索引结构、HTTP 接口、工具签名、默认生产检索路径（仍为 function）。

## 怎么改

| 配置键 | 环境变量 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `rag.recall_k.dense` | `RAG_RECALL_K_DENSE` | `30` | dense 路召回条数 |
| `rag.recall_k.sparse` | `RAG_RECALL_K_SPARSE` | `30` | sparse 路召回条数 |
| `rag.rrf_k` | `RAG_RRF_K` | `60` | RRF 平滑常数 |
| `rag.rrf_dense_weight` | `RAG_RRF_DENSE_WEIGHT` | `1.0` | dense 路权重 |
| `rag.rrf_sparse_weight` | `RAG_RRF_SPARSE_WEIGHT` | `1.0` | sparse 路权重 |
| `rag.rrf_sparse_enabled` | `RAG_RRF_SPARSE_ENABLED` | `true` | 稀疏通道开关 |
| `rag.rrf_rerank_enabled` | `RAG_RRF_RERANK_ENABLED` | `true` | 融合后重排开关 |
| `rag.rrf_rerank_model` | `RAG_RRF_RERANK_MODEL` | `gte-rerank-v2` | 重排模型 |
| `rag.dashscope_api_key` | `DASHSCOPE_API_KEY` | 无 | 复用现有 DashScope 密钥 |

`rag.recall_k` 以 `{"dense": ..., "sparse": ...}` 暴露给 retriever；实现上用两个字段加一个只读属性，环境变量即上表。

## Capabilities

### New Capabilities

- `retrieval-fusion`: 定义两路独立召回、父块折叠、加权 RRF、通道开关/权重、失败回退、可选重排与参数优先级。

### Modified Capabilities

无。现有 `storage-ops-knowledge-base` 的文档范围与集合隔离要求不变。

## Impact

- 修改：`app/rag/retriever.py`、`app/core/config.py`、`eval/run_baseline.py`、`agent-service/.env.example`；新增：`app/rag/fusion.py`、`tests/test_rag_fusion.py`、`eval/u1_function.json`、`eval/u1_rrf.json`、`eval/u1_dense.json`。
- 依赖：不新增。重排复用现有 `dashscope==2.0.4` 的 `TextReRank` 与 `DASHSCOPE_API_KEY`。
- 不影响：Milvus 集合 `wattsentry_docs`、父块表结构、HTTP 路由、Agent 工具调用；生产默认仍走 function。

## 验收口径

1. 召回：`recall_dense` / `recall_sparse` 各自只查本路字段，不带 reranker；`limit` 读 `rag.recall_k.<通道>`（默认 30）；`expr` 原样透传。
2. 折叠：按 `(doc_id, parent_id)` 折叠父块；同一父块同路多子块只取最小名次。
3. 融合：`score = Σ weight / (k + rank + 1)`，`rank` 从 0，`k` 读 `rag.rrf_k`（默认 60）；排序键 `(-score, key)`。
4. 通道：关闭时跳过请求；权重 0 只跳过计分。
5. 回退：单路异常时另一路继续，标 `fallback=true` 与 `failed_channel`。
6. 重排：RRF 之后可选；关闭或失败退回 RRF 顺序。
7. 优先级：命令行 > 配置 > 代码默认。
8. 配置键与环境变量与“怎么改”小节一致。
9. 评测：支持 `--fusion`、`--recall-k`、`--recall-k-dense`、`--recall-k-sparse`、`--sparse-weight`、`--rrf-k`；跑七组参数；输出 `u1_function.json`、`u1_rrf.json`、`u1_dense.json`。
10. 测试：权重 0 仍发请求、fallback、父块去重、同分稳定排序四个用例。
