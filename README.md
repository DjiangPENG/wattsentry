# WattSentry

WattSentry 是面向储能电站运维的知识助手：文档库展示设备手册、故障处理、运维规程与 FAQ，对话基于父子块检索回答并标注引用，最后生成可执行的处置方案。

## 架构

```
React 18 + Vite 6 + antd 5
        |
        | /api/v1（REST + SSE）
        v
FastAPI + LangGraph + SQLAlchemy async
        |                         |
   PostgreSQL 16             Milvus 3.0
   wattsentry@5433           wattsentry_docs
   ops_plans / checkpoints   dense + sparse + rerank
```

- 后端：`agent-service/`，Python 3.14 + FastAPI + LangGraph + DeepSeek + Qwen3-Embedding
- 前端：`frontend/`，React 18 + TypeScript + Vite + Ant Design
- 部署：`deploy/docker-compose.yml` 是独立 compose 项目 `wattsentry` 的完整容器栈入口（Postgres、Milvus、backend、frontend、cloudflared 等 8 个服务）；`deploy/wattsentry/docker-compose.yml` 仅用于单独启动 Postgres（本地开发）

## 快速启动

### 一条命令启动完整栈（推荐）

首次按下面步骤做一次性配置：

```bash
cp deploy/.env.example deploy/.env   # 填写 WATTSENTRY_DB_PASSWORD 与 MINIO_ROOT_PASSWORD
cp agent-service/.env.example agent-service/.env   # 填写 DEEPSEEK_API_KEY、DASHSCOPE_API_KEY 等
cp deploy/milvus/user.yaml.example deploy/milvus/user.yaml   # 填入 DashScope API Key，此文件不入库
```

并确认宿主机已有 HuggingFace 模型缓存（默认 `${HOME}/.cache/huggingface`，含 `Qwen/Qwen3-Embedding-0.6B`；可用 `deploy/.env` 的 `HF_CACHE_DIR` 指向其它目录）。容器内保持 `HF_OFFLINE=true`，不会联网下载模型。

然后一条命令构建并启动全部服务：

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build
```

- 首次启动会自动创建 `wattsentry_wattsentry_postgres_data` 卷并执行 `deploy/wattsentry/postgres/init/` 下的建表与种子脚本；同名卷已存在时直接复用。`etcd`/`minio`/`milvus`/`attu` 数据卷固定沿用 `deploy_*_data` 卷名，切换 compose 项目名不会新建空卷。
- `backend`/`frontend` 镜像在 `up --build` 时自动构建，可用 `AGENT_IMAGE` / `FRONTEND_IMAGE` 覆盖镜像标签。
- 数据库密码由 compose 从 `deploy/.env` 的 `WATTSENTRY_DB_PASSWORD` 注入，无需再与 `agent-service/.env` 的 `DB_PASSWORD` 手工保持一致。
- 服务地址：
  - 前端：`http://127.0.0.1:5173`
  - 后端健康检查：`http://127.0.0.1:8300/health`
  - PostgreSQL：`127.0.0.1:5433`（库 / 用户 `wattsentry` / `wattsentry`）
  - Milvus：`127.0.0.1:19530`；Attu 控制台：`http://127.0.0.1:3001`（可用 `ATTU_PORT` 覆盖）
- 重新执行种子脚本：

```bash
docker exec -i wattsentry-postgres psql -U wattsentry -d wattsentry < deploy/wattsentry/postgres/init/02-seed-documents.sql
```

> `deploy/wattsentry/docker-compose.yml` 与统一栈都定义了容器名 `wattsentry-postgres`，二者不能同时启动；本地开发时二选一。

> 公网访问：统一栈包含 `cloudflared` 服务，使用宿主网络读取 `CLOUDFLARED_CONFIG_DIR`（默认 `/home/deploy/.cloudflared`）中的命名隧道配置，以 HTTP/2 连接 Cloudflare，并将 `demo.wattsentry.com.de` 转发到本机 `https://127.0.0.1:10443`；隧道配置与凭据不在仓库内。compose 顶层声明 `name: wattsentry`，与 docmost 使用的 `deploy` 项目相互隔离。

### 本地开发（不使用容器运行后端与前端）

#### 1. 数据库

```bash
cp deploy/.env.example deploy/.env   # 仅当 deploy/.env 不存在时；填写 WATTSENTRY_DB_PASSWORD 与 MINIO_ROOT_PASSWORD
docker compose --env-file deploy/.env -f deploy/wattsentry/docker-compose.yml up -d --wait
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --wait milvus
```

第二条只启动 `milvus` 及其依赖 `etcd`、`minio`。若 `deploy/milvus/user.yaml` 不存在，先从 `deploy/milvus/user.yaml.example` 复制并填入 DashScope Key。

#### 2. 后端

```bash
cd agent-service
cp .env.example .env   # 首次创建；填入 DEEPSEEK_API_KEY、MINERU_TOKEN 等
uv sync
.venv/bin/python -X utf8 -m app.main
```

