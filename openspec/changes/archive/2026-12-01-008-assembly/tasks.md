# Tasks

## 1. 配置与环境

- [x] 1.1 在 `app/core/config.py` 的 `RAGSettings` 增加 `max_tokens=32768`（`RAG_MAX_TOKENS`）与 `reserve_tokens=2048`（`RAG_RESERVE_TOKENS`）。验证：`.venv/bin/python -X utf8 -c "from app.core.config import settings; print(settings.rag.max_tokens, settings.rag.reserve_tokens)"` 输出 `32768 2048`
- [x] 1.2 在 `agent-service/.env` 与 `.env.example` 增加 `RAG_MAX_TOKENS=32768`、`RAG_RESERVE_TOKENS=2048`。验证：`grep -nE "RAG_(MAX|RESERVE)_TOKENS" .env .env.example` 各命中两行，且不打印其他值

## 2. 装配模块

- [x] 2.1 新增 `app/rag/assembly.py`：定义 `AssemblyResult`；默认 Qwen tokenizer 懒加载，支持注入 `token_counter`；按 `(doc_id, parent_id)` 去重；带 `rrf_score` 时降序、否则保持原顺序；为每个条目生成 `source` 来源行；输出紧凑 JSON。验证：`tests/test_rag_assembly.py` 的去重、排序、来源行用例通过
- [x] 2.2 实现预算与截断：`budget = max_tokens - reserve_tokens`；逐条追加并计数；超预算时按 token 边界二分截断正文、加 `…（已截断）`、重新计数；来源行放不下则跳过。验证：预算用例断言最终 `tokens <= budget`，截断后正文可解码且来源行仍在
- [x] 2.3 在 `tests/test_rag_assembly.py` 覆盖：重复父块只出现一次、rrf 降序、function 原序、每条有 `source`、超预算截断、放不下来源行则跳过。验证：`.venv/bin/python -X utf8 -m pytest -q tests/test_rag_assembly.py` 全通过

## 3. Retriever 与工具接入

- [x] 3.1 修改 `app/rag/retriever.py`：rrf 路径把 `candidate.score` 附加为父块 `rrf_score`；新增 `retrieve_assembled(...)`，内部调用 `retrieve` 后交给 `assemble_chunks`；原 `retrieve` 签名与返回不变。验证：现有 `tests/test_rag_fusion.py` 全通过；`retrieve_assembled` 用假 `retrieve` 的用例返回 `AssemblyResult`
- [x] 3.2 修改 `app/agents/tools.py`：`retrieve_document_chunks` 改调 `retrieve_assembled`，返回 `result.text`，把 `result.sources` 通过 `additional_info` 推给前端；空结果与超时/异常文案保持不变。验证：工具被 mock 检索时返回 JSON 文本且 `sources` 与之一致（手动或脚本）
- [x] 3.3 确认未改融合与索引：`git diff -- app/rag/fusion.py app/rag/pipeline.py app/rag/runtime.py` 无输出。验证：差异只落在允许文件

## 4. 集成验收

- [x] 4.1 用真实 tokenizer 对实际检索结果做只读验收：随机/固定若干题，装配后统计 `tokens ≤ 32768`、父块无重复、每个条目有 `source`。验证：脚本输出每题 tokens、重复数、缺失来源数，全部通过
- [x] 4.2 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：原有测试加新增测试全部通过
- [x] 4.3 运行 `openspec validate 008-assembly --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- max_tokens/reserve_tokens 是否需要按模型窗口调整，由用户确认。
