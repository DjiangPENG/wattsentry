# Design

## Context

见 `proposal.md` 的 Why。影响实施的现状（均为只读实测）：

- PostgreSQL 容器 `wattsentry-postgres` 正在运行，端口映射 `127.0.0.1:5433 -> 5432`，数据库 `wattsentry`。
- `documents` 共 14 行且全部 `status = active`；14 个 `doc_name` 互不重复。
- `parent_chunks` 共 124 行，按 `doc_id` 分布为 10/8/8/9/11/8/9/8/8/10/9/7/6/13，合计 124；`doc_id` 与 `doc_name` 各有 14 个不同值。
- `agent-service/data/raw/kb/` 有 14 份源文件，文件名与 `documents.doc_name` 完全一致（集合 diff 为空）。
- `agent-service/baseline/` 已存在，内含 `test-baseline.md`；本变更新增两个同级文件。

## Goals / Non-Goals

**Goals:**

- 产出可复核的只读数据快照：计数、每个文档的父块数、源文件 SHA-256、文档与文件对应关系。
- 用 `sha256sum -c` 可直接校验 `corpus.sha256`。
- 用操作前后计数一致证明冻结过程没有改动数据库。

**Non-Goals:**

- 不修复、补录、重灌数据，不运行 `scripts/ingest_rag.py`。
- 不冻结 Milvus 向量集合、不复制源文件内容、不备份数据库。
- 不修改 `app/`、测试、部署配置或 `.gitignore`。
- 不提交 git、不推送远端。

## Decisions

1. **通过 `docker exec wattsentry-postgres psql -U wattsentry -d wattsentry` 读取数据库，并在 `BEGIN READ ONLY; ... COMMIT;` 中执行。**
   理由：容器名与端口已确认，docker exec 不需要读取 `.env` 或记录连接密码，`READ ONLY` 事务从机制上阻止写操作。备选：用应用 `settings` 走 127.0.0.1:5433，需要读取 `.env` 且更容易误执行写语句。

2. **计数取全表 `count(*)`，不按 `status` 过滤，同时记录状态分布。**
   冻结应反映表里实际内容；当前恰好全部为 `active`。备选：只统计 active，会掩盖非 active 数据的存在。

3. **文档与源文件按文件名精确匹配，并双向列出差集。**
   匹配键为 `documents.doc_name` 与 `data/raw/kb/` 下的 basename，区分大小写。输出「数据库有、文件无」与「文件有、数据库无」两类未匹配项；当前两者都应为空。备选：忽略扩展名或模糊匹配，会把真实缺失隐藏成“已匹配”。

4. **指纹文件采用标准 `sha256sum` 格式，路径相对于 `agent-service/`。**
   每行 `<sha256>  data/raw/kb/<file>`，按文件名排序，共 14 行；在 `agent-service/` 下执行 `sha256sum -c baseline/corpus.sha256` 即可校验。备选：绝对路径不可移植；JSON 需要额外解析，不能直接用系统工具复核。

5. **`data-freeze.md` 固定包含六部分：冻结时间与环境、操作前后计数、精确 SQL、每文档父块分布、14 份文档对应表（doc_id/doc_name/sha256/父块数/匹配状态）、未匹配项。**
   文档里不写连接串、密码或 `.env` 内容。备选：只写一个总数，无法回答“124 个子块从哪来”。

6. **计数在冻结开始和结束时各取一次，要求完全相等（14 / 124）。**
   若实施时发现数量漂移或出现重复 `doc_name`，暂停并记录实际值，等待确认，不把漂移后的状态写成基线。

7. **指纹写完后立即用 `sha256sum -c` 复核一次。**
   防止计算与写文件之间源文件被改动；复核失败则暂停。

## Risks / Trade-offs

- [数据库不可用或容器名变化] → 先 `docker ps` 确认；不可用则暂停，退回用户确认连接方式，不尝试重启或修改容器。
- [计数在冻结期间漂移] → 前后两次计数对比；不一致则暂停并报告差值。
- [`doc_name` 重复或包含路径分隔符] → 先查 `count(*)` 与 `count(DISTINCT doc_name)`；重复则暂停，避免一对一映射产生歧义。
- [源文件在哈希期间被修改] → 写完后 `sha256sum -c` 复核；失败则重新冻结并说明。
- [基线文件泄露敏感信息] → 只记录文件名、哈希、计数与 SQL，不记录连接凭据。
- [工作区已有上一个 change 的归档移动未提交] → 本变更只新增 `agent-service/baseline/` 下两个文件，不混入无关改动；是否提交由用户决定。

## Migration Plan

- 纯新增文档，无迁移。回滚：删除 `agent-service/baseline/data-freeze.md` 与 `corpus.sha256`。
- 数据库与源文件均不变；后续如需将其纳入 `baseline-v1` 之后的提交，由用户确认。

## Open Questions

无。
