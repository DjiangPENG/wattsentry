# Proposal

## Why

当前仓库只有基础设施的 compose：Postgres 与 Milvus 分别由两个 compose 文件启动，后端靠 `uv sync` 在宿主机跑，前端靠 `npm run dev` 跑，部署一台新机器需要手工准备 Python 3.14、uv、Node 与两套 compose，且 `deploy/docker-compose.yml` 里的 `postgres` 仍是旧 Rano 的数据库，与 WattSentry 的库结构不一致。把后端、前端做成镜像并纳入同一套 compose，才能一条命令起完整栈，也让部署环境与开发机的端口、网络和健康探针保持一致。

## What Changes

- 新增 `agent-service/Dockerfile`：单阶段构建，使用带 uv 的 Python 3.14 镜像；`uv sync --frozen --no-dev` 安装运行依赖，跳过 `notebook` 所在的 dev 组；镜像内保留 `repo/agent-service` 布局，使 `app/core/config.py` 的 `APP_ROOT` 仍指向 `agent-service`；`APP_HOST=0.0.0.0`，默认监听 8300。
- 新增仓库根 `.dockerignore`：排除 `.git`、虚拟环境、缓存、`node_modules`、`dist`、日志、notebook、原始知识库 `data/raw/kb`、`.env` 等，避免把密钥和大文件打进构建上下文。
- `deploy/docker-compose.yml` 增加两个服务：
  - `backend`：镜像 `${AGENT_IMAGE}`，`env_file` 读取 `../agent-service/.env`，以 `environment` 覆盖容器内地址（`DB_HOST=postgres`、`DB_PORT=5432`、`MILVUS_HOST=milvus`、`APP_HOST=0.0.0.0` 等），依赖 `postgres` 与 `milvus` 均 healthy，健康检查访问 `http://127.0.0.1:8300/health`，映射 `8300:8300`。
  - `frontend`：镜像 `${FRONTEND_IMAGE}`，`env_file` 兼容 `../frontend/.env` 缺失，`environment` 设置 `BACKEND_HOST=backend`、`BACKEND_PORT=8300`，依赖 `backend` healthy，健康检查访问 `http://127.0.0.1:80/`，映射 `5173:80`。
- `deploy/docker-compose.yml` 的 `postgres` 服务改造为 WattSentry 数据库：库/用户/密码默认 `wattsentry`、端口默认 5433、容器名 `wattsentry-postgres`、初始化脚本改为挂载 `./wattsentry/postgres/init`，不再启动旧 Rano 数据库。**BREAKING**：`deploy/docker-compose.yml` 不再启动 `rano-postgres`，旧 Rano 栈需另行保留其 compose。
- `deploy/.env.example` 新增 `AGENT_IMAGE`、`FRONTEND_IMAGE` 两个镜像键（该文件原先不存在，本次新建）。
- `frontend/Dockerfile` 的运行期 `BACKEND_PORT` 保持 8300（当前已是 8300，本次纳入变更以确保与 compose 的 `BACKEND_HOST=backend` 组合正确）。
- 不做：TLS 终止、CI/CD 构建流水线、模型权重打进镜像、检索与评测代码改动。

## Capabilities

### New Capabilities

- `container-deployment`: 用一套 compose 启动 WattSentry 完整栈：后端与前端镜像的构建约定、7 个服务的拓扑、启动依赖、健康检查、端口映射与容器内配置来源。

### Modified Capabilities

（无）

## Impact

- 新增：`agent-service/Dockerfile`、仓库根 `.dockerignore`、`deploy/.env.example`。
- 修改：`deploy/docker-compose.yml`（新增 backend/frontend，postgres 改为 WattSentry 库）、`frontend/Dockerfile`（核对运行期后端端口）。
- 部署行为：原有的 `deploy/wattsentry/docker-compose.yml` 仍可单独启动 Postgres，但与新的统一栈同时启动会占用同一 5433 端口，二选一。
- 文档：`CLAUDE.md` 与 `README.md` 中「只起 milvus、避免裸 `up -d` 连带旧 Rano Postgres」的描述在本变更后过时；本次不改文档，留待后续同步。
- 不影响：检索、评测代码与 CI/CD workflow。
