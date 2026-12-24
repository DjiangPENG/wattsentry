# CLAUDE.md

WattSentry 储能运维知识助手的开发入口。仓库根目录：`/home/deploy/projects/wattsentry`。

## 1. 项目概览

- 前端：`frontend/`，React 18 + TypeScript + Vite 6 + Ant Design 5。
- 后端：`agent-service/`，Python 3.14 + FastAPI + LangGraph + SQLAlchemy async。
- 数据：PostgreSQL 16（`127.0.0.1:5433`，库/用户 `wattsentry`）；Milvus 3.0（`127.0.0.1:19530`，集合 `wattsentry_docs`）。
- 部署：`deploy/docker-compose.yml` 是独立 compose 项目 `wattsentry` 的完整 8 服务容器栈入口（含镜像构建与 cloudflared 隧道）；`deploy/wattsentry/docker-compose.yml` 仅用于单独启动 Postgres（本地开发，与统一栈共享容器名，不能同时启动）。
- 规划：`openspec/`；冻结基线：`agent-service/baseline/`；检索评测：`agent-service/eval/`。

预期端口：

| 服务 | 地址 |
| --- | --- |
| 后端 API / 健康检查 | `http://127.0.0.1:8300`、`/health`、`/docs` |
| 前端开发服务器 | `http://127.0.0.1:5173` |
| PostgreSQL | `127.0.0.1:5433` |
| Milvus | `127.0.0.1:19530` |

最短启动顺序（容器统一栈）：

1. 准备一次性配置：`deploy/.env`、`agent-service/.env`、从模板生成 `deploy/milvus/user.yaml`，并确认宿主已有 HF 模型缓存（见「常用命令」第 1 节）。
2. 执行 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build`。
3. `curl -fsS http://127.0.0.1:8300/health` 返回 `{"status":"ok"}`，浏览器访问 `http://127.0.0.1:5173`。

本地开发（不经容器运行后端/前端）时，按「常用命令」各节分别启动基础设施、后端与前端。

## 2. 常用命令

以下命令默认从仓库根执行；标注 `cd` 的按标注进入子目录。

### 基础设施

```bash
cp deploy/.env.example deploy/.env   # 仅当 deploy/.env 不存在时；填写数据库与 MinIO 口令
cp deploy/milvus/user.yaml.example deploy/milvus/user.yaml   # 仅当不存在时；填入 DashScope Key
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build
```

- 最后一条构建 `backend`/`frontend` 镜像并启动完整 8 服务栈；模型缓存挂载路径由 `HF_CACHE_DIR` 控制，默认宿主 `${HOME}/.cache/huggingface`（挂载到容器 `/root/.cache/huggingface`，只读）。
- compose 顶层声明 `name: wattsentry`，项目名与 docmost 的 `deploy` 项目隔离；不要在 `deploy/docker-compose.yml` 中移除该项目名，否则会再次与其他 `deploy` 项目争用服务容器。
- `etcd`/`minio`/`milvus`/`attu` 卷名固定为旧项目 `deploy` 创建的 `deploy_*_data`，保留既有向量与对象数据；不要在未迁移数据前删除这些 `name` 声明。
- `deploy/.env` 的 `WATTSENTRY_DB_PASSWORD` 由 compose 注入 `backend`，无需再与 `agent-service/.env` 的 `DB_PASSWORD` 保持一致。
- 统一栈与 `deploy/wattsentry/docker-compose.yml` 共享 `wattsentry-postgres` 容器名，二者不能同时启动。
- 本地开发只起基础设施时，改用 `deploy/wattsentry/docker-compose.yml` 起独立 Postgres，并执行 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --wait milvus`（只起 `milvus` 及依赖 `etcd`、`minio`）；不要对统一栈裸跑无关的 `up -d`，否则会连带构建并启动 `backend`/`frontend`。
- 首次创建 `wattsentry_wattsentry_postgres_data` 卷时会自动执行 `deploy/wattsentry/postgres/init/` 下的建表与种子脚本；该卷是固定名称的普通命名卷，已有同名卷时直接复用。

### 后端

```bash
cd agent-service
cp .env.example .env   # 仅当 .env 不存在时；然后按 .env.example 填写所需变量
uv sync
.venv/bin/python -X utf8 -m app.main
```

必须使用 `agent-service/.venv/bin/python`（Python 3.14），不要用系统 `python3`（3.12）。`.env` 的完整变量清单见 `agent-service/.env.example`，其中认证签名项要求至少 32 字符；不要把实际值写进文档或提交。

### 健康检查

```bash
curl -fsS http://127.0.0.1:8300/health
```

预期输出：`{"status":"ok"}`。需先启动后端。

### 前端

```bash
cd frontend
npm install    # 首次或依赖变化时
npm run dev
```

访问 `http://127.0.0.1:5173`；开发态 `/api` 由 Vite 代理到 `127.0.0.1:8300`。生产构建：

```bash
cd frontend
npm run build
```

### 测试

```bash
cd agent-service
.venv/bin/python -X utf8 -m pytest -q
```

预期全部通过（当前 `244 passed`）。测试不连数据库、不调模型、不读取 `.env`。

### 提交门禁

新克隆先安装 hook：

