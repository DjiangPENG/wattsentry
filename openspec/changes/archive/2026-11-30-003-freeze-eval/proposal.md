# Proposal

## Why

检索层目前没有可回归的评测集。改动召回、融合或重排后，无法判断结果是真的变好还是变坏；也没有一组固定的「问题 → 标准父块」来检查资料不足时是否会强行作答。现在冻结一份 40 题黄金集和检索基线，后续每次调整都可以用同一把尺子回归。

## What Changes

- 新增 `agent-service/eval/questions.json`：共 40 题 = 32 道可答题 + 8 道拒答题。
  - 可答题：`id`、`question`、`type = answerable`、`doc_ids`、`gold_parent_ids`。
  - 拒答题：`id`、`question`、`type = refusal`、`doc_ids = []`、`expected_behavior`，不设 gold。
- 新增 `agent-service/eval/run_baseline.py`：只跑检索层（embedding + Milvus 混合检索 + 现有重排参数），不调用任何生成模型；读取 `questions.json`，输出 `eval/baseline.json`。
- `eval/baseline.json`：40 条结果，每条包含 top-k 的 `parent_id`、`score`、是否命中 gold；拒答题的 `hit` 为 `null`；附 `hit@5` 汇总。
- **顺序约束**：先在任务中产出 40 题清单（含实际 gold 父块 UUID）交给用户确认，确认后才允许写 `questions.json`、`run_baseline.py` 并运行基线。
- 不修改 `app/`、数据库、Milvus 集合或现有测试；评测脚本只读检索与数据库。

## Capabilities

### New Capabilities

无。本变更只新增离线评测数据与脚本，不改变系统运行行为。

### Modified Capabilities

无。现有能力的 requirement 不变。

## Impact

- 新增文件：`agent-service/eval/questions.json`、`agent-service/eval/run_baseline.py`、`agent-service/eval/baseline.json`。
- 读取：PostgreSQL `parent_chunks`/`documents`（只读，用于出题与 gold 校验）；Milvus 集合 `wattsentry_docs`（124 条，检索）；本地 embedding 模型与现有 DashScope reranker。
- 不调用生成模型，不写数据库，不重建向量集合，不运行入库脚本。

## 验收口径

- 题目总数 **40** = 可答 **32** + 拒答 **8**。
- **32** 道题有 `gold_parent_ids`；**8** 道题没有 gold、只有 `expected_behavior`。
- `eval/baseline.json` 有 **40** 条结果；每条都有 top-k `parent_id`、`score` 与 `hit`（拒答题 `hit = null`）。
- `run_baseline.py` 不含生成模型调用。
- 40 题清单在写文件前已由用户确认。

## 假设

- 评测目录放在 `agent-service/eval/`，与检索代码、`baseline/` 同级。
- `gold_parent_ids` 使用 `parent_chunks.id` 的 UUID 字符串（项目里的父块主键），不是自增整数。
- 默认 `k = 5`，指标为 `hit@5`；允许多个 gold 时，命中任意一个即算 hit。
- 题目数按语料规模定为 40：14 份文档各至少 2 题，父块数 ≥10 的 101/105/110/114 各 3 题（32 道），再加 8 道拒答；约合每 4 个父块覆盖 1 道可答题，兼顾覆盖度与回归耗时。
- 检索默认在全部文档中进行（`expr` 为空），`doc_ids` 只作为出题来源与结果核对信息，不用于缩小检索范围，避免把答案文档提前泄露给检索器。
- gold 题与拒答题的最终内容需要用户确认；确认前不写文件。
