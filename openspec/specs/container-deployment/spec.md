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

`deploy/docker-compose.yml` MUST 在顶层声明 `name: wattsentry` 以与宿主其它 compose 项目隔离，并 SHALL 一次启动 8 个服务：`postgres`、`etcd`、`minio`、`milvus`、`attu`、`backend`、`frontend`、`cloudflared`。`backend` 与 `frontend` MUST 在 compose 中声明 `build`：`backend` 以仓库根为构建上下文并使用 `agent-service/Dockerfile`；`frontend` 以 `frontend/` 为构建上下文并使用其 `Dockerfile`。镜像标签仍 MUST 可由环境变量 `${AGENT_IMAGE}`、`${FRONTEND_IMAGE}` 指定（未设置时使用默认标签）；执行 `docker compose -f deploy/docker-compose.yml up -d --build` MUST 无需预先手工构建即可启动完整栈。

#### Scenario: 一条命令起完整栈

- **WHEN** 在已准备配置文件的仓库中执行 `docker compose -f deploy/docker-compose.yml up -d --build`
- **THEN** compose 先构建 `backend` 与 `frontend` 镜像，随后 8 个服务均处于 up 状态，无需单独执行 `docker build`

#### Scenario: 项目名与其它 compose 项目隔离

- **WHEN** 在 `deploy/docker-compose.yml` 上执行 compose 命令
- **THEN** 容器与网络归属于项目 `wattsentry`，不会与其它使用 `deploy` 项目的容器（例如 docmost）互相接管

#### Scenario: 环境变量覆盖镜像标签

- **WHEN** 执行 compose 前设置 `AGENT_IMAGE` 或 `FRONTEND_IMAGE`
- **THEN** 构建出的应用镜像使用环境变量给出的标签，而不是默认标签

### Requirement: 启动依赖顺序

`backend` SHALL 仅在 `postgres` 与 `milvus` 均为 healthy 后启动；`frontend` SHALL 仅在 `backend` 为 healthy 后启动。

#### Scenario: 依赖健康后才启动

- **WHEN** compose 启动服务栈
- **THEN** `backend` 在 Postgres 与 Milvus 健康前保持等待，`frontend` 在 `backend` 健康前保持等待

### Requirement: 健康检查与端口

`postgres`、`etcd`、`minio`、`milvus`、`backend`、`frontend` 六个服务 MUST 定义 healthcheck 并达到 healthy；`attu` 与 `cloudflared` MUST 正常运行但不需要 healthcheck。`backend` 健康检查 MUST 访问 `/health`，`frontend` 健康检查 MUST 访问容器内的 80 端口。宿主机 MUST 能通过 8300 访问后端、通过 5173 访问前端。

#### Scenario: 健康状态与端口可访问

- **WHEN** 服务栈启动完成
- **THEN** 6 个服务显示 `healthy`、`attu` 与 `cloudflared` 显示 running，`http://127.0.0.1:8300/health` 返回 `{"status":"ok"}`，`http://127.0.0.1:5173` 返回前端页面

### Requirement: 容器内配置来源

`backend` SHALL 通过 `env_file` 读取 `agent-service/.env` 提供密钥与业务配置，并用容器内服务名覆盖数据库与 Milvus 地址；数据库口令 MUST 由 compose 从 `${WATTSENTRY_DB_PASSWORD}` 注入并覆盖 `agent-service/.env` 中的同名值，使 `deploy/.env` 成为数据库口令的唯一来源。`frontend` SHALL 接受可选的 `frontend/.env`，并在缺失时仍能启动。

#### Scenario: 使用 compose 内的服务地址

- **WHEN** `backend` 在容器内读取数据库与 Milvus 配置
- **THEN** 数据库主机为 `postgres`、端口为 5432，Milvus 主机为 `milvus`，即使 `.env` 中填写的是宿主机地址

#### Scenario: 前端本地环境文件缺失

- **WHEN** `frontend/.env` 不存在
- **THEN** `frontend` 服务仍能启动，并按 compose 设置的 `backend:8300` 代理 API

#### Scenario: 数据库口令由 compose 注入

- **WHEN** `deploy/.env` 与 `agent-service/.env` 中的数据库口令不一致时启动统一栈
- **THEN** `backend` 容器内的数据库口令等于 `deploy/.env` 的 `WATTSENTRY_DB_PASSWORD`，且能正常连接 `postgres`

### Requirement: 统一栈使用 WattSentry 数据库

