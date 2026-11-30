# Design

## Context

现状与约束（动机见 `proposal.md`）：

- 现有 `deploy/docker-compose.yml` 运行 `rano-postgres`（5432，卷 `postgres_data`）、etcd、MinIO、Milvus 与 Attu，这些服务被当前网优项目使用。
- 后端通过 `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` 连接业务库，通过同一个库的 `checkpoint_url` 保存 LangGraph 状态；向量写入 `RAG_COLLECTION` 指定的 Milvus collection。
- `documents.doc_type` 有 CHECK 约束，只允许 `manual`、`fault_guide`、`inspection`、`faq`；`DocumentRepository` 只返回 `status = 'active'` 的文档。
- REST 路径 `/api/v1/documents`、`/api/v1/chat-threads`、`/api/v1/chat` 和前端路由 `/`、`/advisor` 必须保持不变。
- 这次是全新数据库，没有历史数据迁移负担，因此内部表名可以一次性整理干净。

## Goals / Non-Goals

**Goals:**

- WattSentry 拥有独立的 PostgreSQL 数据库、数据卷和 Milvus collection。
- 原 Rano 数据与运行环境不被修改，可随时切回。
- 完成品牌与内部命名切换，同时保持 REST 契约和页面路由不变。
- 储能运维领域的文档、提示词与前端文案可直接落地。

**Non-Goals:**

- 不迁移旧网优数据，不在新旧库之间同步。
- 不复制 Milvus / etcd / MinIO 全套基础设施。
- 不做多租户、真实登录、工单、控制指令和模型微调。
- 不处理 `additional_info` 引用事件的前端接线。

## Decisions

### 1. 使用独立 PostgreSQL 容器，而不是在现有实例里建库

新增 `wattsentry-postgres`：数据库 `wattsentry`、用户 `wattsentry`、独立卷 `wattsentry_postgres_data`、宿主端口 `5433`。

理由：现有 `rano-postgres` 的初始化脚本只在空数据卷时执行，在已有实例中新建数据库需要额外的一次性脚本；独立容器则在生命周期、备份、重建和资源限制上完全隔离，回滚时只需停掉新容器。备选方案是在 `rano-postgres` 中 `CREATE DATABASE wattsentry`，资源更省，但与 Rano 共用故障域和运维窗口，且初始化流程更绕。

### 2. 复用 Milvus，用独立 collection 隔离

继续使用现有 Milvus（19530），通过 `RAG_COLLECTION=wattsentry_docs` 写入新集合；旧 `rano_docs_hf` 保留不动。

理由：Milvus 依赖 etcd、MinIO 和较多资源，为第二个领域再起一套成本过高；collection 已经能提供检索隔离。风险是共享进程资源，若后续需要独立扩缩容，再单独拆 Milvus。

```
+----------------------+       5433        +---------------------------+
|  WattSentry backend  | -----------------> | wattsentry-postgres       |
|  FastAPI + LangGraph |                    | - wattsentry DB           |
+----------+-----------+                    | - ops_plans / ops_items   |
           |                                | - LangGraph checkpoints   |
           | 19530                          +---------------------------+
           v
+----------------------+     wattsentry_docs
|  Shared Milvus       | -----------------> 新领域向量
|  (existing)          |     rano_docs_hf
+----------------------+ -----------------> 旧领域向量（保留）
```

### 3. 新库使用干净的表名与模块名

新库直接使用 `ops_plans`、`ops_plan_items`，不再沿用 `rano_plans`；对应 ORM 类改为 `OpsPlan`、`OpsPlanItem`，模块 `app/modules/rano_plan` 改为 `app/modules/ops_plan`，工具 `save_rano_plan` 改为 `save_ops_plan`。

核心表：

| 表 | 用途 | 关键列 |
|---|---|---|
| `users` | 演示用户 | `id`、`username`、`email`、`display_name` |
| `documents` | 文档元数据 | `doc_type`（四个允许值）、`version`、`applicable_scope`、`highlights`、`status` |
| `chat_threads` | 会话元数据 | `id`、`user_id`、`title`、时间戳 |
| `parent_chunks` | 父知识块 | `doc_id`、`section_path`、`content` |
| `ops_plans` | 处置方案 | `plan_name`、`scenario`、`user_profile`、`item_count`、`status` |
| `ops_plan_items` | 方案项 | `plan_id`、`doc_id`、`priority`、`action`、`expected_effect` |

LangGraph 的 `checkpoints`、`checkpoint_blobs`、`checkpoint_writes`、`checkpoint_migrations` 由 `AsyncPostgresSaver.setup()` 在启动时创建，放在同一数据库的 `public` schema。示例用户仍为 `id = 1`，与前端模拟登录保持一致。

### 4. 命名切换分两档执行

**P0（必须，影响运行与用户可见）：**

| 位置 | 旧 | 新 |
|---|---|---|
| 应用名 | Rano 网优助手 | WattSentry 储能运维助手 |
| 前端包名 | `rano-frontend` | `wattsentry-frontend` |
| 页面标题 / 品牌 | Rano | WattSentry |
| localStorage 键 | `rano-assistant-auth-v1` | `wattsentry-auth-v1` |
| Postgres 容器 | `rano-postgres` | `wattsentry-postgres` |
| 数据库 / 用户 | `rano` | `wattsentry` |
| 宿主端口 | `5432` | `5433` |
| 数据卷 | `postgres_data` | `wattsentry_postgres_data` |
| Milvus collection | `rano_docs_hf` | `wattsentry_docs` |

**P1（建议，内部一致性）：**

