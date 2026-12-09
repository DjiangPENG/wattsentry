# Proposal

## Why

验收清单要求 `reports/final_30q.json` 作为 30 题黑盒回归证据，用于核对 30/30 完成、24 道可答题中有效引用 ≥22、误拒 ≤2，以及 6 道拒答题的三档分布。仓库当前只有 40 题的 `reports/u1_e2e.json`，没有对应的 30 题产物，审计时无法直接核对这组阈值。

## What Changes

- 新增 `reports/final_30q.json`，从现有 40 题快照中选取验收口径的 30 题：q001–q024（24 道可答）+ q033–q038（6 道拒答）。
- 产物包含子集清单、计数、`e2e_metrics` 汇总、阈值核对结果、逐题原始结果与来源说明。
- 明确标注这是从已有真实快照派生的子集，不重新调用模型或后端；同时记录 q035 分档、启发式误拒与残留话术等已知口径问题。
- 不新增或修改产品代码、提示词、评测脚本。

## Capabilities

### New Capabilities

无。仅新增评测证据文件，不改变系统行为，`.openspec.yaml` 设置 `skip_specs: true`。

### Modified Capabilities

无。

## Impact

- 仅影响 `reports/final_30q.json`。
- 不启动服务、不消耗模型额度、不改数据库或 Milvus。
