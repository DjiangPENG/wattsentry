# Tasks

## 1. 后端镜像

- [x] 1.1 新增仓库根 `.dockerignore`，排除 `.git`、IDE、虚拟环境、缓存、`node_modules`/`dist`、日志、notebook、测试与评测目录、`agent-service/data/raw/kb`、`.env`、`deploy`、`openspec` 等；用 `docker build` 的构建输出或 `du -sh` 对比确认上下文不再包含这些目录。
- [x] 1.2 新增 `agent-service/Dockerfile`：基于 `python:3.14-slim` 单阶段构建，用清华 PyPI 源 `pip install uv`，`COPY` 依赖清单后执行 `uv sync --frozen --no-dev`（带 uv cache mount），再把 `agent-service/` 复制到 `/app/agent-service`；设置 `APP_HOST=0.0.0.0`、`EXPOSE 8300`，启动命令为 `.venv/bin/python -X utf8 -m app.main`；验证 `docker build -f agent-service/Dockerfile -t <agent-image> .` 成功，且镜像内存在 `/app/agent-service/app/core/config.py` 与 `/app/agent-service/.venv/bin/python`。
- [x] 1.3 验证镜像跳过了 notebook 依赖：在镜像内运行 `.venv/bin/python -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('notebook') is not None)"`，退出码为 0。

## 2. 前端镜像与部署变量

- [x] 2.1 核对 `frontend/Dockerfile` 运行期 `BACKEND_HOST` 默认为 `backend`、`BACKEND_PORT` 为 `8300`；如不一致改为该组合，并用 `grep -E 'BACKEND_(HOST|PORT)' frontend/Dockerfile` 确认。
- [x] 2.2 新建 `deploy/.env.example`，包含 `AGENT_IMAGE`、`FRONTEND_IMAGE` 以及 `WATTSENTRY_DB_NAME`、`WATTSENTRY_DB_USER`、`WATTSENTRY_DB_PASSWORD`、`WATTSENTRY_DB_PORT` 的示例值；验证 `cp deploy/.env.example /tmp/deploy.env && docker compose --env-file /tmp/deploy.env -f deploy/docker-compose.yml config >/dev/null` 在补齐 compose 改造后可解析。
- [x] 2.3 用 `docker build -f frontend/Dockerfile -t <frontend-image> frontend` 构建前端镜像并验证构建成功；`docker run --rm <frontend-image> nginx -t` 报告配置语法正确。

## 3. compose 服务改造

- [x] 3.1 改造 `deploy/docker-compose.yml` 的 `postgres`：容器名改为 `wattsentry-postgres`，库/用户/密码取 `WATTSENTRY_DB_*` 变量（默认 `wattsentry`），端口映射 `${WATTSENTRY_DB_PORT:-5433}:5432`，初始化脚本挂载 `./wattsentry/postgres/init`，数据卷改名为 `wattsentry_postgres_data`；验证 `docker compose -f deploy/docker-compose.yml config` 渲染正确，启动后 `psql -U wattsentry -d wattsentry -c '\dt'` 能看到初始化脚本建出的表，且 `docker ps` 中没有 `rano-postgres`。
- [x] 3.2 增加 `backend` 服务：`image: ${AGENT_IMAGE}`、`env_file: ../agent-service/.env`、`environment` 覆盖 `APP_HOST/APP_PORT/DB_HOST=postgres/DB_PORT=5432/DB_NAME/DB_USER/DB_PASSWORD/MILVUS_HOST=milvus/MILVUS_PORT=19530`、端口 `8300:8300`、`depends_on` 等待 `postgres` 与 `milvus` healthy、healthcheck 用镜像内 Python 请求 `/health`；验证 `docker compose config` 中这些字段完整，且启动后 `docker compose ps backend` 显示 healthy。
- [x] 3.3 增加 `frontend` 服务：`image: ${FRONTEND_IMAGE}`、`env_file` 以 `required: false` 指向 `../frontend/.env`、`environment` 设置 `BACKEND_HOST=backend` 和 `BACKEND_PORT=8300`、端口 `5173:80`、`depends_on` 等待 `backend` healthy、healthcheck 用 `wget --spider` 访问 80 端口；验证删除或不创建 `frontend/.env` 时 `docker compose config` 仍成功，启动后 `docker compose ps frontend` 显示 healthy。

## 4. 集成验收

- [x] 4.1 构建两个镜像后执行 `docker compose -f deploy/docker-compose.yml up -d`，用 `docker compose ps` 确认 7 个服务均为 up，其中 6 个带 healthcheck 的服务为 healthy，`attu` 为 running。
- [x] 4.2 验证后端与前端可达：`curl -fsS http://127.0.0.1:8300/health` 返回 `{"status":"ok"}`，`curl -fsS http://127.0.0.1:5173/` 返回前端 HTML。
- [x] 4.3 验证前端 API 代理链路：`curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5173/api/v1/documents` 返回后端业务状态码（401/403/422 等），而不是 502/504。
- [x] 4.4 验证容器内配置覆盖生效：`docker compose exec backend .venv/bin/python -X utf8 -c "from app.core.config import settings; print(settings.db.host, settings.db.port, settings.rag.milvus_host)"` 输出 `postgres 5432 milvus`。
- [x] 4.5 验证 `docker compose down` 后重新 `up -d` 仍能全部健康，确认重复启动幂等。

## Workflow follow-up

- 实施完成后运行 `openspec validate 020-compose-stack --strict` 并归档变更。
- 后续同步 `CLAUDE.md` 与 `README.md` 中关于「裸 `up -d` 会启动旧 Rano Postgres」的描述（本次范围外）。
