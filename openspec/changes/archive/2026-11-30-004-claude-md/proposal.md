# Proposal

## Why

启动和约束信息目前散落在根 README、`agent-service/README.md`、`package.json`、Compose 文件和 `.gitignore` 里。新接手的人或 agent 要读多个文件才能确认端口、依赖、启动顺序和不能碰的东西；缺少一份入口文档，容易漏步骤或误操作。

## What Changes

- 新增仓库根 `CLAUDE.md`，固定四块内容：
  1. **项目概览**：技术栈、目录职责、最短启动顺序（基础设施 → 后端 → 前端 → 健康检查）。
  2. **常用命令**：Postgres Compose、Milvus Compose、后端启动、前端启动、pytest、健康检查。
  3. **代码约定**：Python 统一用 `-X utf8`；后端端口 `8300`、前端开发端口 `5173`；配置从 `.env` 读取（pydantic-settings / `VITE_*`），不硬编码密钥与地址。
  4. **禁区**：`.env`、`deploy/milvus/user.yaml`、`agent-service/data/raw/kb/` 不提交；Milvus 集合 `wattsentry_docs`（即需求中说的 `wattsentry_collection`）不重灌、不清空、不重建。
- 命令写成可直接复制执行的形态，并注明工作目录、前置依赖和预期结果。
- 只新增 `CLAUDE.md`，不修改代码、依赖、Compose、`.env` 或 `.gitignore`。

## Capabilities

### New Capabilities

无。本变更只新增开发入口文档，不改变系统运行行为。

### Modified Capabilities

无。现有能力的 requirement 不变。

## Impact

- 新增文件：仓库根 `CLAUDE.md`。
- 不修改后端、前端、数据库、Milvus、部署配置或已有基线文件。
- 文档内容以当前实际配置为准：后端 `127.0.0.1:8300`、前端 `127.0.0.1:5173`、Postgres `127.0.0.1:5433`、Milvus `wattsentry_docs`。

## 验收口径

- `CLAUDE.md` 包含四块：项目概览、常用命令、代码约定、禁区。
- 文档中的命令可直接执行：Compose 配置校验通过、pytest 全绿、健康检查命令可用、前端脚本存在。
- 另一个 agent 只读 `CLAUDE.md` 就能按顺序启动基础设施、后端和前端，并知道 `.env` 需要哪些配置、端口分别是什么。

## 假设

- 「写四块」按「项目概览 + 常用命令 + 代码约定 + 禁区」理解；新增的项目概览用于满足「只读它就能启动项目」。
- 实际集合名是 `wattsentry_docs`；文档使用真实名称，并注明需求中的 `wattsentry_collection` 指同一集合。
- `CLAUDE.md` 放在仓库根，与 OpenSpec、README 同级。
- 后端 `.env` 已存在并包含密钥；文档只说明必需变量，不写入任何真实值。
