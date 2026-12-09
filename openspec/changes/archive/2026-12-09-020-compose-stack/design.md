# Design

## Context

参见 proposal.md 的 Why。当前状态与约束：

- `deploy/docker-compose.yml` 有 5 个服务：`postgres`（容器 `rano-postgres`，`rano` 库，端口 5432）、`etcd`、`minio`、`milvus`、`attu`，同一 `rano-net` 网络。`deploy/postgres/init` 是旧 Rano 的初始化脚本。
- `deploy/wattsentry/docker-compose.yml` 单独启动 `wattsentry-postgres`（5433，库/用户 `wattsentry`），初始化脚本在 `deploy/wattsentry/postgres/init/`，目前已有三份迁移脚本在 `deploy/wattsentry/postgres/migrations/`。
- 后端通过 `app/core/config.py` 的 `APP_ROOT = parents[2]` 定位 `agent-service` 目录，从其中的 `.env` 读取（pydantic-settings），并写 `logs/backend.lock` 做单实例锁；入口是 `python -X utf8 -m app.main`，监听 `settings.app.host/port`，`/health` 只检查进程，`/ready` 才检查 Postgres 与 Milvus。
- `agent-service/pyproject.toml` 要求 Python >=3.14；`notebook` 只在 `[dependency-groups].dev`；`torch` 在 Linux 上从 `pytorch-cu128` 索引安装。
- 前端 `frontend/Dockerfile` 已是 node 构建 + nginx 运行；`nginx.conf` 是模板，读取 `BACKEND_HOST`/`BACKEND_PORT`，当前 `BACKEND_PORT=8300`。`frontend/.dockerignore` 已存在，根 `.dockerignore` 不存在。
- 宿主机 Docker 29 + Compose 2.40；Docker Hub 在部分环境需要走华为 SWR 镜像（项目既有经验），`ghcr.io` 可达性未验证。
- 本机只有 4GB 显存，开发 `.env` 使用 `RAG_EMBEDDING_DEVICE=cpu`；容器没有 GPU 直通。

## Goals / Non-Goals

**Goals:**

- 同一套 `deploy/docker-compose.yml` 拉起 7 个服务，部署机不需要 Python/Node。
- 后端镜像保持仓库布局，配置仍由 `agent-service/.env` 提供，密钥不进镜像。
- compose 内的服务地址覆盖 `.env` 中的宿主机回环地址，容器之间按服务名通信。
- 统一栈的 Postgres 就是 WattSentry 业务库，不再混入旧 Rano 数据。

**Non-Goals:**

- 把模型权重烘焙进镜像或给容器透传 GPU。
- TLS 终止、镜像仓库推送与 CI/CD 构建流水线。
- 清理 `rano-net`、`rano-etcd` 等历史命名（超出本次范围）。
- 修改检索、评测与业务代码。

## Decisions

### 1. 运行阶段用 Python 3.14 slim，uv 二进制由官方镜像的构建阶段提供

**选择**：运行阶段 `FROM python:3.14-slim`；另设一个构建阶段 `FROM swr.cn-north-4.myhuaweicloud.com/ddn-k8s/ghcr.io/astral-sh/uv:latest AS uvbin`，用 `COPY --from=uvbin /uv /usr/local/bin/uv` 取 uv 二进制，再 `COPY` 依赖清单、`uv sync --frozen --no-dev`、复制源码。最终运行镜像只有一个阶段。

**理由**：本机 `ghcr.io` 拉层几乎无进展；SWR 没有 `astral-sh/uv:python3.14-bookworm-slim`，但提供 `ddn-k8s/docker.io/python:3.14-slim`（已在构建前 tag 成 `python:3.14-slim`）和 `ddn-k8s/ghcr.io/astral-sh/uv:latest`。容器内 `pip` 访问官方或清华 PyPI 会被连接重置，GitHub release 下载也被阻断，所以不能 `pip install uv` 或 `ADD` 二进制；SWR 的 uv 镜像已验证可用（uv 0.7.3，能读取现有 `uv.lock`）。`--no-dev` 跳过 `[dependency-groups].dev` 中的 `notebook`。注意 `jupyterlab`、`ipykernel` 仍列在 `[project].dependencies` 主依赖中，本次不动 `pyproject.toml`，镜像仍会包含它们。