健康检查：`http://127.0.0.1:8300/health`

> 本机 RTX 3050 只有 4GB 显存，加载 Qwen3-Embedding 会 OOM，因此当前 `.env` 使用 `RAG_EMBEDDING_DEVICE=cpu`。显存充足时可改回 `cuda`。

#### 3. 知识库入库

把文档放到 `agent-service/data/raw/kb/`，文件名与 `documents.doc_name` 完全一致，然后：

```bash
cd agent-service
.venv/bin/python scripts/ingest_rag.py
```

#### 4. 前端

```bash
cd frontend
npm install
npm run dev
```

访问 `http://127.0.0.1:5173`。开发态 `/api` 由 Vite 代理到 `127.0.0.1:8300`。

## 用 DBeaver 连接

1. 新建 PostgreSQL 连接
2. Host：`localhost`（WSL2 会转发监听端口；若失败改用 `wsl hostname -I` 的地址）
3. Port：`5433`
4. Database：`wattsentry`
5. Username：`wattsentry`
6. Password：`deploy/.env` 中的 `WATTSENTRY_DB_PASSWORD`

## 回滚到 Rano

原 Rano 的容器、数据库和向量集合均未修改。切换前备份在 `/home/deploy/.rano.env.bak`。

```bash
# 恢复旧连接与旧集合
DB_PORT=5432 DB_NAME=rano DB_USER=rano RAG_COLLECTION=rano_docs_hf APP_NAME=Rano网优助手
```

`DB_PASSWORD` 从备份中取，然后重启后端即可。

## 登录与账号

- 首次使用打开 `https://<host>:8443/register` 注册账号，注册成功后自动登录。
- 用户名和邮箱唯一，密码至少 8 位。
- 注册默认限流：同一 IP 每小时 3 次；配置 `REGISTRATION_INVITE_CODE` 后变为邀请制。
- 会话使用 HttpOnly + Secure + SameSite Cookie，JWT 不暴露给前端；退出会清除 Cookie。
- 旧 `demo` 账号没有密码，不能登录；如需保留其历史数据，可后续用脚本设置密码或停用。

## HTTPS 访问

1. 生成项目本地 CA 与服务器证书（SAN 覆盖 `192.168.20.141`、`DJP`、`127.0.0.1`、`localhost`）：

```bash
cd /home/deploy/projects/wattsentry
bash deploy/tls/generate-certs.sh
```

2. 启动后端：

```bash
cd agent-service && .venv/bin/python -m app.main
```

3. 构建前端并启动 TLS nginx（WSL 内监听 10443，对外由 Windows portproxy 暴露 8443）：

```bash
cd frontend && npm run build
cd .. && bash deploy/nginx/run.sh
```

4. 以管理员 PowerShell 放行 8443（仅限局域网网段）：

```powershell
New-NetFirewallRule `
  -DisplayName "WattSentry LAN 8443" `
  -Direction Inbound `
  -Action Allow `
  -Protocol TCP `
  -LocalPort 8443 `
  -RemoteAddress 192.168.20.0/22 `
  -Profile Public
```

WSL mirrored 模式下，Windows 通过主机 IP 访问 WSL 监听可能不通；用 Windows portproxy 把外部 8443 转发到 WSL 的 10443。先删除同名旧规则（如果存在）：

```powershell
netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=8443
netsh interface portproxy add v4tov4 `
  listenaddress=0.0.0.0 listenport=8443 `
  connectaddress=127.0.0.1 connectport=10443
```

> 不要让 portproxy 指向 `8443` 自身，否则会形成回环、占用端口并导致 nginx 无法绑定。

5. 在客户端安装 `deploy/tls/ca.crt` 后访问：

```
https://192.168.20.141:8443
https://DJP:8443
```

客户端安装步骤见 `deploy/tls/README.md`。

> 证书绑定 IP 与 `DJP`；建议给 `192.168.20.141` 做 DHCP 保留，或访问时始终使用同一地址。证书或 IP 变化后需要重新生成并重新分发 CA。
>
> 本地 HTTP 开发（`npm run dev` / preview）需要临时把 `.env` 的 `COOKIE_SECURE` 设为 `false`，否则浏览器不会在 HTTP 下保存 Secure Cookie；局域网对外访问必须使用 HTTPS。

## 说明

- 仓库根目录为 `/home/deploy/projects/wattsentry`。
- Jupyter：新版单元文件为 `agent-service/scripts/jupyter-wattsentry.service`，当前用 `scripts/start-jupyter.sh` 启动；token 保持 `rano-dev` 以兼容 PyCharm。需要登录自启时执行 `systemctl --user enable --now jupyter-wattsentry.service`。
- 若 hf-mirror 不可达导致后端启动卡住，在 `.env` 设置 `HF_OFFLINE=true`（只使用本地缓存）；也可临时用 `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1` 启动。需要下载新模型时改为 `HF_OFFLINE=false`。
- `agent-service/.env` 当前被 git 跟踪且包含密钥，不要提交对它的修改；建议后续单独改为未跟踪。
