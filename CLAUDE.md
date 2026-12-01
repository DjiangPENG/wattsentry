# CLAUDE.md

WattSentry 储能运维知识助手的开发入口。仓库根目录：`/home/deploy/projects/wattsentry`。

## 1. 项目概览

- 前端：`frontend/`，React 18 + TypeScript + Vite 6 + Ant Design 5。
- 后端：`agent-service/`，Python 3.14 + FastAPI + LangGraph + SQLAlchemy async。
- 数据：PostgreSQL 16（`127.0.0.1:5433`，库/用户 `wattsentry`）；Milvus 3.0（`127.0.0.1:19530`，集合 `wattsentry_docs`）。
- 部署：`deploy/wattsentry/docker-compose.yml` 是独立 Postgres；`deploy/docker-compose.yml` 是 Milvus/etcd/minio（其中还含旧 Rano 的 Postgres）。
- 规划：`openspec/`；冻结基线：`agent-service/baseline/`；检索评测：`agent-service/eval/`。

预期端口：

| 服务 | 地址 |
| --- | --- |
| 后端 API / 健康检查 | `http://127.0.0.1:8300`、`/health`、`/docs` |
| 前端开发服务器 | `http://127.0.0.1:5173` |
| PostgreSQL | `127.0.0.1:5433` |
| Milvus | `127.0.0.1:19530` |

最短启动顺序：

1. 启动 Postgres 与 Milvus（见「常用命令」第 1 节）。
2. 启动后端，看到监听 `0.0.0.0:8300`。
3. `curl -fsS http://127.0.0.1:8300/health` 返回 `{"status":"ok"}`。
4. 另开终端启动前端，访问 `http://127.0.0.1:5173`。

## 2. 常用命令

以下命令默认从仓库根执行；标注 `cd` 的按标注进入子目录。

### 基础设施

```bash
docker compose -f deploy/wattsentry/docker-compose.yml up -d --wait
docker compose -f deploy/docker-compose.yml up -d --wait milvus
```

- 第二条只启动 `milvus` 及其依赖 `etcd`、`minio`，不会连带启动旧 Rano 的 `rano-postgres`；不要改成裸 `up -d`。
- 首次创建 Postgres 数据卷时会自动执行 `deploy/wattsentry/postgres/init/` 下的建表与种子脚本。

### 后端

```bash
cd agent-service
cp .env.example .env   # 仅当 .env 不存在时；然后填入 DEEPSEEK_API_KEY、JWT_SECRET、MINERU_TOKEN 等
uv sync
.venv/bin/python -X utf8 -m app.main
```

必须使用 `agent-service/.venv/bin/python`（Python 3.14），不要用系统 `python3`（3.12）。`.env` 必需变量至少包括 `APP_NAME`、`DEEPSEEK_API_KEY`、`JWT_SECRET`（≥32 字符）、`MINERU_TOKEN`。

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

预期全部通过（当前 `91 passed`）。测试不连数据库、不调模型、不读取 `.env`。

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

更多 HTTPS、证书、Jupyter、DBeaver 与历史回滚说明见根目录 `README.md`。
