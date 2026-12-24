# Proposal

## Why

WattSentry 的完整服务栈目前无法用一条 compose 命令从零启动：backend/frontend 只有 `image:` 没有 `build:`，Postgres 数据卷被声明为 external 必须先单独起另一个 compose，`deploy/milvus/user.yaml` 被 `.gitignore` 排除，数据库密码要在两份 `.env` 里手工保持一致，容器内还需要离线可用的 Qwen3-Embedding 权重。目标是把这些前置条件收进 `deploy/docker-compose.yml` 与仓库，做到填一次 env 后一条命令起全套。

## What Changes

- `deploy/docker-compose.yml` 为 `backend` 与 `frontend` 增加 `build:` 定义（构建上下文为仓库根），同时保留 `AGENT_IMAGE` / `FRONTEND_IMAGE` 环境变量覆盖镜像标签；`docker compose up -d --build` 可一次完成构建与启动。
- Postgres 数据卷改为 compose 管理的命名卷，由统一栈首次启动时创建并自动执行 `deploy/wattsentry/postgres/init/` 的建表与种子脚本，不再依赖 `deploy/wattsentry/docker-compose.yml` 预建 external 卷。
- 仓库新增不含密钥的 `deploy/milvus/user.yaml.example` 模板；`deploy/milvus/user.yaml` 继续被 `.gitignore` 忽略，由使用者在首次启动前从模板复制并填入 DashScope Key，不再依赖「别人机器上已存在该文件」。
- 数据库密码统一来源：`backend` 通过 compose 的 `WATTSENTRY_DB_PASSWORD` 注入覆盖，不再要求与 `agent-service/.env` 的 `DB_PASSWORD` 手工同步；其余密钥仍来自 `agent-service/.env`。
- `backend` 挂载 Qwen3-Embedding 模型缓存卷（保持 `HF_OFFLINE=true` 语义），容器内可直接加载宿主机已有缓存，避免启动时报找不到模型。
- 更新 README 与 CLAUDE.md 的启动步骤，收敛为「复制并填写 env → 一条 `docker compose up -d --build`」。

## Capabilities

### New Capabilities

无。本次变更只调整容器部署的行为约定，不引入新的系统能力。

### Modified Capabilities

- `container-deployment`: 修改「统一服务拓扑」（compose 内声明构建，一条 `--build` 命令即可启动全部服务）、「容器内配置来源」（数据库密码单一来源、模型缓存卷）与「统一栈使用 WattSentry 数据库」（数据卷由统一栈创建并在首次启动完成初始化），并明确 Milvus 自定义配置由脱敏模板在本地生成、密钥不入库。

## Impact

- 部署文件：`deploy/docker-compose.yml`、`deploy/.env.example`、`deploy/milvus/user.yaml.example`、`.gitignore`。
- 文档：`README.md`、`CLAUDE.md`（启动顺序与卷相关说明）。
- 现有部署：已存在的 `wattsentry_wattsentry_postgres_data` 卷与正在运行的容器需要兼容或提供一次性迁移说明，否则会新建空库。
- 依赖与代码：不改变后端 API、端口、镜像内部结构与测试；backend 仍需 `agent-service/.env` 提供 API Key 等密钥。
- 外部服务：不新增出网依赖；离线模型权重需由使用者准备或由构建步骤预热（具体方式在设计阶段确定）。
