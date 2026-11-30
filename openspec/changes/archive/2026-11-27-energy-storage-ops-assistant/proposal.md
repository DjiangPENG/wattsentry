# Proposal

## Why

Rano 已经验证了「垂直文档知识库 + 带引用问答 + 生成可执行方案」的完整链路，但网优业务与 WattSentry 的储能运维业务不应共用同一套数据。现在以 WattSentry 作为独立产品落地储能运维场景：沿用现有前后端架构和 REST 接口，新建独立 PostgreSQL 数据库与独立 Milvus collection，不迁移、不覆盖原网优数据。

## What Changes

- 产品与工程标识从 Rano 改为 WattSentry：应用名、前端包名、页面标题、品牌标识、localStorage 会话键。
- **新增独立 PostgreSQL 服务** `wattsentry-postgres`：数据库 `wattsentry`、用户 `wattsentry`、独立数据卷、宿主端口 5433，不影响现有 `rano-postgres`。
- 新建独立 schema：`users`、`documents`、`chat_threads`、`parent_chunks`、`ops_plans`、`ops_plan_items`；LangGraph checkpoint 表由应用启动时自动创建在同一数据库。
- 新建 Milvus collection `wattsentry_docs`，复用现有 Milvus 服务，不与现有 `rano_docs_hf` 集合混检。
- 领域内容切换为储能运维：四类文档语义、种子数据、系统提示词、工具说明和前端文案。
- 内部命名从 `rano_*` 调整为 `ops_*` / `wattsentry_*`：模块、ORM 类、方案表、Agent 工具。
- 方案保存前在前端展示处置项确认弹窗，用户确认后通过现有 `/api/v1/chat` 的 `decision` 字段恢复执行；拒绝则不落库。
- 不修改 REST 接口路径与响应结构；不迁移原网优数据。
- **BREAKING**（仅开发环境）：前端 localStorage 会话键更换，旧演示登录态失效，需要重新登录。

## Capabilities

### New Capabilities

- `storage-ops-knowledge-base`: 储能运维知识库的文档分类契约、文档元数据语义、有效范围与实例数据隔离，确保四类文档能被展示、检索和引用。
- `storage-ops-advisor`: 面向储能运维的对话行为，包括设备画像追问、基于检索文档的回答、引用标注，以及生成并保存处置方案。

### Modified Capabilities

无。项目当前没有已建立的 spec 能力。

## Impact

- 部署：新增 `deploy/wattsentry/docker-compose.yml` 与 `deploy/wattsentry/postgres/init/`；现有 `deploy/docker-compose.yml` 保持不动。
- 配置：`.env` / `.env.example` 增加 WattSentry 数据源；`app/core/config.py` 的数据库默认值改为新库与 5433 端口。
- 后端：`app/agents/rano_advisor.py` 调整为 `advisor.py`；`app/modules/rano_plan` 调整为 `ops_plan`；ORM 类、表名和 `save_rano_plan` 工具名同步调整；checkpoint 连接指向新库。
- 前端：包名、HTML 标题、BrandMark、localStorage 键、文档类型标签、Hero 文案和建议问题。
- 数据：新库种子 14 份文档；储能知识库文档放入 `agent-service/data/raw/kb/`。
- 不变：`/api/v1/documents`、`/api/v1/chat-threads`、`/api/v1/chat` 的路径与响应结构，`/` 与 `/advisor` 页面路由，Agent 拓扑与 RAG 流程。
- 不在本次范围：旧数据处理与迁移、真实登录与权限、工单流程、控制指令下发、引用来源事件的前端消费（`additional_info` 接线）、模型微调。
