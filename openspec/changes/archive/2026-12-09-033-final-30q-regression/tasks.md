# Tasks

## 1. 30 题子集产物

- [x] 1.1 固定验收子集为 q001–q024 + q033–q038，校验 30 题、24 可答、6 拒答，且每道题都能在 `reports/u1_e2e.json` 中找到；验证：脚本输出计数为 30/24/6，缺失 ID 列表为空
- [x] 1.2 生成 `reports/final_30q.json`：写入 `mode: derived-subset`、来源与生成时间、子集清单、`counts`、`summary` 与三项阈值核对；验证：文件存在且 JSON 可解析
- [x] 1.3 写入 30 条逐题 `results` 与 `notes`，记录 q035 分档、启发式误拒与“5G 网优”残留；验证：`len(results) == 30`，`notes` 非空

## 2. 复算与核对

- [x] 2.1 用 `agent-service/eval/report.py` 的 `e2e_metrics()` 对同一子集重新计算；验证：`total=30`、`answerable=24`、`refusal=6`、`errors=0`、`valid_citations=24`、`false_refusals=1`、三档为 5/0/1
- [x] 2.2 核对 `acceptance` 三个布尔值均为 `true`，并确认 `source` 指向 `reports/u1_e2e.json`；验证：独立脚本断言通过

## Workflow follow-up

- 实现完成后运行 `openspec validate 033-final-30q-regression --strict` 并归档该 change。