**下载源**：清华源对若干大包会长时间无响应，构建时用 `ARG PYPI_MIRROR`（默认 `https://mirrors.aliyun.com/pypi`）把 `uv.lock` 副本中的下载主机替换为阿里云，版本与 sha256 不变；需要回退时传 `--build-arg PYPI_MIRROR=https://pypi.tuna.tsinghua.edu.cn`。

**备选**：`ghcr.io/astral-sh/uv:python3.14-bookworm-slim`（网络可达时最简洁，但本机不可用）；在运行阶段 `pip install uv` 或 `ADD` GitHub 发布包（本机网络被重置）；直接复制宿主机 `.venv`（不可复现，且路径绑定宿主机）。

**构建缓存**：`uv sync` 步骤使用 BuildKit cache mount（`--mount=type=cache,target=/root/.cache/uv`），因为 torch 的 cu128 轮子很大，重复构建时避免重新下载。

### 2. 镜像内保留 `repo/agent-service` 布局

**选择**：`WORKDIR /app/agent-service`，把 `agent-service/` 的内容复制到该目录，使容器内路径为 `/app/agent-service/app/core/config.py`。

**理由**：`config.py` 以 `parents[2]` 推导 `APP_ROOT`；保持该层级，`.env` 查找、`logs/backend.lock`、`data/assets` 都与本地一致，不需要改业务代码。若把 `app/` 直接放在 `/app`，`parents[2]` 会越过文件系统根，`.env` 与日志路径全部错位。

**备选**：修改 `config.py` 支持环境变量覆盖根目录——会动业务代码，超出范围。

### 3. 依赖来源与运行模式

**选择**：镜像启动命令为 `.venv/bin/python -X utf8 -m app.main`，由应用自己读取 `APP_HOST`/`APP_PORT`；Dockerfile 与 compose 都设置 `APP_HOST=0.0.0.0`。

**理由**：与本地启动方式一致，保留实例锁与端口预检。容器内只有一个实例，锁不会冲突。

**容器内的 torch**：`pyproject.toml` 在 Linux 上从 cu128 索引安装 torch，但本机下载 627MB 的 `nvidia-cudnn-cu12` 反复超时，且容器没有 GPU。因此镜像里先 `uv sync --frozen --no-dev` 并排除 `torch`、`triton`、`cuda-*`、`nvidia-*`，再安装 `torch==2.11.0+cpu`（`--no-deps`，其余依赖已由 sync 提供）。`ARG TORCH_INDEX` 默认指向交大镜像 `https://mirror.sjtu.edu.cn/pytorch-wheels/cpu`（pytorch.org 直连较慢），回退可用 `--build-arg TORCH_INDEX=https://download.pytorch.org/whl/cpu`。这与容器实际使用 CPU 推理一致，也显著缩小镜像；宿主机开发环境继续按 `pyproject.toml` 使用 cu128，不受影响。

### 4. compose 只引用镜像，不在服务里写 `build`

**选择**：`backend` 与 `frontend` 使用 `image: ${AGENT_IMAGE}`、`image: ${FRONTEND_IMAGE}`，构建命令由部署步骤显式执行：

```bash
docker build -f agent-service/Dockerfile -t "$AGENT_IMAGE" .
docker build -f frontend/Dockerfile -t "$FRONTEND_IMAGE" frontend
```

**理由**：符合「按镜像部署」，镜像可以先构建、打标签、推送，再由 compose 拉取；避免 compose 每次都触发构建。两个镜像名写进 `deploy/.env.example`（新建文件），compose 自动读取同目录 `.env`。

**备选**：每个服务加 `build:` 段并保留 `image:` 作为标签——方便但会把构建耦合进 `up`，与要求不符。

