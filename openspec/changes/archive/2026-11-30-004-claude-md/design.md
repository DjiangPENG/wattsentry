# Design

## Context

见 `proposal.md` 的 Why。影响文档内容的事实（均已核实）：

- 仓库根没有 `CLAUDE.md`；根 `README.md` 很长，且其中「`agent-service/.env` 当前被 git 跟踪」是旧仓库时代的说法，与当前 `.gitignore` 不一致。
- 后端：`agent-service/`，`.venv/bin/python` 为 Python 3.14；系统 `python3` 是 3.12，不能替代。启动命令为 `.venv/bin/python -m app.main`，监听 `0.0.0.0:8300`，`GET /health` 返回 `{"status": "ok"}`。
- 前端：`frontend/`，`npm run dev` 启动 Vite，端口 `5173`，`/api` 代理到 `127.0.0.1:8300`；`npm run build` 可用。
- 基础设施：Postgres 用 `deploy/wattsentry/docker-compose.yml`（`127.0.0.1:5433`）；Milvus 用 `deploy/docker-compose.yml`，但该文件还包含 `rano-postgres`，直接 `up -d` 会连带启动旧库。
- Milvus 集合实际名称为 `wattsentry_docs`（环境变量 `RAG_COLLECTION`），共 124 条。
- 已验证 `docker compose config -q` 两份文件均通过；`agent-service` 下 `pytest -q` 为 77 passed。
- `agent-service/.env` 已存在；必需变量包括 `APP_NAME`、`DEEPSEEK_API_KEY`、`JWT_SECRET`、`MINERU_TOKEN` 等。

## Goals / Non-Goals

**Goals:**

- 一份约 100 行以内的根 `CLAUDE.md`，让新 agent 只读它就能按顺序启动基础设施、后端和前端。
- 命令带明确工作目录、前置条件和预期端口/结果。
- 把「不能提交什么、不能重灌什么」写死，避免误操作。

**Non-Goals:**

- 不复制 README 中的 HTTPS、证书、Jupyter、DBeaver、回滚 Rano 等长篇内容，只链接过去。
- 不记录任何真实密钥、`.env` 值或数据库密码。
- 不修改代码、Compose、依赖或 `.gitignore`。

## Decisions

1. **`CLAUDE.md` 放仓库根。**
   与 `README.md`、`openspec/` 同级，Claude Code 进入仓库即可读取。备选：放 `agent-service/`，但前端和基础设施命令也在文档里，放根目录才覆盖全仓。

2. **固定四块：项目概览、常用命令、代码约定、禁区。**
   用户列出三块，「项目概览」作为第四块，用最少篇幅交代技术栈、目录职责和启动顺序，满足「只读它能启动项目」。备选：只写三块，但新 agent 无法快速判断前后端关系。

3. **Python 命令统一写 `.venv/bin/python -X utf8 ...`。**
   `-X utf8` 解决中文文档/路径在部分平台上的编码问题；使用虚拟环境解释器避免误用系统 Python 3.12。备选：写 `python` 依赖 shell 已激活虚拟环境，容易出错。

4. **Milvus 启动命令只指定 `milvus` 服务。**
   `docker compose -f deploy/docker-compose.yml up -d --wait milvus` 会拉起 etcd、minio 和 milvus，但不会启动同文件里的 `rano-postgres`。备选：直接 `up -d`，会连带启动旧 Rano 的 Postgres，违反隔离预期。

5. **数据库与 Milvus 分开写。**
   Postgres 用 `deploy/wattsentry/docker-compose.yml`，Milvus 用 `deploy/docker-compose.yml`；两者互不替代。备选：合并成一个 Compose，但本次只写文档，不改部署。

6. **健康检查写成 `curl -fsS http://127.0.0.1:8300/health`，并注明需先启动后端。**
   当前后端未运行，该命令会连接失败；文档按正常启动流程写，不把「未启动」当成文档错误。

7. **集合名使用真实的 `wattsentry_docs`，并注明需求里的 `wattsentry_collection` 指它。**
   避免 agent 按错误名称去清空或重建。禁区明确：不运行 `scripts/ingest_rag.py`、不 drop/recreate 集合，除非用户明确要求。

8. **`.env` 只列变量名和用途，不写值；缺失时从 `.env.example` 复制再填。**
   文档注明 `RAG_EMBEDDING_DEVICE=cpu` 是本机 4GB 显存下的现状，避免误改回 `cuda` 导致 OOM。

9. **「常用命令」按启动顺序组织，并给出一段最短启动清单。**
   顺序为：Postgres → Milvus → 后端 → 健康检查 → 前端。每条命令都是根目录或明确 `cd` 后可执行的形态。

10. **验证文档中的命令，而不是只做静态检查。**
    Apply 阶段实际执行：两份 Compose `config -q`、`-X utf8 -m pytest -q`、后台启动后端并 curl `/health`、后台启动前端 dev 并 curl `5173`，验证后停止进程；若某项受环境限制无法执行，明确记录而不是假称通过。

## Risks / Trade-offs

- [文档与实现漂移] → 命令尽量从当前配置直接复制；注明以 `CLAUDE.md` 为准，README 中旧说法（`.env` 被跟踪）已过时。
- [启动后端需要真实密钥和模型加载] → 文档只说明必需变量；验证时后端可能启动较慢，设置合理等待时间，失败则记录原因。
- [Milvus Compose 连带启动 rano-postgres] → 明确写 `up -d --wait milvus`，不用裸 `up -d`。
- [端口被占用] → 文档给出 8300/5173 预期；后端自身有端口检查和实例锁，启动失败时按提示排查。
- [另一个 agent 误重灌知识库] → 禁区同时写「不运行 ingest 脚本」和「不重建 `wattsentry_docs`」，并指向 `data/raw/kb` 不提交。
- [文档过长无人读] → 控制在四块、约 100 行；长流程只链接 README。

## Migration Plan

- 纯新增文档，无迁移。回滚：删除根 `CLAUDE.md`。
- 不影响运行中的服务、数据库或向量集合。

## Open Questions

无。
