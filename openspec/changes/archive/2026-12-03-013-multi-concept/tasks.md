# Tasks

## 1. 查询概念拆分

- [x] 1.1 新增 `agent-service/app/rag/query_concepts.py`：按 `；;，,/／` 拆分，去空白后过滤长度 <2 或以“这”开头的片段；有效片段 <2 或多于 8 个时回退原 query；空字符串返回空列表。验证：新增 `tests/test_query_concepts.py` 覆盖全部分隔符、短片段、“这”前缀、1 个/8 个/9 个片段与空输入
- [x] 1.2 确认拆分结果保留原片段文本顺序，不改变单 query 语义。验证：测试断言“检查冷却液；检查风扇，检查滤网”拆为三个片段且顺序一致

## 2. 多概念检索

- [x] 2.1 在 `agent-service/app/rag/retriever.py` 新增 `MAX_CANDIDATE_POOL = 40` 与 `retrieve_multi_concept`：单概念回退 `retrieve`；多概念用 `asyncio.gather` 并发检索；按 `(doc_id, parent_id)` 去重；单概念失败跳过、全部失败抛出。验证：新增 `tests/test_retriever_multi_concept.py`，用 Fake `retrieve` 断言最大并发 ≥2、重复父块只出现一次、单概念失败不影响其他结果
- [x] 2.2 实现候选池交错截断、原 query 统一重排与概念保底选择：每个有结果的概念至少一条进入 top-k；重排关闭/失败保持合并顺序；最终结果写入单调递减的 `rrf_score`。验证：测试覆盖低排名概念仍入选、候选池不超过 40、重排收到的 query 等于原问题、重排失败时保底仍生效
- [x] 2.3 修改 `retrieve_assembled` 增加 `multi_concept: bool = True`，默认走多概念路径；`retrieve` 的签名与行为保持不变。验证：测试断言 `retrieve_assembled` 默认调用 `retrieve_multi_concept`，传 `multi_concept=False` 时调用 `retrieve`

## 3. 工具调用并发

- [x] 3.1 确认 `retrieve_document_chunks` 在并发调用下共享 `get_rag().retriever` 无全局锁串行化；不改 `tools.py`。验证：新增 `tests/test_tool_concurrency.py`，用 Fake runtime/retriever 并发调用 `retrieve_document_chunks.ainvoke` 两次，断言最大并发 ≥2
- [x] 3.2 用 LangGraph `ToolNode` 承载两个假检索 tool_calls，验证同一 assistant 消息内的多个 tool_calls 并发执行。验证：测试断言两个调用执行区间重叠，最大并发 ≥2

## 4. 评测与 P90

- [x] 4.1 在 `agent-service/eval/run_baseline.py` 增加 `MULTI_CONCEPT_CASES`（4 题、题目用 `；` 分隔、每概念绑定 gold）与最近秩 P90 辅助函数；标准 40 题 summary 增加 `p90_ms`。验证：新增 `tests/test_multi_concept_eval.py`，断言每题拆分数量与概念数一致、P90 计算正确、标准路径字段结构不变
- [x] 4.2 增加 `--concept-eval` 模式：对每个 case 分别跑单 query 与多概念，记录概念覆盖、缺失概念、耗时与 `p90_ms.single` / `p90_ms.multi`，默认输出 `eval/multi_concept_last_run.json`。验证：测试用 Fake retriever 运行该模式，断言多概念缺失为空时退出码 0、单 query 无漏概念时退出码 1、输出包含 P90
- [x] 4.3 确认 `--concept-eval` 不影响标准 40 题路径与 D1 比对。验证：不传该开关时 `run_baseline.py` 输出结构与摘要保持不变

## 5. 集成验收

- [x] 5.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：现有 127 个用例加新增用例全部通过
- [x] 5.2 运行标准评测（需 Postgres/Milvus）：`cd agent-service && .venv/bin/python -X utf8 eval/run_baseline.py`。验证：function 模式逐题 hit/hit_rank 与 D1 一致，exit code 0，summary 含 `p90_ms`
- [x] 5.3 运行 `cd agent-service && .venv/bin/python -X utf8 eval/run_baseline.py --concept-eval`。验证：4 题 `multi.missing` 均为空、`single_missed_cases ≥ 1`、输出含 `p90_ms.single` 与 `p90_ms.multi`，exit code 0
- [x] 5.4 运行 `openspec validate 013-multi-concept --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 若文档重建导致 gold 变化，同步更新 `MULTI_CONCEPT_CASES` 中的 concept gold。
- 若后续需要模型主动生成多个检索 tool_calls，再评估修改系统提示词（超出本次文件范围）。
