# Tasks

## 1. 决策记录

- [x] 1.1 新建 `docs/decisions.md`，为 FastAPI + LangGraph、PostgreSQL + Milvus、CPU 本地 Embedding 各写「选择 / 依据 / 代价与风险 / 回滚或替代」四段；验证：三个问题齐全，每段非空
- [x] 1.2 在依据中引用真实文件与符号，涉及配置时只写变量名；验证：`grep` 能定位到 `orchestrator.py`、`runtime.py`、`retriever.py` 等引用，文档不含 `.env` 实际值

## 2. 核对

- [x] 2.1 逐条确认引用的文件路径存在；验证：脚本检查文档中出现的 `agent-service/...` 路径均存在
- [x] 2.2 通读回滚段落，确认区分低成本回滚与高成本替代；验证：三个问题各自有回滚或替代方案

## Workflow follow-up

- 实现完成后运行 `openspec validate 034-decision-record --strict` 并归档该 change。
