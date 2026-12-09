# container-deployment Specification

## Purpose

定义 WattSentry 后端与前端镜像的构建约定，以及用一套 compose 启动完整服务栈时的拓扑、启动依赖、健康检查、端口与配置来源，使部署机不依赖宿主机的 Python 与 Node 环境。

## Requirements

### Requirement: 后端镜像构建

系统 SHALL 提供可独立构建的后端镜像：单阶段构建，使用 uv 安装运行依赖并跳过 `notebook` 所在的开发依赖组；镜像内 MUST 保留 `repo/agent-service` 目录布局，使应用从 `agent-service` 下读取配置与资源；容器内应用 MUST 默认监听 `0.0.0.0:8300`。

#### Scenario: 构建并启动后端镜像

- **WHEN** 以仓库根为构建上下文、使用 `agent-service/Dockerfile` 构建镜像并启动容器
- **THEN** 镜像构建成功，应用监听 `0.0.0.0:8300`，容器内不包含 notebook 依赖

#### Scenario: 镜像内不携带密钥与原始知识库

- **WHEN** 检查构建上下文中被排除的内容
- **THEN** `.env`、`data/raw/kb/`、虚拟环境、日志与缓存均不进入镜像

### Requirement: 前端镜像后端地址

前端镜像 SHALL 在生产模式下把 `/api/` 反向代理到 compose 内的 `backend` 服务，后端端口 MUST 为 8300，并以 80 端口对外提供静态页面。

#### Scenario: 容器内 API 代理

- **WHEN** 前端容器收到 `/api/` 请求
- **THEN** 请求被代理到 `backend:8300`，而不是宿主机回环地址或开发端口

### Requirement: 统一服务拓扑

`deploy/docker-compose.yml` SHALL 一次启动 7 个服务：`postgres`、`etcd`、`minio`、`milvus`、`attu`、`backend`、`frontend`。`backend` 与 `frontend` MUST 使用环境变量 `${AGENT_IMAGE}`、`${FRONTEND_IMAGE}` 指定镜像，不在 compose 中硬编码镜像标签。

#### Scenario: 一条命令起完整栈

- **WHEN** 构建两个应用镜像并执行 `docker compose -f deploy/docker-compose.yml up -d`
- **THEN** 7 个服务均处于 up 状态，`backend` 与 `frontend` 使用环境变量给出的镜像

### Requirement: 启动依赖顺序

`backend` SHALL 仅在 `postgres` 与 `milvus` 均为 healthy 后启动；`frontend` SHALL 仅在 `backend` 为 healthy 后启动。

#### Scenario: 依赖健康后才启动

- **WHEN** compose 启动服务栈
- **THEN** `backend` 在 Postgres 与 Milvus 健康前保持等待，`frontend` 在 `backend` 健康前保持等待

### Requirement: 健康检查与端口

`postgres`、`etcd`、`minio`、`milvus`、`backend`、`frontend` 六个服务 MUST 定义 healthcheck 并达到 healthy；`attu` MUST 正常运行但不需要 healthcheck。`backend` 健康检查 MUST 访问 `/health`，`frontend` 健康检查 MUST 访问容器内的 80 端口。宿主机 MUST 能通过 8300 访问后端、通过 5173 访问前端。

#### Scenario: 健康状态与端口可访问

- **WHEN** 服务栈启动完成
- **THEN** 6 个服务显示 `healthy`、`attu` 显示 `running`，`http://127.0.0.1:8300/health` 返回 `{"status":"ok"}`，`http://127.0.0.1:5173` 返回前端页面

### Requirement: 容器内配置来源

`backend` SHALL 通过 `env_file` 读取 `agent-service/.env` 提供密钥与业务配置，并用容器内服务名覆盖数据库与 Milvus 地址；`frontend` SHALL 接受可选的 `frontend/.env`，并在缺失时仍能启动。

#### Scenario: 使用 compose 内的服务地址

- **WHEN** `backend` 在容器内读取数据库与 Milvus 配置
- **THEN** 数据库主机为 `postgres`、端口为 5432，Milvus 主机为 `milvus`，即使 `.env` 中填写的是宿主机地址

#### Scenario: 前端本地环境文件缺失

- **WHEN** `frontend/.env` 不存在
- **THEN** `frontend` 服务仍能启动，并按 compose 设置的 `backend:8300` 代理 API

### Requirement: 统一栈使用 WattSentry 数据库

统一 compose 中的 `postgres` SHALL 提供 WattSentry 数据库：默认库与用户为 `wattsentry`，初始化脚本挂载 `deploy/wattsentry/postgres/init`，宿主机端口默认 5433。该栈 MUST NOT 启动旧 Rano 的数据库容器或挂载其初始化脚本。

#### Scenario: 首次启动创建业务库

- **WHEN** 首次以空数据卷启动统一栈的 `postgres`
- **THEN** 数据库与用户为 `wattsentry`，`deploy/wattsentry/postgres/init` 中的建表与种子脚本被执行，且不存在旧 Rano 的数据库容器
