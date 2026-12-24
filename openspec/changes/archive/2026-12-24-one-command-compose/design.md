# Design

## Context

动机见 proposal.md。当前影响方案的事实：

- `deploy/docker-compose.yml` 已定义完整 7 服务拓扑、依赖顺序与健康检查（`container-deployment` 规格），但它不是自包含的：
  - `backend` / `frontend` 只有 `image: ${AGENT_IMAGE}` / `${FRONTEND_IMAGE}`，没有 `build:`；
  - Postgres 数据卷是 `external: true`，指向 `wattsentry_wattsentry_postgres_data`，该卷目前由 `deploy/wattsentry/docker-compose.yml`（项目名 `wattsentry`）创建；统一栈自己的项目名取自目录名，是 `deploy`；
  - `backend` 的 `env_file` 读取 `../agent-service/.env`，其中 `DB_PASSWORD` 必须手工与 `deploy/.env` 的 `WATTSENTRY_DB_PASSWORD` 保持一致；
  - `milvus` 以只读方式挂载 `./milvus/user.yaml`，该文件含明文 DashScope API Key，因此被 `.gitignore` 忽略，新克隆仓库不存在；
  - `backend` 在容器内保持 `HF_OFFLINE=true`，但没有挂载模型权重缓存。
- 本机现状：`wattsentry-*` 容器当前由统一栈（project `deploy`）运行并挂载 external 卷 `wattsentry_wattsentry_postgres_data`；另有一个更早的 `deploy_wattsentry_postgres_data` 卷。宿主 `~/.cache/huggingface` 已缓存 Qwen3-Embedding 模型（约 1.2 GB）。
- 约束：`deploy/milvus/user.yaml` 等含密钥文件不得入库；后端代码、API、端口与镜像内部布局不变；embedding 仍用 CPU；测试不触网、不读 `.env`。

## Goals / Non-Goals

**Goals:**

- 完成一次性配置（`deploy/.env`、`agent-service/.env`、模板生成的 `user.yaml`、宿主模型缓存）后，一条 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build` 即可从零构建并启动全部 7 个服务。
- 现有部署的数据卷与数据无缝复用，不丢数据。
- 消除两份 `.env` 的数据库密码同步要求，且不把任何密钥带入版本库。

**Non-Goals:**

- 不修改 `agent-service/` 或 `frontend/` 应用代码与 Dockerfile。
- 不发布公开镜像、不引入 K8s 或其它编排系统。
- 不自动联网下载模型权重，也不为了自动下载而关闭 `HF_OFFLINE`。
- 不废弃 `deploy/wattsentry/docker-compose.yml`；它仍可用于只启动独立 Postgres 的场景，但不再是统一栈的前置步骤。

## Decisions

### 1. 构建声明放进 compose，保留镜像环境变量

`backend` 与 `frontend` 同时声明 `image` 与 `build`：

```yaml
backend:
  image: ${AGENT_IMAGE:-wattsentry-agent:latest}
  build:
    context: ..
    dockerfile: agent-service/Dockerfile
frontend:
  image: ${FRONTEND_IMAGE:-wattsentry-frontend:latest}
  build:
    context: ../frontend
    dockerfile: Dockerfile
```

- 理由：`up -d --build` 覆盖构建与启动；镜像 tag 仍由环境变量控制，与 `container-deployment` 现有约定兼容。`agent-service/Dockerfile` 以仓库根为上下文（`COPY agent-service/...`），而 `frontend/Dockerfile` 与其 `.dockerignore` 以 `frontend/` 目录为上下文，因此两者上下文分别是仓库根与 `frontend/`。
- 替代：另写构建脚本/Makefile 再 `up` —— 变成两条命令，排除。

### 2. Postgres 卷改为普通命名卷，并固定卷名

```yaml
volumes:
  wattsentry_postgres_data:
    name: wattsentry_wattsentry_postgres_data