### 5. Postgres 原地改造，复用 WattSentry 已有数据卷

**选择**：保留服务名 `postgres`（`backend` 的 `depends_on` 用它），改造为：

- `container_name: wattsentry-postgres`
- 环境变量改为 `POSTGRES_DB/USER/PASSWORD` 取 `${WATTSENTRY_DB_NAME:-wattsentry}` 等，端口 `${WATTSENTRY_DB_PORT:-5433}:5432`
- 初始化脚本挂载 `./wattsentry/postgres/init`
- 数据卷使用外部卷 `wattsentry_wattsentry_postgres_data`（原独立 Postgres compose 使用的卷），不挂载旧 Rano 的 `postgres_data`

**理由**：服务名不变可让健康依赖与容器内 DNS 最简单；变量名沿用独立 compose 的 `WATTSENTRY_DB_*`，两套文件语义一致。`postgres_data` 卷里是旧 Rano 的 `rano` 库，不能复用。新建空卷只会执行初始化脚本建出 `demo` 用户，现有账号、会话与文档会全部丢失；复用已有卷可以原地保留数据，无需 `DROP SCHEMA` 或重新导入。从零部署时可去掉 `external`，让 compose 创建新卷并执行初始化脚本。

**备选**：新建空卷再用 `pg_dump` 迁移——需要清空新库 schema，属于敏感操作，未采用。

**容器名与网络**：7 个服务的 `container_name` 统一为 `wattsentry-*`（postgres/etcd/minio/milvus/attu/backend/frontend），网络统一为 `wattsentry-net`。数据卷名保持 `etcd_data`、`minio_data`、`milvus_data`、`attu_data` 不变，因为 Milvus 集合数据在卷内，换卷等同于丢失向量数据。

### 6. 后端配置：env_file 打底，environment 覆盖容器地址

**选择**：

- `env_file: ../agent-service/.env`（必需）
- `environment` 覆盖 `APP_HOST=0.0.0.0`、`APP_PORT=8300`、`DB_HOST=postgres`、`DB_PORT=5432`、`DB_NAME/DB_USER`（与 Postgres 服务同源变量）、`MILVUS_HOST=milvus`、`MILVUS_PORT=19530`
- 不覆盖 `DB_PASSWORD`：沿用 `agent-service/.env` 中的值，以匹配已经初始化的数据卷角色密码

**理由**：`.env` 是开发机的配置（`127.0.0.1:5433`），在容器里不可达；compose 的 `environment` 优先级高于 `env_file`，可以在不复制、不改写 `.env` 的前提下切换为服务名。数据卷已经初始化过时，Postgres 的 `POSTGRES_PASSWORD` 不会改已有角色密码，因此后端必须使用与该卷一致的密码。从零新建卷时，需要把 `deploy/.env` 的 `WATTSENTRY_DB_PASSWORD` 与 `agent-service/.env` 的 `DB_PASSWORD` 设为同一个值。

`RAG_EMBEDDING_DEVICE`、HF 离线开关、API 密钥等继续由 `.env` 提供；镜像不含 `.env`。

### 7. 前端配置与健康检查

**选择**：

- `env_file` 使用长格式 `{ path: ../frontend/.env, required: false }`，文件缺失也能启动
- `environment: BACKEND_HOST=backend, BACKEND_PORT=8300`
- 端口 `5173:80`
- 健康检查 `wget -q --spider http://127.0.0.1:80/`（nginx alpine 自带 wget）

**理由**：`frontend/.env` 在开发机只含 `VITE_*`，运行期 nginx 不读这些变量；把它设为可选，避免验收时因为文件不存在而启动失败。容器内后端地址必须由 compose 决定，不能让开发 `.env` 的 `127.0.0.1` 泄漏进来。

### 8. 健康检查用 `/health` 而不是 `/ready`

**选择**：`backend` 的 healthcheck 用 `python -c` 请求 `http://127.0.0.1:8300/health`；不用 `/ready`。

