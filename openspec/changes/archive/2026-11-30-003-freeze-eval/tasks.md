# Tasks

## 1. 出题与用户确认（确认前不写文件）

- [x] 1.1 只读查询 `parent_chunks`（`id`、`doc_id`、`doc_name`、`section_path`、`content`），按设计的分布为 32 道可答题各选定一个 gold 父块，并拟定 8 道语料未覆盖的拒答题，验证：32 个 gold UUID 都存在于 `parent_chunks`，覆盖全部 14 份文档（每份至少 2 题；101、105、110、114 各 3 题），每题都有非空 `doc_ids`；8 道拒答题 `doc_ids` 为空且各有拒答理由
- [x] 1.2 把 40 题清单以表格形式展示给用户确认（id、type、question、doc_ids、gold_parent_id、section_path、expected_behavior），暂停并等待明确确认，验证：用户回复确认；若要求改题，按反馈调整后重新展示并确认。**未确认不得进入 1.3**
- [x] 1.3 用户确认后写 `agent-service/eval/questions.json`，验证：共 40 题 = 32 道 `answerable` + 8 道 `refusal`；32 道有非空 `gold_parent_ids`；8 道没有 gold、只有 `expected_behavior`；ID 唯一且 JSON 可解析

## 2. 评测脚本

- [x] 2.1 写 `agent-service/eval/run_baseline.py`：读取 `questions.json` 并校验题型/字段；用 `settings.rag`、`build_embeddings()`、`BM25BuiltInFunction` 与 `create_cross_encoder_ranker()` 构造检索客户端；调用 `asimilarity_search_with_score(k=5, fetch_k=25, expr="", reranker=...)`；按 `parent_id` 去重后取 top-k；计算 hit 与 `hit_rank`；写出 `eval/baseline.json`；支持 `--validate-only` 只校验题目文件，验证：`.venv/bin/python -m py_compile eval/run_baseline.py` 通过，`--validate-only` 输出 40 = 32 + 8
- [x] 2.2 验证脚本只依赖检索层、不调用生成模型，验证：`grep -nE 'init_chat_model|create_agent|app\.rag\.runtime|app\.agents' eval/run_baseline.py` 无输出；导入列表只有 `app.core.config`、`app.rag.embeddings`、`app.rag.retriever`、Milvus/LangChain 检索相关模块

## 3. 运行检索基线

- [x] 3.1 在 `agent-service/` 运行 `.venv/bin/python eval/run_baseline.py`，验证：退出码为 0，生成 `eval/baseline.json`，`results` 恰有 40 条；若 embedding、Milvus 或 reranker 不可用，暂停并报告，不得静默关闭重排或换模型
- [x] 3.2 校验 `eval/baseline.json` 结构，验证：40 条结果每条都有非空 `top_k`（元素含 `parent_id` 与数值 `score`）；32 道可答题 `hit` 为布尔值且 `gold_parent_ids` 非空；8 道拒答题 `hit` 为 `null`；`summary` 的题目数、可答/拒答数与 `hit@5` 计数、命中率与逐题结果重算一致
- [x] 3.3 校验结果引用有效，验证：所有 `top_k.parent_id` 与 `gold_parent_ids` 都能在 `parent_chunks` 中查到（只读查询或集合比对），并记录实际 `hit@5` 数量与命中率

## 4. 只读与收尾

- [x] 4.1 验证评测未改变数据，验证：只读查询仍为 `documents = 14`、`parent_chunks = 124`，Milvus 集合 `wattsentry_docs` 仍为 124 条；未执行任何写入、入库或重建集合操作
- [x] 4.2 检查工作区改动范围，验证：新增文件仅 `agent-service/eval/questions.json`、`run_baseline.py`、`baseline.json`（其他变更应仅为历史 change 的归档/基线文件），`agent-service/app/`、`pyproject.toml`、数据库和 Milvus 均无改动
- [x] 4.3 运行 `openspec validate 003-freeze-eval --strict`，验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 是否把 eval 三个文件提交进 git 由用户单独确认。
