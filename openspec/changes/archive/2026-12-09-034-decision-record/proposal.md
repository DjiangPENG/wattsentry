# Proposal

## Why

收尾材料缺少一份能直接回答三个关键决策问题的文档：为什么选 FastAPI + LangGraph、为什么 PostgreSQL + Milvus 双存储、为什么本地 Embedding 固定走 CPU。现有 `reports/ctx_compare.md` 只是上下文压缩演练数据；020 的 design 只覆盖 compose 部署，不能替代全局决策记录。

## What Changes

- 新增 `docs/decisions.md`，用统一结构回答三个问题：
  - 选择是什么；
  - 依据（代码位置、运行约束、已有验证）；
  - 代价与风险；
  - 回滚或替代方案。
- 每个结论引用仓库中的真实文件与配置变量名，便于复核；不记录 `.env` 实际值。
- 不修改产品代码、接口、部署配置或评测数据。

## Capabilities

### New Capabilities

无。仅新增决策记录文档，不改变系统行为，`.openspec.yaml` 设置 `skip_specs: true`。

### Modified Capabilities

无。

## Impact

- 仅新增 `docs/decisions.md`。
- 不启动服务、不改数据库、Milvus 或模型配置。