```

- 理由：去掉 `external: true` 后，卷不存在时由 compose 创建并在空卷首次初始化时执行 `deploy/wattsentry/postgres/init/`；显式固定 `name` 是因为 compose 项目名为 `deploy`，若不固定会改用已有的旧卷 `deploy_wattsentry_postgres_data` 或新建 `deploy_wattsentry_postgres_data`，与现有业务数据错位。固定为 `wattsentry_wattsentry_postgres_data` 可无缝复用现有数据卷，且在任意克隆路径、任意项目名下行为一致。
- 替代 A：给 compose 顶层加 `name: wattsentry` 统一项目名 —— 会改变现有 project `deploy` 的归属，与正在运行的固定 `container_name` 容器冲突，需要先手动清理，排除。
- 替代 B：保留 external 卷，在文档中要求先起 `deploy/wattsentry/docker-compose.yml` —— 仍是两条命令，排除。

### 3. 数据库密码由 compose 注入，消除两处同步

- `backend.environment` 增加 `DB_PASSWORD: ${WATTSENTRY_DB_PASSWORD:?WATTSENTRY_DB_PASSWORD must be set}`。compose 的 `environment` 优先级高于 `env_file`，因此会覆盖 `agent-service/.env` 里的 `DB_PASSWORD`。
- `deploy/.env` 成为数据库口令的唯一来源；`agent-service/.env` 仍承载 DeepSeek、DashScope 等业务密钥，并继续供本地非容器开发使用。
- 替代：把 `agent-service/.env` 合并进 `deploy/.env` —— 会破坏本地开发与容器密钥边界，并把后端大量业务变量暴露给基础设施层，排除。

### 4. 只读挂载宿主 HuggingFace 缓存

- `backend.volumes` 增加 `${HF_CACHE_DIR:-/home/deploy/.cache/huggingface}:/root/.cache/huggingface:ro`；`deploy/.env.example` 增加可选变量 `HF_CACHE_DIR`（注释说明默认为宿主 `~/.cache/huggingface`，按机器调整）。容器默认以 root 运行，HF 默认缓存目录即 `/root/.cache/huggingface`。
- 继续沿用 `HF_OFFLINE=true` 与 `RAG_EMBEDDING_DEVICE=cpu`。
- 理由：本机已有约 1.2 GB 的 Qwen3-Embedding 缓存，挂载后离线加载即可工作；镜像不膨胀，权重可在不同容器间复用。新机器需按文档提前准备缓存（同步缓存目录或联网预取一次）。
- 替代 A：构建期把模型下载进镜像 —— 镜像增大 1.2 GB、构建强依赖外网且不便更新权重，排除。
- 替代 B：容器首次启动时联网下载到命名卷 —— 与 `HF_OFFLINE=true` 冲突，且当前网络访问 HF 受限，排除。

### 5. Milvus 自定义配置用脱敏模板，本地生成

- 新增 `deploy/milvus/user.yaml.example`，保留现有 `credential.dashscope_apikey` 结构，API Key 用占位符；`.gitignore` 继续忽略 `deploy/milvus/user.yaml`。
- 首次启动准备步骤包含 `cp deploy/milvus/user.yaml.example deploy/milvus/user.yaml` 并填写 DashScope Key（与填写 `.env` 同属一次性配置）。compose 的挂载路径与内容不变。
- 理由：该文件被 Milvus 内置 rerank function（`gte-rerank-v2`）读取，不能删除；但含明文密钥，不能提交。
- 替代：把 `user.yaml` 提交进仓库 —— 泄露密钥，禁止。用一次性 init 容器模板渲染到共享卷 —— Milvus 需要覆盖单个配置文件且 `/milvus/configs` 下还有内置配置，整目录挂载不可行，增加复杂度，不采用。

### 6. 统一入口与文档收敛

- `deploy/docker-compose.yml` 仍是完整栈的唯一入口；`deploy/wattsentry/docker-compose.yml` 保留，用途限定为只起数据库的独立开发场景（与统一栈共享 `container_name: wattsentry-postgres`，二者不能同时启动，文档需写明）。
- `attu` 的宿主机端口改为 `${ATTU_PORT:-3001}:3000`，避免与宿主上已占用 3000 的其它服务冲突；原固定 3000 会使整栈启动在创建 `attu` 时中断。
- README 启动步骤收敛为：复制并填写 `deploy/.env` 与 `agent-service/.env`、从模板生成 `user.yaml`、准备模型缓存，然后执行一条 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build`。CLAUDE.md 的「最短启动顺序」与「Milvus 只起 milvus」说明同步更新。

## Risks / Trade-offs

- [首次构建耗时较长、需外网] uv/pip 与 npm 已配置国内镜像，基础镜像仍可能受当前 Docker Hub 访问限制 → 构建一次后复用层缓存；部署机沿用既有镜像拉取方式，文档不写死镜像仓库。
- [新机器缺少模型缓存] `HF_CACHE_DIR` 指向的目录为空时，容器内离线加载会失败或健康检查超时 → 文档给出准备缓存的步骤；目录路径可通过 `HF_CACHE_DIR` 覆盖。
- [`user.yaml` 缺失] 未生成时 Milvus 挂载失败或 rerank 不可用 → 把生成步骤写入快速启动清单并提示后果。
- [卷归属变化] 原 external 卷带 `com.docker.compose.project=wattsentry` 标签，改为普通命名卷后 compose 可能提示卷标签/所有权不一致 → 同一卷名与数据保留；迁移前用 `docker compose config` 核对解析出的卷名，启动后检查 `docker inspect wattsentry-postgres` 的挂载仍是 `wattsentry_wattsentry_postgres_data`。
- [项目名为 `deploy`] 若部署目录下同时运行其它名为 `deploy` 的项目，`docker compose` 的默认项目名会共享；本变更通过固定容器名、卷名与显式 `-f`/`--env-file` 规避相互影响，不改项目名。

## Migration Plan

1. （可选）对 `wattsentry` 库做 `pg_dump` 备份。
2. 应用变更后先跑 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml config`，确认 `wattsentry_postgres_data` 解析为 `name: wattsentry_wattsentry_postgres_data`、backend 有 `build` 与 `DB_PASSWORD` 注入、卷挂载含 HF 缓存。
3. 在已有环境执行 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build`：compose 重建 backend/frontend 镜像，复用原 Postgres 卷，`init` 脚本不会在非空卷重放。
4. 验证 `/health`、前端 5173、`docker inspect` 挂载卷与模型缓存、Milvus rerank 正常。
5. 回滚：恢复旧 compose 文件并 `up -d` 即可回到 external 卷方式；命名卷 `wattsentry_wattsentry_postgres_data` 内容未被修改，旧方式仍可挂载。
