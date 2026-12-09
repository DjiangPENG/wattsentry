# Design

## Context

动机见 `proposal.md`。现状：

- `agent-service/eval/questions.json` 共 40 题：q001–q032 可答、q033–q040 拒答。
- `reports/u1_e2e.json` 已包含 40 题的真实对话结果（32 可答 + 8 拒答，错误 0），每题保留 `answer`、`refs`、`refusal`、`usage`。
- `agent-service/eval/report.py` 的 `e2e_metrics()` 是现有口径：有效引用、拒答三档、误拒、平均 token。
- 旧验收表的 30 题口径是 24 可答 + 6 拒答，对应 q001–q024 + q033–q038。

## Goals / Non-Goals

**Goals:**

- 产出可复算的 `reports/final_30q.json`，包含 30 题子集、指标和阈值核对。
- 保留逐题原始结果，便于人工复核分档。

**Non-Goals:**

- 不重新跑 30 题黑盒对话，不调用模型或后端。
- 不修改 `report.py`、提示词或回答文案。
- 不修复 q035 的启发式分档或“5G 网优”残留话术；这些作为已知问题记录。

## Decisions

1. **按固定 ID 取子集**：q001–q024 + q033–q038，而不是“前 30 条”。当前数据文件前 30 条全是可答题，按条数截取会得到错误口径。
2. **复用 `e2e_metrics`**：直接调用 `agent-service/eval/report.py` 的同一函数，避免另写一套指标口径。
3. **保留原始结果**：产物写入 30 条完整 `results`，审计方可以重新计算或人工复核分档。
4. **写入来源与模式**：`mode: derived-subset`、`source: reports/u1_e2e.json`、`source_generated_at`，避免被误认为一次新的黑盒运行。
5. **记录阈值核对**：`acceptance` 给出 30/30、有效引用 ≥22、误拒 ≤2 三个布尔结果；拒答三档只给计数，不额外发明阈值。

## Risks / Trade-offs

- [派生结果不等于新回归] → 产物内明确写 `mode` 与 `source`；需要新回归时另开 change。
- [启发式分档与人工判断不一致] → `notes` 记录 q035 的 fabricated 判定、q024 的误拒口径与“5G 网优”残留。
- [源快照被替换后无法复现] → 记录 `source_generated_at`，并在重新生成时保留同一套 ID 与指标函数。