统一 compose 中的 `postgres` SHALL 提供 WattSentry 数据库：默认库与用户为 `wattsentry`，初始化脚本挂载 `deploy/wattsentry/postgres/init`，宿主机端口默认 5433。该栈 MUST NOT 启动旧 Rano 的数据库容器或挂载其初始化脚本。Postgres 数据卷 MUST 声明为普通命名卷并固定名称为 `wattsentry_wattsentry_postgres_data`，MUST NOT 声明为 external；卷无效时首次启动 MUST 自动执行初始化脚本，同名卷已存在时 MUST 复用之且不重放初始化脚本。

#### Scenario: 首次启动创建业务库

- **WHEN** 以空数据卷启动统一栈的 `postgres`
- **THEN** 数据库与用户为 `wattsentry`，`deploy/wattsentry/postgres/init` 中的建表与种子脚本被执行，且不存在旧 Rano 的数据库容器

#### Scenario: 复用已有数据卷

- **WHEN** 宿主机已存在 `wattsentry_wattsentry_postgres_data` 卷并启动统一栈
- **THEN** `postgres` 挂载该卷，原有数据可见，初始化脚本不重放

### Requirement: 持久化模型缓存挂载

`backend` SHALL 以只读方式把宿主 HuggingFace 缓存目录挂载到容器内 `/root/.cache/huggingface`，宿主目录路径 MUST 可通过 `HF_CACHE_DIR` 配置；容器内 MUST 保持离线加载语义，不得因无法联网下载模型而启动失败。

#### Scenario: 使用宿主已缓存的模型离线启动

- **WHEN** 宿主缓存目录中存在 Qwen3-Embedding 权重且 `HF_CACHE_DIR` 指向该目录时启动统一栈
- **THEN** `backend` 从挂载的缓存加载 embedding 模型，不发起模型下载请求

#### Scenario: 自定义模型缓存路径

- **WHEN** 在 `deploy/.env` 中设置 `HF_CACHE_DIR` 为其它目录
- **THEN** `backend` 挂载该目录到 `/root/.cache/huggingface`

### Requirement: Milvus 自定义配置模板

仓库 MUST 提供不含密钥的 `deploy/milvus/user.yaml.example` 模板；含 DashScope 密钥的 `deploy/milvus/user.yaml` MUST NOT 进入版本库，由部署者在首次启动前复制模板并填入密钥生成。统一栈的 `milvus` 服务 MUST 以只读方式挂载 `deploy/milvus/user.yaml`。

#### Scenario: 版本库只包含脱敏模板

- **WHEN** 检查新克隆仓库的 `deploy/milvus/` 目录与 `.gitignore`
- **THEN** 存在含占位符的 `user.yaml.example`，不存在含真实密钥的 `user.yaml`，且 `user.yaml` 被忽略

#### Scenario: 本地生成配置后 Milvus 启动

- **WHEN** 部署者从模板生成 `deploy/milvus/user.yaml` 并填入有效密钥后启动统一栈
- **THEN** `milvus` 以只读方式挂载该文件并加载其中的重排提供方配置

### Requirement: Attu 端口可配置

统一栈中 `attu` 的宿主机端口 MUST 可通过 `ATTU_PORT` 配置，默认值 MUST 为 3001，以避免与宿主上占用 3000 端口的其它服务冲突。

#### Scenario: 默认避开 3000 端口

- **WHEN** 未设置 `ATTU_PORT` 且宿主 3000 端口已被其它服务占用时启动统一栈
- **THEN** `attu` 绑定宿主机 3001 端口并正常运行

#### Scenario: 自定义 Attu 端口

- **WHEN** 在 `deploy/.env` 设置 `ATTU_PORT` 为其它空闲端口
- **THEN** `attu` 绑定该自定义端口

### Requirement: Cloudflare 命名隧道

统一栈 SHALL 包含 `cloudflared` 服务：使用宿主机网络，读取 `CLOUDFLARED_CONFIG_DIR`（默认 `/home/deploy/.cloudflared`）中的命名隧道配置并以 HTTP/2 协议连接 Cloudflare，将配置的域名转发到宿主机 HTTPS 入口；服务 MUST 随统一栈启动并配置自动重启。

#### Scenario: 启动统一栈恢复公网域名

- **WHEN** `CLOUDFLARED_CONFIG_DIR` 下存在有效的命名隧道配置且统一栈启动
- **THEN** `cloudflared` 注册 HTTP/2 隧道连接，`https://demo.wattsentry.com.de` 访问到本机 HTTPS 入口并返回正常响应

#### Scenario: 隧道配置目录可覆盖

- **WHEN** 在 `deploy/.env` 中设置 `CLOUDFLARED_CONFIG_DIR` 为其它目录
- **THEN** `cloudflared` 挂载该目录为容器内配置目录
