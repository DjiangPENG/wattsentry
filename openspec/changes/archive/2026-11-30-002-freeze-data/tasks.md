# Tasks

## 1. 只读计数与对应关系

- [x] 1.1 确认 `wattsentry-postgres` 容器在线，在 `BEGIN READ ONLY; ... COMMIT;` 事务中查询 `SELECT count(*) FROM documents;` 与 `SELECT count(*) FROM parent_chunks;`，验证：输出 `documents = 14`、`parent_chunks = 124`；若容器不可用或数量不符，暂停并报告实际值
- [x] 1.2 在只读事务中查询每个文档的父块数（`GROUP BY doc_id, doc_name`）与 `status` 分布，验证：14 个文档的父块数分别为 10/8/8/9/11/8/9/8/8/10/9/7/6/13，合计 124，`status` 全部为 `active`
- [x] 1.3 对比 `documents.doc_name` 与 `agent-service/data/raw/kb/` 的文件名，做双向差集，验证：数据库 14 个名称、文件 14 个 basename，两个差集均为空；同时 `count(*) = count(DISTINCT doc_name)` 在 `documents` 与 `parent_chunks` 中都成立（14 = 14）

## 2. 生成源文件指纹

- [x] 2.1 对 `agent-service/data/raw/kb/` 下 14 份源文件计算 SHA-256，按文件名排序写入 `agent-service/baseline/corpus.sha256`，每行格式为 `<sha256>  data/raw/kb/<file>`，验证：文件恰有 14 行，14 个文件名与 `documents.doc_name` 集合完全一致
- [x] 2.2 校验指纹文件，验证：在 `agent-service/` 下执行 `sha256sum -c baseline/corpus.sha256`，14 行全部 `OK`

## 3. 生成数据冻结文档

- [x] 3.1 生成 `agent-service/baseline/data-freeze.md`，包含冻结时间与环境、操作前后计数、精确 SQL、每文档父块分布、14 份文档对应表（doc_id、doc_name、sha256、父块数、匹配状态）、未匹配项，验证：文档明确写出 `documents = 14`、`parent_chunks = 124`、124 个子块来自 `parent_chunks` 表及其 SQL，且对应表有 14 行
- [x] 3.2 校验文档中的 14 个 doc_name 与数据库集合一致，且每个名称都有非空 sha256，验证：从文档对应表提取的名称集合与 `SELECT doc_name FROM documents` 的集合 diff 为空，sha256 列无空值
- [x] 3.3 明确写出未匹配项，验证：文档中「数据库有、文件无」与「文件有、数据库无」两节均标记为“无”；若存在未匹配，逐条列出并说明原因，不得省略

## 4. 只读与收尾验证

- [x] 4.1 冻结结束后再次在只读事务中查询两项计数，验证：仍为 `documents = 14`、`parent_chunks = 124`，与 1.1 完全一致；本变更未执行任何 INSERT/UPDATE/DELETE/COPY 或入库脚本
- [x] 4.2 检查工作区改动范围，验证：`git status --short` 中新增文件仅 `agent-service/baseline/data-freeze.md` 与 `agent-service/baseline/corpus.sha256`（其他变更应仅为上一个 change 的归档移动），`agent-service/app/`、`pyproject.toml`、数据库和源文件均无改动
- [x] 4.3 运行 `openspec validate 002-freeze-data --strict`，验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 是否把两个基线文件提交进 git 由用户单独确认。
