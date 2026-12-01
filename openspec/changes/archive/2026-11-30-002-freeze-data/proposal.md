# Proposal

## Why

代码已有 `baseline-v1`，但知识库数据没有基线：数据库里有多少文档、多少父块，这些父块来自哪些源文件，源文件是否被人改动过，目前都无法核验。做一个只读的数据冻结，把「数据库计数 + 源文件指纹 + 对应关系」固定下来，后续重灌、换库或排查检索结果变化时才有对照基准。

## What Changes

- 只读查询当前数据库：`documents` 14 行、`parent_chunks` 124 行（均为操作前的实测值）。
- 从 `agent-service/data/raw/kb/` 统计源文件：当前 14 份，文件名与 `documents.doc_name` 一一对应。
- 对 14 份源文件逐个计算 SHA-256，生成 `agent-service/baseline/corpus.sha256`（14 行，按文件名排序，可用 `sha256sum -c` 校验）。
- 生成 `agent-service/baseline/data-freeze.md`，写清：
  - `documents` 与 `parent_chunks` 的计数和精确 SQL；
  - 124 个父块从 `parent_chunks` 表查询、按 `doc_id`/`doc_name` 归属到 14 份文档的分布；
  - 14 份文档与源文件的对应关系（doc_id、doc_name、sha256、父块数）；
  - 未匹配项（当前应两侧均为空），以及对不上的原因说明。
- **只读约束**：不执行 INSERT/UPDATE/DELETE/COPY，不重灌、不调用入库脚本；查询放在 `BEGIN READ ONLY; ... COMMIT;` 事务中，并在操作前后各取一次计数证明未变。
- 不修改 `app/`、测试、数据库结构或部署配置；只新增上述两个基线文件。

## Capabilities

### New Capabilities

无。本变更只做数据冻结文档与指纹文件，不改变系统可观测行为。

### Modified Capabilities

无。现有能力的 requirement 不变。

## Impact

- 新增文件：`agent-service/baseline/corpus.sha256`、`agent-service/baseline/data-freeze.md`。
- 读取：PostgreSQL `wattsentry` 库的 `documents`、`parent_chunks` 表；`agent-service/data/raw/kb/` 下的 14 份源文件。
- 不写入数据库、不重灌、不修改源文件；数据库连接使用本机已有的 `wattsentry-postgres` 容器（`127.0.0.1:5433`）。
- 不记录任何数据库密码或 `.env` 内容到基线文件。

## 验收口径（问号已按实测值填实）

- `corpus.sha256` 至少 **14** 行；**14** 份文档各至少一条指纹。
- 操作前后数量仍是 **documents = 14**、**parent_chunks = 124**。
- `data-freeze.md` 写清 **124** 个子块的查询来源（`parent_chunks` 表与 SQL）、14 份文档的源文件对应关系，以及未匹配项（当前应为空）。
- 统计的 **14** 份文档都有指纹。

## 假设

- 基线文件放在 `agent-service/baseline/`，与已有 `test-baseline.md` 同级。
- 文档与源文件按文件名精确匹配（`documents.doc_name` == 源文件 basename）；当前 14/14 完全一致，不做模糊匹配。
- `corpus.sha256` 的路径相对于 `agent-service/`（形如 `data/raw/kb/<file>`），便于在 `agent-service/` 下执行 `sha256sum -c baseline/corpus.sha256`。
- 计数取值时点为 2026-11-30；若实施时数据库已被改动，记录实测值并暂停确认，而不是把漂移后的数据当作基线。
