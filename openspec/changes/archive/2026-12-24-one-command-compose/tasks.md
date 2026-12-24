# Tasks

## 1. Compose 内构建镜像

- [x] 1.1 在 `deploy/docker-compose.yml` 为 `backend` 与 `frontend` 增加 `build` 段（`backend` 用 `context: ..` + `agent-service/Dockerfile`，`frontend` 用 `context: ../frontend` + `Dockerfile`），并把镜像改为 `${AGENT_IMAGE:-wattsentry-agent:latest}` 与 `${FRONTEND_IMAGE:-wattsentry-frontend:latest}`；验证 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml config` 能解析出构建上下文与默认标签
- [x] 1.2 分别在不设置与设置 `AGENT_IMAGE` / `FRONTEND_IMAGE` 的情况下执行 `docker compose ... config`，验证默认标签与自定义标签均正确解析，且镜像名不出现在 compose 硬编码字段中

## 2. Postgres 命名卷

- [x] 2.1 在 `deploy/docker-compose.yml` 移除 Postgres 卷的 `external: true`，改为普通命名卷并固定 `name: wattsentry_wattsentry_postgres_data`；验证 `docker compose ... config` 输出的卷名正确且不带 external 标记
- [x] 2.2 在现有环境执行统一栈启动，验证 `docker inspect wattsentry-postgres` 仍挂载 `wattsentry_wattsentry_postgres_data`，`psql` 能读到原有业务数据且初始化脚本未重放
- [x] 2.3 在空卷环境（隔离项目名或临时卷）验证统一栈首次启动会自动创建卷并执行 `deploy/wattsentry/postgres/init/` 的建表与种子脚本

## 3. 数据库口令与模型缓存

- [x] 3.1 在 `backend.environment` 增加 `DB_PASSWORD: ${WATTSENTRY_DB_PASSWORD:?WATTSENTRY_DB_PASSWORD must be set}`；验证 `docker exec wattsentry-backend` 内 `DB_PASSWORD` 等于 `deploy/.env` 的值，且后端能正常连接 Postgres
- [x] 3.2 为 `backend` 增加宿主机 HF 缓存只读挂载到 `/root/.cache/huggingface`（路径可由 `HF_CACHE_DIR` 配置，默认宿主 `~/.cache/huggingface`），并在 `deploy/.env.example` 增加带注释的 `HF_CACHE_DIR` 变量；验证 `docker inspect wattsentry-backend` 显示该挂载，触发一次检索/对话确认 Qwen3-Embedding 从缓存离线加载

## 4. Milvus 脱敏配置模板

- [x] 4.1 新增 `deploy/milvus/user.yaml.example`，保留现有 `credential.dashscope_apikey` 与 `function.rerank` 结构并使用占位符；验证 `git check-ignore deploy/milvus/user.yaml` 生效、`git status` 中不会出现含真实密钥的 `user.yaml`
- [x] 4.2 按模板生成本地 `deploy/milvus/user.yaml`（不入库）并启动统一栈，验证 Milvus 正常挂载该配置、检索重排路径可用

## 5. 文档与整体验证

- [x] 5.1 更新 `README.md` 快速启动章节：一次性配置（`deploy/.env`、`agent-service/.env`、复制模板生成 `user.yaml`、准备 HF 模型缓存）后执行一条 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build`，并说明 `deploy/wattsentry/docker-compose.yml` 与统一栈共享容器名不能同时启动
- [x] 5.2 更新 `CLAUDE.md` 的「最短启动顺序」与「已知坑」：移除 external 卷前置步骤与两处密码同步要求，保留独立 Postgres compose 与 Milvus 只起 milvus 的适用说明
- [x] 5.3 集成验证：按更新后的 README 从配置开始执行一条 `docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build`，确认 6 个服务 healthy、attu running、`http://127.0.0.1:8300/health` 返回 `{"status":"ok"}`、`http://127.0.0.1:5173` 可访问
- [x] 5.4 回归验证：在 `agent-service` 下执行 `.venv/bin/python -X utf8 -m pytest -q`，确认测试仍全部通过；用 `git status --short` 复核未包含 `agent-service/.env` 与 `deploy/milvus/user.yaml`

## Workflow follow-up

- 变更验证通过后归档该 change。