| 位置 | 旧 | 新 |
|---|---|---|
| 方案模块 | `app/modules/rano_plan` | `app/modules/ops_plan` |
| Agent 模块 | `app/agents/rano_advisor.py` | `app/agents/advisor.py` |
| ORM 类 | `RanoPlan` / `RanoPlanItem` | `OpsPlan` / `OpsPlanItem` |
| 上下文类 | `RanoAgentContext` | `AgentContext` |
| 工具名 | `save_rano_plan` | `save_ops_plan` |
| 表名 | `rano_plans` / `rano_plan_items` | `ops_plans` / `ops_plan_items` |

保持不动的部分：REST 路径、请求与响应字段、页面路由、Agent 拓扑、RAG 流程、四类 `doc_type` 取值。前端 `ChatMessage` 等类型也不因改名而调整。

### 5. 配置由 `.env` 驱动，默认值同步为新库

`app/core/config.py` 的 `DatabaseSettings` 默认值改为 `port=5433`、`name="wattsentry"`、`user="wattsentry"`；`APP_NAME` 改为 `WattSentry`；`RAG_COLLECTION` 默认值改为 `wattsentry_docs`。真实密码只放 `.env`，`.env.example` 给出占位值。

理由：默认值让本地启动不需要额外记忆参数，`.env` 仍可覆盖；避免把密码写进仓库。

### 6. 不做数据迁移，新库从种子开始

新库只执行 schema + `documents.seed.sql`，演示用户与 14 份文档直接插入。旧库保持原样。

理由：领域已经改变，旧文档元数据没有复用价值；迁移反而会引入 ID 冲突和不一致。

### 7. 采用可加可退的切换方式

旧容器、旧库、旧 collection 全程保留。新环境准备完成后，通过 `.env` 切换后端连接；回滚时恢复旧 `.env` 并重启。

理由：整个变更不包含破坏性操作，任何阶段都可以退回 Rano 环境。

### 8. checkpoint 与新业务库同库

`checkpoint_url` 与业务库指向同一个 `wattsentry` 数据库，使用 `psycopg` 驱动。

理由：会话状态与业务数据的事务边界一致，备份和恢复只需处理一个库；独立 schema 会增加连接参数与启动脚本复杂度，当前收益不足。

### 9. 方案保存通过 LangGraph interrupt 与前端确认完成

`save_ops_plan` 在落库前调用 `interrupt` 返回方案草稿；`ChatService` 将中断作为 SSE `interrupt` 事件推送，并在下一次请求中用 `Command(resume=...)` 恢复。前端展示方案项，用户确认后以 `decision: { action: "approve" }` 调用同一个 `/api/v1/chat`；拒绝则不保存。

理由：保留二次确认，且不新增 REST 接口；现有 `ChatRequest` 已支持 `message` / `decision` 二选一。备选方案是工具直接落库，少一步交互，但会让模型单方面写入方案。

前端需要同时处理实时流的 `interrupt` 事件和会话历史中的 `interrupt` 字段，避免刷新后无法继续确认。

## Risks / Trade-offs

- **5433 端口被占用** → 端口可通过 `WATTSENTRY_DB_PORT` 覆盖；启动前用 `ss -ltn` 检查。
- **多一个 Postgres 进程** → 资源开销有限；若开发机吃紧，可改用现有实例建库，但需要额外的一次性初始化脚本。
- **Milvus 共享导致资源争用** → 先按 collection 隔离；监控召回延迟，必要时再拆独立 Milvus。
- **改名遗漏导致运行期引用错误** → P1 改名后用 `grep -rn "rano"` 检查代码与配置，并跑通启动、文档列表和一轮对话。
- **旧 localStorage 会话失效** → 属于预期行为；前端首次访问重新登录即可。
- **新库 checkpoint 为空** → 历史会话从零开始，不迁移旧对话。
- **两套环境变量混淆** → 容器、卷、数据库名都带 `wattsentry` 前缀，`.env.example` 中标注用途。
- **文档授权与准确性** → 只使用有授权的厂商手册、国标行标和企业 SOP，元数据写清版本与适用设备。

## Migration Plan

1. 新增 `deploy/wattsentry/docker-compose.yml`，只包含 `wattsentry-postgres`，使用独立卷、5433 端口和 `deploy/wattsentry/postgres/init/` 初始化目录。
2. 编写 `01-init-schema.sql`，创建六张业务表、索引和 CHECK 约束；启动容器并确认表结构。
3. 执行 `documents.seed.sql`，确认四类文档数量为 4/3/4/3，旧 Rano 文档不在新库中。
4. 更新 `.env` 与 `.env.example`：`APP_NAME=WattSentry`、`DB_*=wattsentry/5433`、`RAG_COLLECTION=wattsentry_docs`。
5. 完成 P0 品牌改名与 P1 内部命名调整，确认后端可以启动且 `/health` 正常。
6. 将储能 Markdown 文档放入 `data/raw/kb/`，运行 `scripts/ingest_rag.py`，确认新 collection 与父块写入。
7. 更新提示词、工具说明和前端文案，完成端到端验收。
8. 验证 REST 接口与变更前一致，并确认 `rano-postgres`、`rano_docs_hf` 未被修改。

回滚：停止 WattSentry 后端，恢复旧 `.env`，重新启动即可回到 Rano 环境；新容器与新 collection 可以保留或单独删除。

## Open Questions

- 是否把仓库根目录从 `rano/` 改名为 `wattsentry/`？建议在功能验收完成后单独执行，避免中途影响脚本与 IDE 配置。
- 首批储能文档最终选用哪些厂商手册，是否具备内部使用授权？（只影响内容来源，不改变方案）
