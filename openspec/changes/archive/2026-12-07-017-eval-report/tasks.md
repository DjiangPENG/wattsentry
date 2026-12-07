# Tasks

## 1. report.py 与检索对照表

- [x] 1.1 新增 `agent-service/eval/report.py`：实现数据加载与回退（`reports/` 优先，dense 回退 `agent-service/eval/u1_dense.json`），字段缺失时返回 `N/A` 而不是 0；验证：单测覆盖四种来源组合，断言缺失字段输出 `N/A`。
- [x] 1.2 在 `report.py` 实现 hit@5、P50/P90（最近秩法）与平均装配 chars 的计算；验证：用手工构造的 results 断言数值与 `run_baseline.py` 的 `percentile` 结果一致，并覆盖空列表返回 `N/A`。
- [x] 1.3 在 `report.py` 生成检索对照表的 Markdown，包含数据来源与缺失说明；验证：单测断言表头为 hit@5 / P50/P90 / 平均 chars，且每个 `N/A` 单元格在表注中有对应原因。
- [x] 1.4 新增 `agent-service/tests/test_eval_report.py`（按 `test_multi_concept_eval.py` 的 importlib 方式加载脚本），测试不连网络、不读 `.env`；验证：`agent-service/.venv/bin/python -X utf8 -m pytest -q tests/test_eval_report.py` 通过。

## 2. 端到端快照表与 compare.md

- [x] 2.1 在 `report.py` 实现确定性启发式分档：refusal 题的 explicit / routed / fabricated，可答题的误拒，以及引用有效率（引用标记与 `refs[].refId` 匹配）；验证：单测覆盖每档至少一例，并断言 `low_evidence` 式“资料有限但继续回答”不算误拒。
- [x] 2.2 在 `report.py` 读取 `reports/u1_e2e.json` 生成端到端快照表（引用有效率、拒答三档、平均 token、误拒）；文件缺失时整表写 `N/A` 并注明“未采集”；验证：单测分别用存在/缺失的 e2e 数据断言表格内容。
- [x] 2.3 在 `report.py` 实现 `reports/compare.md` 的标记块替换：只重写 `<!-- BEGIN:retrieval-table -->` 与 `<!-- BEGIN:e2e-table -->` 之间的内容，保留块外的结论、局限与口径说明；文件不存在时创建骨架并留“（待人工补充）”；验证：单测先写入人工段落，再重跑生成，断言人工段落逐字保留。
- [x] 2.4 运行 `agent-service/.venv/bin/python -X utf8 eval/report.py` 生成 `reports/compare.md`；验证：两张表齐全，缺失项为 `N/A` 且有表注，文件内出现“结论”“局限”标题。
- [x] 2.5 人工补齐 `reports/compare.md` 的结论与局限，写明启发式口径、耗时同机限制与数据来源局限；验证：结论与局限不再是占位文字，重跑脚本后内容仍在。

## 3. run_baseline.py 的 --dump-answers

- [x] 3.1 在 `run_baseline.py` 增加 `--dump-answers`、`--base-url`、`--username`、`--password`、`--e2e-output`；未传 `--dump-answers` 时保持现有检索流程与默认输出不变，密码支持 `WATTSENTRY_PASSWORD` 回退；验证：`--validate-only` 仍正常，单测断言默认参数不进入 e2e 分支。
- [x] 3.2 实现登录与 SSE 采集：`GET /csrf` → `POST /login` → 每题新建 thread → 流式读取 `message` / `additional_info` / `usage` / `error`，单题超时默认 300 秒；验证：用 Fake HTTP 客户端/SSE 流的单测断言 answer 拼接、refs 合并、usage 取最后一次、error 记录后继续。
- [x] 3.3 实现 `reports/u1_e2e.json` 落盘，条目含 `answer` / `refs` / `refusal` / `usage`，顶层含 counts 与 summary；分类复用 `report.py` 的启发式函数；验证：单测断言 JSON 结构与 summary 数值，且不存在 `judge.jsonl` 相关字段或调用。
- [x] 3.4 在 `agent-service/tests/test_eval_report.py`（或独立测试文件）补齐 e2e 分支测试，禁止真实网络；验证：全量 `agent-service/.venv/bin/python -X utf8 -m pytest -q` 通过。

## 4. 集成验收

- [x] 4.1 核对 `reports/compare.md` 的数字能由 JSON 复算：抽查 hit@5、P50/P90、平均 chars 与对应文件一致；验证：用 `report.py` 的函数对源文件重算并比对表中值。
- [x] 4.2 确认产物不含 `judge.jsonl`，且检索代码、后端接口、前端未改动；验证：`git status --short` 只包含本变更声明的文件，`git diff --name-only` 无 `app/rag/`、`frontend/`。
- [x] 4.3 若后端、Postgres、Milvus 与模型可用，执行一次 `--dump-answers` 刷新 `reports/u1_e2e.json` 并重跑 `report.py`；若不可用，保持端到端表为 `N/A` 并在表注写明未采集原因；验证：`reports/u1_e2e.json` 存在且可被 `report.py` 读取，或表注明确记录未采集原因。
