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

## 目录

- `app/agents/`：LangGraph Agent、工具与提示词
- `app/modules/`：documents、chat-threads、chat、ops_plan 的 Router / Service / Repository
- `app/rag/`：父子块切分、入库与检索
- `app/infra/`：数据库、checkpointer、日志

更多启动、DBeaver 连接与回滚说明见项目根目录 `README.md`。
