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
cp ../deploy/.env.example ../deploy/.env   # 首次创建；填写数据库与 MinIO 口令
docker compose --env-file ../deploy/.env -f ../deploy/wattsentry/docker-compose.yml up -d --wait
```

`deploy/.env` 的 `WATTSENTRY_DB_PASSWORD` 必须与本服务 `.env` 的 `DB_PASSWORD` 一致。

建表与种子脚本位于 `../deploy/wattsentry/postgres/init/`，首次创建数据卷时自动执行。

## 事务邮件（邮箱验证 / 密码重置）

开发与测试默认 `EMAIL_PROVIDER=log`，邮件写入 `logs/email-outbox/`，不调用外部服务。生产使用腾讯云 SES API：

```dotenv
EMAIL_PROVIDER=tencent_ses
APP_BASE_URL=https://你的前端域名
TENCENT_SES_REGION=ap-guangzhou
TENCENT_SES_SECRET_ID=...
TENCENT_SES_SECRET_KEY=...
TENCENT_SES_FROM_ADDRESS=no-reply@mail.你的域名
TENCENT_SES_TEMPLATE_VERIFY=...
TENCENT_SES_TEMPLATE_RESET=...
```

腾讯云控制台准备步骤：

1. 个人或企业实名认证后开通「邮件推送 SES」；个人实名账号只能使用 API，不能使用 SMTP。
2. 在「邮件配置 → 发信域名」新建发信子域名（如 `mail.example.com`），按控制台提示在 DNS 添加 MX、SPF、DKIM、DMARC 记录并验证；纯发信场景不强制 ICP 备案。
3. 在「发信地址」新建 `no-reply@mail.example.com`。
4. 在「发信模板」创建验证与重置模板并提交审核（约 1 个工作日）。**普通发送的模板只支持一个变量**，正文只使用 `{{token}}`，链接域名写死；邮件主题不在模板中，由发送代码传入。
5. 在 CAM 创建带 `QcloudSESFullAccess` 的子账号并生成 API 密钥，填入上面的环境变量。

示例模板正文：

```html
<p>你好，</p>
<p>感谢注册 WattSentry。请在 24 小时内点击下面的链接完成邮箱验证：</p>
<p><a href="https://你的前端域名/verify-email#token={{token}}">验证邮箱</a></p>
<p>如果这不是你的操作，请忽略本邮件。</p>
<p>WattSentry 团队</p>
```

```html
<p>你好，</p>
<p>我们收到了重置 WattSentry 密码的请求。请在 30 分钟内点击下面的链接设置新密码：</p>
<p><a href="https://你的前端域名/reset-password#token={{token}}">重置密码</a></p>
<p>如果这不是你的操作，请忽略本邮件，你的密码不会改变。</p>
<p>WattSentry 团队</p>
```

## 知识库入库

```bash
.venv/bin/python scripts/ingest_rag.py
```

文档放在 `data/raw/kb/`，文件名必须与 `documents.doc_name` 一致。

## 回答质量评测（Langfuse + Ragas + DeepEval）

回答质量评测是独立 CLI 模块，不新增容器或端口。评测数据集为 Langfuse 中的 `wattsentry-retrieval-v1`（由 `scripts/langfuse_dataset.py` 同步），样本采集复用后端 `/api/v1/chat` 的登录与 SSE 接口。

Ragas 0.4.4 与 DeepEval 4.3.6 在 backend 的 Python 3.14 环境无法安装（`scikit-network` 无 3.14 wheel），因此使用独立 Python 3.12 虚拟环境 `.venv-eval`；backend 的 `.venv` 与 Docker 镜像保持 3.14 不变。

```bash
cd agent-service
uv venv --python 3.12 .venv-eval
uv pip install --python .venv-eval/bin/python -r eval/requirements-eval.txt
```

配置（`agent-service/.env`，只引用变量名，不提交实际值）：

```dotenv
JUDGE_MODEL=deepseek-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
DASHSCOPE_EMBED_MODEL=text-embedding-v4
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
```

- judge 的 API key 沿用 `DEEPSEEK_API_KEY`；配置 `DASHSCOPE_API_KEY` 时额外启用 Ragas AnswerRelevancy，否则其指标记 NaN。
- 运行评测还需要已启用的 Langfuse 配置（`LANGFUSE_TRACING_ENABLED=true`、`LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`、`LANGFUSE_BASE_URL`）。
- `reference` 按 item id 关联 `datasets/wattsentry_retrieval_v1.json` 的 `evidence`；缺失时留空，不伪造。

运行步骤（需先启动后端 8300）：

```bash
# 1. 从 Langfuse 数据集采集回答与上下文，写入 reports/langfuse_eval/collected.jsonl
.venv-eval/bin/python -X utf8 -m eval.run_qa_eval --mode collect \
  --username <账号> --password <密码>

# 2. 运行评测（ragas / deepeval / all）
.venv-eval/bin/python -X utf8 -m eval.run_qa_eval --mode all
```

- `--password` 未提供时读取 `WATTSENTRY_PASSWORD`；`--base-url` 默认 `http://127.0.0.1:8300`。
- 评测参数：`--run-name`（缺省按 mode 与 UTC 时间生成）、`--limit`、`--collected-file`（默认 `reports/langfuse_eval/collected.jsonl`）、`--bad-case-threshold`（默认 `0.7`，默认阈值不是官方统一标准，生产环境需用人工标注校准）、`--dataset`、`--seed`、`--output-dir`。
- 不按题型过滤，`type=refusal` 样本同样纳入评测。
- `mode=all` 只调用一次 `dataset.run_experiment`，同一实验条目同时带 `ragas.*` 与 `deepeval.*`；指标异常或 NaN 返回 `None` 并记录原因，不写成 0 分；实验结束调用 `flush()`。

固定覆写产物位于 `reports/langfuse_eval/`：

- `collected.jsonl`：采集行（`id,question,answer,contexts,refs,reference,status,error`）。
- `ragas_qa.csv`：列 `id,question,answer,contexts,faithfulness,context_precision,context_recall,answer_relevancy,trace_id`，未配置或失败写 `NaN`。
- `deepeval_qa.json`：每项 `{id,question,answer,metrics,reasons,trace_id}`，未跑或失败为 `null`。
- `bad_cases.csv`：低于阈值、NaN 或报错的样本及 `low_metrics`、`reason`、`context_summary`、`attribution`。
- `report_qa.md`：本次评测的配置、统计、Bad Case 摘要与复跑命令。

测试（Fake-only，不连真实服务）：

```bash
.venv/bin/python -X utf8 -m pytest -q
.venv-eval/bin/python -X utf8 -m pytest -q tests/test_langfuse_qa_eval.py tests/test_langfuse_qa_eval_artifacts.py
```

## 目录

- `app/agents/`：LangGraph Agent、工具与提示词
- `app/modules/`：documents、chat-threads、chat、ops_plan 的 Router / Service / Repository
- `app/rag/`：父子块切分、入库与检索
- `app/infra/`：数据库、checkpointer、日志

更多启动、DBeaver 连接与回滚说明见项目根目录 `README.md`。
