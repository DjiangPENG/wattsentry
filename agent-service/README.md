# WattSentry Agent Service

FastAPI + LangGraph + PostgreSQL + Milvus 的储能运维知识助手后端。

## 本地运行

```bash
cp .env.example .env
uv sync
.venv/bin/python -m app.main
```

- 默认监听 `0.0.0.0:8300`
- 数据库：`wattsentry@127.0.0.1:5433`
- 向量集合：`wattsentry_docs`
- 健康检查：`GET /health`
- 接口文档：`GET /docs`

## 数据库

独立 Postgres 容器由项目根目录的 compose 文件启动：

```bash
docker compose -f ../deploy/wattsentry/docker-compose.yml up -d --wait
```

建表与种子脚本位于 `../deploy/wattsentry/postgres/init/`，首次创建数据卷时自动执行。

## 知识库入库

```bash
.venv/bin/python scripts/ingest_rag.py
```

文档放在 `data/raw/kb/`，文件名必须与 `documents.doc_name` 一致。

## 目录

- `app/agents/`：LangGraph Agent、工具与提示词
- `app/modules/`：documents、chat-threads、chat、ops_plan 的 Router / Service / Repository
- `app/rag/`：父子块切分、入库与检索
- `app/infra/`：数据库、checkpointer、日志

更多启动、DBeaver 连接与回滚说明见项目根目录 `README.md`。
