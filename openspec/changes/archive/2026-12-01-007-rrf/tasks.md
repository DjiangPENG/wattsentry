# Tasks

## 1. 配置与“怎么改”

- [x] 1.1 在 `app/core/config.py` 的 `RAGSettings` 增加 `recall_k_dense=30`、`recall_k_sparse=30`、`rrf_k=60`、`rrf_dense_weight=1.0`、`rrf_sparse_weight=1.0`、`rrf_sparse_enabled=True`、`rrf_rerank_enabled=True`、`rrf_rerank_model="gte-rerank-v2"`、`dashscope_api_key`（可选）；增加只读属性 `recall_k` 返回 `{"dense": ..., "sparse": ...}`。验证：`.venv/bin/python -X utf8 -c "from app.core.config import settings; print(settings.rag.recall_k, settings.rag.rrf_k)"` 输出 `{'dense': 30, 'sparse': 30} 60`，且不打印密钥
- [x] 1.2 在 `agent-service/.env.example` 增加“怎么改”表中的 9 个变量名与默认值（`DASHSCOPE_API_KEY` 只留空占位）。验证：`grep -E "RAG_RECALL_K_(DENSE|SPARSE)|RAG_RRF_(K|DENSE_WEIGHT|SPARSE_WEIGHT|SPARSE_ENABLED|RERANK_ENABLED|RERANK_MODEL)|DASHSCOPE_API_KEY" .env.example` 命中 9 行

## 2. 召回与折叠

- [x] 2.1 在 `app/rag/retriever.py` 新增 `recall_dense(query, limit, expr)` 与 `recall_sparse(query, limit, expr)`：分别只查 `anns_field="dense"` 与 `"sparse"`，不传 reranker，`limit` 读 `settings.rag.recall_k[通道]`，`expr` 原样透传，解析 `text/doc_id/parent_id`。验证：mock `aclient.search` 的用例断言两次调用的 `anns_field`、`limit`、`expr` 与预期一致
- [x] 2.2 在 `app/rag/fusion.py` 新增 `fold_channel_hits`：按 `(doc_id, parent_id)` 折叠，同一父块同路多子块只保留最小名次（0 基）。验证：`tests/test_rag_fusion.py` 中“同路多子块取最小名次”与“父块去重”用例通过

## 3. 融合与重排

- [x] 3.1 在 `app/rag/fusion.py` 实现 `weighted_rrf`：`score = Σ weight / (rrf_k + rank + 1)`，`rank` 从 0，排序键 `(-score, (doc_id, parent_id))`；结果记录 `rrf_channels`（1 基、未命中不写）。验证：计分公式、同分稳定排序、通道名次三条用例通过
- [x] 3.2 实现通道语义与回退：稀疏关闭不发请求；权重 0 仍发请求但不计分；权重全 0 结果为空；任一路异常时另一路继续，`FusionResults.fallback=True` 且 `failed_channel` 指向失败路，两路都异常才向上抛。验证：权重 0 仍发请求、fallback 两条用例通过
- [x] 3.3 实现可选重排：默认开启，使用 `dashscope.TextReRank.call`（`rag.rrf_rerank_model`、`rag.dashscope_api_key`），线程中调用并受检索超时约束；关闭、缺 Key、超时或异常时保持 RRF 顺序。验证：关闭与失败两条用例通过，且无新增依赖
- [x] 3.4 在 `tests/test_rag_fusion.py` 至少覆盖验收第 10 条的四个用例：权重 0 仍发请求、fallback、父块去重、同分稳定排序。验证：`.venv/bin/python -X utf8 -m pytest -q tests/test_rag_fusion.py` 全通过

## 4. 评测

- [x] 4.1 修改 `eval/run_baseline.py`：新增 `--fusion {function,rrf}`（默认 function）、`--recall-k`、`--recall-k-dense`、`--recall-k-sparse`、`--sparse-weight`、`--rrf-k`；参数按“专用 > 通用 > 配置 > 默认”解析；function 模式逐题比对 D1 的 top-5 父块，rrf 模式比较 hit@5 与 D1 的 32。验证：`--help` 展示六个参数，`--validate-only` 仍可用
- [x] 4.2 跑前三组并落盘：默认 → `eval/u1_function.json`；`--fusion rrf` → `eval/u1_rrf.json`；`--fusion rrf --sparse-weight 0` → `eval/u1_dense.json`。验证：三个文件存在且可解析；`u1_function` 逐题与 D1 一致；`u1_rrf` 的 hit@5 ≥ 32；运行前后 `sha256sum eval/baseline.json` 不变
- [x] 4.3 跑后四组并记录汇总（不落盘）：`--fusion rrf --recall-k 10`、`--recall-k-dense 10`、`--recall-k-sparse 10`、`--rrf-k 40`。验证：四组均正常退出，输出中能看到各参数生效后的 hit@5 与召回条数

## 5. 集成验收

- [x] 5.1 逐条核对十项验收（召回字段/limit/expr、折叠最小名次、RRF 公式与排序、通道关闭与权重 0、fallback 与 failed_channel、重排回退、参数优先级、配置键一致、七组评测与三份 JSON、四个测试用例），给出每条对应的测试或评测证据。验证：十项全部有可复现证据
- [x] 5.2 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：原有 77 个测试加新增测试全部通过
- [x] 5.3 运行 `openspec validate 007-rrf --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- `eval/u1_*.json` 是否提交、以及是否在生产默认路径启用 rrf，由用户单独确认。