```bash
bash scripts/setup_hooks.sh
```

提交时自动跑 pytest；改动 `agent-service/app/rag/`、`app/core/` 或 `eval/` 时还会自动跑 40 题检索评测，hit@5 低于基线即拒绝提交。

## 3. 代码约定

- **编码**：所有 Python 命令统一加 `-X utf8`，例如 `.venv/bin/python -X utf8 -m app.main`、`.venv/bin/python -X utf8 -m pytest -q`；文件读写的显式 `encoding="utf-8"`。
- **端口**：后端固定 `8300`，前端开发固定 `5173`；Vite 把 `/api` 代理到 `127.0.0.1:8300`。
- **配置**：后端通过 `app/core/config.py` 从 `agent-service/.env` 读取（pydantic-settings）；前端读取 `VITE_BACKEND_HOST` / `VITE_BACKEND_PORT`。不要把密钥、密码或主机地址硬编码进代码。
- **Python 环境**：依赖用 `uv sync` 管理，解释器用 `.venv/bin/python`，不要用系统 Python。
- **Embedding 设备**：本机显存只有 4GB，当前 `.env` 使用 `RAG_EMBEDDING_DEVICE=cpu`；不要随意改回 `cuda`，否则加载 Qwen3-Embedding 可能 OOM。
- **测试**：`agent-service/tests/conftest.py` 会隔离 `.env` 并拦截网络；新增测试保持这个性质。
- **数据库/集合名**：库 `wattsentry`，Milvus 集合 `wattsentry_docs`（需求里说的 `wattsentry_collection` 指同一集合）。

## 4. 禁区

- **不要提交**以下文件：`agent-service/.env`、`deploy/milvus/user.yaml`、`agent-service/data/raw/kb/`。根 `.gitignore` 已覆盖；提交前用 `git status --short` 复核。
- **不要重灌/清空/重建** Milvus 集合 `wattsentry_docs`（即 `wattsentry_collection`）；不要运行 `agent-service/scripts/ingest_rag.py`，除非用户明确要求。
- **不要把 `.env` 的值**写进文档、日志或提交信息；只引用变量名。
- **不要改回** `RAG_EMBEDDING_DEVICE=cuda` 或硬编码真实密钥来「让项目跑起来」；先确认显存与配置来源。
- **不许用 `--no-verify` / `-n` 跳过提交门禁**；门禁失败时修复问题后正常提交，不要绕过 pytest 或评测。

## 5. 已知坑

- **Embedding 别切 CUDA**：本机显存只有 4GB，Qwen3-Embedding-0.6B 在 CUDA 下容易 OOM；保持 `RAG_EMBEDDING_DEVICE=cpu`。启动或评测报显存不足时先确认该变量，而不是改小模型。
- **Milvus 只起 milvus**：`docker compose -f deploy/docker-compose.yml up -d --wait milvus` 会带上 etcd/minio；裸 `up -d` 会启动完整栈并触发 `backend`/`frontend` 构建。本地开发只起 Milvus 时保持显式指定服务名。
- **Milvus 自定义配置**：`deploy/milvus/user.yaml` 含 DashScope 密钥、被 git 忽略；新克隆从 `deploy/milvus/user.yaml.example` 复制生成。缺少该文件会影响 Milvus 重排提供方配置。
- **cloudflared 隧道**：统一栈的 `cloudflared` 服务使用 `network_mode: host` 访问宿主 `127.0.0.1:10443`，读取 `CLOUDFLARED_CONFIG_DIR`（默认 `/home/deploy/.cloudflared`）下的命名隧道配置，需要以当前 deploy 用户 UID 运行（`CLOUDFLARED_UID`/`CLOUDFLARED_GID`，默认 1001）；固定 `TUNNEL_TRANSPORT_PROTOCOL=http2`，避免当前网络 QUIC/UDP 超时导致 1033。
- **端口占用**：后端 8300 或前端 5173 起不来时，先 `ss -ltnp | grep -E ':8300|:5173'` 找到占用进程；后端还有实例锁，残留进程会让新实例拒绝启动。
- **评测依赖真实服务**：`eval/run_baseline.py` 需要 Postgres 5433、Milvus 19530，并会调用 DashScope 重排（只引用 `.env` 中的变量名）；服务未起或网络不通时门禁会失败，不是代码回归。
- **Postgres 初始化只跑一次**：`deploy/wattsentry/postgres/init/` 的建表与种子脚本仅在首次创建数据卷时执行；修改脚本不会自动重放，需要手动迁移或重建卷（重建前先备份）。
- **HF 离线模式**：`.env` 已设 HF 镜像与离线开关；模型权重未缓存时会出现“找不到模型”的错误，先准备本地缓存（统一栈挂载宿主 `${HOME}/.cache/huggingface`，可用 `HF_CACHE_DIR` 覆盖），不要为绕过报错把离线开关重新打开。
- **解释器指向**：系统 `python3` 是 3.12，pytest 必须用 `.venv/bin/python -X utf8 -m pytest -q`；IDE/Pyright 指向系统解释器时会误报 `langchain_milvus`、`pymilvus` 导入错误。

更多 HTTPS、证书、Jupyter、DBeaver 与历史回滚说明见根目录 `README.md`。
