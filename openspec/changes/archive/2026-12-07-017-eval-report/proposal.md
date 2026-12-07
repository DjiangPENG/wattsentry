# Proposal

## Why

第 1/2 天的评测结果分散在 `agent-service/eval/` 和根目录 `reports/` 下的多个 JSON 里：检索侧有 function / rrf / dense 三组结果，端到端侧只有零散的 `refusal_answers.json` 与人工记录。没有一条可复算的汇总路径，后续调整检索或提示词时无法快速对照，也容易把旧数字抄错。现在把这些结果固化成 `reports/compare.md`，作为后续回归的对照基线。

## What Changes

- 新增 `agent-service/eval/report.py`：
  - 读取 `agent-service/eval/baseline.json`、`reports/u1_function.json`、`reports/u1_rrf.json`、`reports/u1_dense.json`。
  - 检索对照表输出 `hit@5`、`P50/P90`、平均装配 `chars`。
  - 端到端快照表读取 `reports/u1_e2e.json`，输出引用有效率、拒答三档（explicit / routed / fabricated）、平均 token、误拒。
  - 无数据或字段缺失时写 `N/A` 并在表注说明原因，不用 0 冒充。
- 给 `agent-service/eval/run_baseline.py` 增加 `--dump-answers` 与登录参数（`--base-url`、`--username`、`--password`）：
  - 真实 HTTP 登录取会话与 CSRF，复用现有 `/api/v1/chat` SSE 接口逐题对话。
  - 每题记录 `answer`、`refs`、`refusal`、`usage`，另存 `reports/u1_e2e.json`。
  - 拒答分档与误拒使用确定性启发式，不调用 LLM Judge，不生成 `judge.jsonl`。
- 新增 `reports/compare.md`：由脚本生成两张表、数据来源与口径说明；结论与局限由人补充，脚本重跑不得覆盖人工段落。
- **不改**检索代码（`app/rag/`）、后端接口、前端。

## Capabilities

### New Capabilities

无。本变更新增离线评测汇总脚本与报告，不改变系统运行时行为。

### Modified Capabilities

无。现有能力的 requirement 不变。

## Impact

- 新增：`agent-service/eval/report.py`、`reports/compare.md`、`agent-service/tests/test_eval_report.py`（或同名测试）。
- 修改：`agent-service/eval/run_baseline.py`（只新增可选参数与 e2e 分支，默认行为不变）。
- 读取：上述评测 JSON；端到端模式需要后端 `127.0.0.1:8300`、Postgres 5433、Milvus 19530 与真实模型可用，并需要一个已注册账号。
- 不写数据库、不重建 Milvus 集合、不跑入库脚本、不修改 `.env`。

## 验收口径

- `reports/compare.md` 同时包含检索对照表与端到端快照表；缺失数据写 `N/A` 并注明来源或原因。
- 表中数字可从对应 JSON 复算：hit@5 与 `results[].hit` 一致；P50/P90 沿用 `run_baseline.py` 的最近秩法；平均 chars 为逐题 `chars` 的均值。
- `compare.md` 含人工结论与局限，且写明拒答分档、引用有效率的判定口径。
- 产物中不出现 `judge.jsonl`；`run_baseline.py` 无 Judge 相关调用。
- 默认参数运行 `run_baseline.py` 仍只跑检索层，行为与输出路径不变。