**理由**：compose 已经用 `depends_on: condition: service_healthy` 保证 Postgres 与 Milvus 就绪；`/health` 只证明进程存活，不会因为 Milvus 短暂抖动把容器标记为 unhealthy。`/ready` 留给外部编排做流量就绪判断。镜像基于 Debian slim，不保证有 `curl`，用 Python 标准库最稳。

### 9. 根 `.dockerignore` 采用排除清单

**选择**：排除 `.git`、`.idea`、`**pycharm-support-libs`、`.venv`、`__pycache__`、测试/缓存、`frontend/node_modules*`、`frontend/dist`、`agent-service/logs`、`agent-service/notebooks`、`agent-service/tests`、`agent-service/eval`、`agent-service/baseline`、`agent-service/reports`、`agent-service/data/raw/kb`、`**/.env`、`deploy`、`openspec`、`rano-mindmaps`、`reports`。

**理由**：`agent-service/data/assets` 是文档图片的资源目录，必须保留；`data/raw/kb` 是 CLAUDE.md 明确禁止提交的原始知识库，镜像也不需要。前端构建上下文是 `frontend/`，根 `.dockerignore` 只影响后端构建，但仍排除前端产物以防误用。

## Risks / Trade-offs

- **镜像体积与构建时间**（sentence-transformers + CPU torch）→ 镜像约 685MB；使用 uv cache mount 复用已下载依赖。
- **`ghcr.io` 可能不可达** → 备选华为 SWR 代理镜像，保持 Dockerfile 逻辑不变；若基础镜像无法拉取，属于环境问题而非代码问题。
- **npm 官方 registry 在本机超时** → 前端 `npm ci` 固定使用 `https://registry.npmmirror.com`；需要官方源的环境可在构建时自行调整该参数。
- **5433 端口与独立 compose 冲突** → 迁移步骤要求先停 `deploy/wattsentry/docker-compose.yml`，两套文件二选一；不自动删除旧卷。
- **数据卷与密码耦合** → 统一栈复用旧卷，后端密码取 `agent-service/.env`；若改为新建卷，必须让 `deploy/.env` 的 `WATTSENTRY_DB_PASSWORD` 与 `agent-service/.env` 的 `DB_PASSWORD` 一致。
- **HF 离线且容器内无模型缓存** → `/health` 不受影响，首次检索会失败；本次不解决，需挂载缓存或构建时下载，列为后续工作。
- **CORS / Cookie 域** → 通过 `http://127.0.0.1:5173` 访问时 Origin 与开发态不同，若 `.env` 的 `ALLOWED_ORIGINS` 不含该地址，登录相关请求可能被拒绝；验收的页面与 `/health` 不受影响，部署时需按实际访问地址配置。

## Migration Plan

1. 停掉可能占用 5433/5432 的旧栈：`docker compose -f deploy/wattsentry/docker-compose.yml down`（保留卷）。
2. `cp deploy/.env.example deploy/.env`，按需改 `AGENT_IMAGE`、`FRONTEND_IMAGE`；若使用已有数据卷，保持 `agent-service/.env` 的 `DB_PASSWORD` 与该卷角色密码一致（`WATTSENTRY_DB_PASSWORD` 只在新建卷时用于初始化）。
3. 构建镜像：
   ```bash
   docker build -f agent-service/Dockerfile -t "<AGENT_IMAGE>" .
   docker build -f frontend/Dockerfile -t "<FRONTEND_IMAGE>" frontend
   ```
4. `docker compose -f deploy/docker-compose.yml up -d`，等待 6 个 healthcheck 变为 healthy。
5. 验证 `curl -fsS http://127.0.0.1:8300/health` 与 `http://127.0.0.1:5173`。
6. 回滚：`docker compose -f deploy/docker-compose.yml down`，重新启动旧的独立 compose；数据卷（`wattsentry_wattsentry_postgres_data`、`etcd_data`、`minio_data`、`milvus_data`、`attu_data`）都未被删除，数据可恢复。
